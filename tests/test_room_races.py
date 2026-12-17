"""A folder of a room's work folder swapped for a link between the daemon's check and its write or read is never followed.

The room's shell, and its people worker's shell, write in its work folder; the daemon writes and reads there as the owner's
user, outside every wall. tests/test_room_links.py pins a link planted before the call; these pin the race: a stand-in
moves the folder aside and puts a link to a folder of the owner's in its place at the moment between the check and the use
(never a sleep), and nothing lands, is read or is removed outside the room. Each site holds its folder open from the room's
own folder (yerk_ai/nolink.py) for the whole of its use. Rooms, people, ids and files made up."""
import asyncio
import contextlib
import io
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from openpyxl import Workbook

from yerk_ai import files, memindex, nolink, render, retention, transcripts, voice_note, watch, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel
from test_discord import dc  # noqa: F401  (the Discord adapter on a stand-in client: the module's fixture)
from test_room_links import landed, outside_of
from test_watch_video import FFMPEG, REEL, clips, look, room, sent  # noqa: F401  (clips: the module's fixture)
from test_workers import setup as workers_setup  # noqa: F401  (the workers' stand-in manager, fixture `setup`)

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


def profile_run(tmp_path, monkeypatch, stand_in, captioned=("1", "2")):
    """Two links' transcripts through the tool, `stand_in(work)` acting at the moment its run starts; the room's work. A video
    not in `captioned` gets no file (no captions and, in a test, no engine)."""
    from test_transcripts import VIDEO, fake_ytdlp
    fake_ytdlp(tmp_path, monkeypatch, captioned=captioned)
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
    """Main (71462e0d) pulled each video in a folder of its own inside a scratch folder it made in the profile's folder, in
    the work folder (transcripts.run's TemporaryDirectory(dir=folder), pulled's dir=tmp), and wrote yt-dlp's listing there
    (info.json, write_private) once yt-dlp returned: the swap lands there, red on main at the landing clause."""
    outside, real = outside_of(tmp_path), transcripts.run_quiet
    work = tmp_path / "rooms" / "example-room" / "work"

    def run_quiet(argv, timeout, cwd):                   # the stand-in shell: once yt-dlp has answered in the pull's own
        got = real(argv, timeout, cwd)                   # folder, before the run writes beside it, that folder swapped for a
        if (mine := Path(os.path.realpath(cwd))).is_relative_to(work):   # link when the room's shell reaches it (in its
            swapped(mine, outside)                       # work folder, by its own path, whatever names it to the run)
        return got
    monkeypatch.setattr(transcripts, "run_quiet", run_quiet)
    wrote, write = [], transcripts.write_private

    def write_private(path, text, *a, **k):              # where each file the run writes lands, as it lands
        wrote.append(os.path.realpath(path))
        return write(path, text, *a, **k)
    monkeypatch.setattr(transcripts, "write_private", write_private)
    work = profile_run(tmp_path, monkeypatch, lambda work: None)
    assert landed(outside) == [] and [w for w in wrote if Path(w).is_relative_to(outside)] == [], wrote    # whether or not it wrote
    assert wrote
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


# The jobs file's windows (BUILD 46 C5b's fixes 11 and 12 named them): a read and the step it decides, with a stand-in acting
# between them. Each now reads under the file's lock, or reads in the order that leaves no window.
def job_env(tmp_path):
    from test_jobs import FakeSystemd
    from yerk_ai.jobs import Env
    priv, state = tmp_path / "private", tmp_path / "state"
    priv.mkdir()
    state.mkdir()
    return priv, state, FakeSystemd(tmp_path / "units"), Env(sys.executable, Path(__file__).resolve().parents[1], priv, state)


def test_a_runs_making_keeps_no_stamp_of_another_taking_whatever_comes_between_its_two_reads(tmp_path, monkeypatch):
    from yerk_ai import jobs
    from yerk_ai.ledger import Ledger
    priv, state, sd, env = job_env(tmp_path)
    assert jobs.schedule_add(priv / jobs.FILE, sd, env, "n1", "note", "*:00", "a made-up note", "r", "UTC", made="made-for-a")["ok"]
    job = jobs.load(priv / jobs.FILE, now=0)[0]["n1"]
    real_stamped, real_taken, inside, reads = jobs.stamped, jobs.taken, [False], []

    def between():                                       # the stand-in: a remove and an add of the same job, for another audience
        jobs.end(state, "n1")
        jobs.stamp(state, "n1", "r", "made-for-b", jobs.take(state, "n1", job))

    def read(real, *a, **k):
        top = not inside[0]
        inside[0] = True
        try:
            got = real(*a, **k)
        finally:
            inside[0] = not top
        if top and (reads.append(real.__name__) or len(reads) == 1):
            between()
        return got
    monkeypatch.setattr(jobs, "stamped", lambda *a, **k: read(real_stamped, *a, **k))
    monkeypatch.setattr(jobs, "taken", lambda *a, **k: read(real_taken, *a, **k))
    assert jobs.run("n1", priv, state, units=sd, handoff=lambda payload: {"ok": True}) == 0
    monkeypatch.undo()
    run, = Ledger(state / "ledger.sqlite").job_runs()
    assert run["made"] in ("", jobs.stamped(state, "n1", "r", run["generation"])), (reads, dict(run))


def test_a_one_shots_end_never_takes_out_a_job_set_again_under_its_name_meanwhile(tmp_path, monkeypatch):
    from yerk_ai import jobs
    priv, state, sd, env = job_env(tmp_path)
    assert jobs.schedule_add(priv / jobs.FILE, sd, env, "o1", "note", "2099-01-03 10:00", "a made-up note", "r", "UTC", made="made-for-a")["ok"]
    real, again, acting = jobs.remove, [], []

    def remove(path, name, *a, **k):                     # the stand-in: the tool's remove and add of the name, as the run's end begins
        if not acting:
            acting.append(name)
            again.append(jobs.schedule_remove(path, sd, env, name))
            again.append(jobs.schedule_add(path, sd, env, name, "note", "2099-01-04 10:00", "a made-up note set again", "r", "UTC",
                                           made="made-for-b"))
        return real(path, name, *a, **k)
    monkeypatch.setattr(jobs, "remove", remove)
    jobs.run("o1", priv, state, units=sd, handoff=lambda payload: {"ok": True})
    monkeypatch.undo()
    assert [r["ok"] for r in again] == [True, True]
    kept = jobs.load(priv / jobs.FILE, now=0)[0]
    assert "o1" in kept and kept["o1"].payload == "a made-up note set again" and jobs.stamped(state, "o1", "r") == "made-for-b"


def test_two_adds_of_one_name_at_once_never_both_take_a_taking(tmp_path, monkeypatch):
    import fcntl
    import threading
    from yerk_ai import jobs
    priv, state, sd, env = job_env(tmp_path)
    path, real, second, other, acting = priv / jobs.FILE, jobs.take, [], [], []

    def add_b():
        second.append(jobs.schedule_add(path, sd, env, "a1", "note", "*:30", "a made-up note of b", "r", "UTC", made="made-for-b"))

    def take(state_, name, job, *a, **k):                # the stand-in: the second add, as the first takes its taking
        if not acting:
            acting.append(name)
            with open(path.with_name(f".{path.name}.lock"), "w") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)      # the file free here: the second add runs whole now
                    fcntl.flock(f, fcntl.LOCK_UN)
                except BlockingIOError:                  # the first holds it: the second waits for it, then reads the name there
                    other.append(threading.Thread(target=add_b))
                    other[0].start()
            if not other:
                add_b()
        return real(state_, name, job, *a, **k)
    monkeypatch.setattr(jobs, "take", take)
    first = jobs.schedule_add(path, sd, env, "a1", "note", "*:00", "a made-up note of a", "r", "UTC", made="made-for-a")
    for t in other:
        t.join()
    monkeypatch.undo()
    oks = [r["ok"] for r in (first, *second)]
    job = jobs.load(path, now=0)[0]["a1"]
    won = "made-for-a" if first["ok"] else "made-for-b"
    assert sorted(oks) == [False, True], (first, second)
    assert jobs.stamped(state, "a1", "r") == won and jobs.held(state, "a1") == jobs.fingerprint(job), (first, second)


def test_a_second_start_of_a_rooms_own_worker_while_the_first_waits_in_its_start_is_refused(tmp_path, monkeypatch):
    """D3's window (fix 15): one at a time was read from the ledger, whose row a start writes after its waits (the hold's, the
    line's); a second start inside them passed. The stand-in: the room's own tool again, while the first start waits there."""
    from test_people_workers import ROOM, go, people
    p = people(tmp_path, monkeypatch)
    assert p.y.people(ROOM), "the road was not driven: not a room with people"
    real, second = p.y.workers.held, []

    async def held():
        if not second:
            second.append({})
            second[0] = await p.y.tool_worker(ROOM, {"action": "start", "brief": "A made-up second brief."})
        return await real()
    monkeypatch.setattr(p.y.workers, "held", held)
    first, = go(p.y.tool_worker(ROOM, {"action": "start", "brief": "A made-up first brief."}))
    mine = [r["id"] for r in p.y.ledger.workers(running=True) if r["room"] == ROOM]
    assert first.get("ok") and len(mine) == 1, (first, second, mine)
    assert second == [{"ok": False, "line": words.WORKER_HERE_ONE.format(id=first["id"])}], second


# BUILD 46 C5e fix 1: no tool of a room's site opens a name by path in a room's folder. The post's folder was pinned by its
# fd, but each name inside it that an external tool opened by path was looked up at the open: a link the room's shell put
# at that name after the sweep was followed with the owner's rights. Each tool now writes in a folder of the call's own in
# the room's own folder (nolink.scratch), each output made new in the held folder by a rename through the two fds; each
# name read after a check is opened O_NOFOLLOW through the held fd. The judge's tests (O1, O2, O4, O5, M1, M2, M3, H1) and
# this build's own.
def holding(root: Path, line: str) -> list[str]:
    """Every file under `root` (links not followed) whose bytes carry `line`."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and not p.is_symlink() and line.encode() in p.read_bytes())


@FFMPEG
def test_o1_a_link_put_at_the_videos_own_name_after_the_sweep_takes_no_byte_of_the_pull_outside(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, post = outside_of(tmp_path), work / watch.FOLDER / watch.slug(REEL)
    real, planted = watch.saved, []

    def saved(folder):                                   # the stand-in shell: after the sweep, before the pull, a link at the
        if not planted:                                  # name the stand-in yt-dlp writes by path (-o video.%(ext)s)
            (post / "video.mp4").symlink_to(outside / "pulled.mp4")
            planted.append(1)
        return real(folder)
    monkeypatch.setattr(watch, "saved", saved)
    r = asyncio.run(y.tool_watch("example-room", REEL, 2))
    assert planted
    assert landed(outside) == [], r


@FFMPEG
def test_o1_a_link_put_at_the_next_frames_own_name_after_the_old_frames_went_takes_no_picture_outside(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, post = outside_of(tmp_path), work / watch.FOLDER / watch.slug(REEL)
    real, planted = watch.last, []

    def last(text):                                      # the stand-in shell: once frame 1 is cut (stills' sweep of old frames
        if not planted and list(post.glob("frame-01-*.jpg")):    # long done), a link at frame 2's name, which ffmpeg -y writes by path
            seconds = watch.probe(post / "video.mp4")[0]
            t = seconds * 1.5 / 2
            (post / f"frame-02-{int(t) // 60:02d}m{int(t) % 60:02d}s.jpg").symlink_to(outside / "frame.jpg")
            planted.append(1)
        return real(text)
    monkeypatch.setattr(watch, "last", last)
    r = asyncio.run(y.tool_watch("example-room", REEL, 2))
    assert planted
    assert landed(outside) == [], r


@FFMPEG
def test_a_link_put_at_the_caption_tracks_own_name_after_the_sweep_takes_no_track_outside(tmp_path, monkeypatch, clips):  # noqa: F811
    """The captions' yt-dlp (-o <folder>/captions, its captions.<lang>.json3): a link at the track's name in the post's folder,
    put after the sweep and before the track is saved, takes nothing outside; the track is saved in the call's own folder."""
    from yerk_ai import captions
    from test_watch_video import CUES, TALK, page
    y, work, _ = room(tmp_path, monkeypatch, clips, info=page(manual=("en",)), json3=CUES)
    outside, post = outside_of(tmp_path), work / watch.FOLDER / watch.slug(TALK)
    real, planted = captions.track, []

    def track(info):                                     # the stand-in shell: after the -J answer, before the track's pull
        planted.append((post / "captions.en.json3").symlink_to(outside / "track.json3"))
        return real(info)
    monkeypatch.setattr(captions, "track", track)
    r = asyncio.run(y.tool_watch("example-room", TALK, 1))
    assert planted
    assert landed(outside) == [], r
    assert r["ok"] and r["source"] == "captions" and (post / "video.transcript.txt").is_file() and not (post / "video.transcript.txt").is_symlink()


@FFMPEG
def test_mine_m2_transcribes_scratch_made_in_the_held_post_folder_swapped_for_a_link_takes_no_chunk_outside(tmp_path, monkeypatch, clips):  # noqa: F811
    """The judge's M2: transcribe's scratch was made inside the audio's own folder (dir=audio.parent), from watch.run the
    post's folder held, which the room's shell writes; ffmpeg cut the chunks into it by path. The stand-in swaps the scratch
    for a link where the shell can reach it (in the post's folder); it is now made elsewhere, so it swaps nothing there."""
    import shutil
    from yerk_ai import transcribe
    outside = outside_of(tmp_path)
    (home := tmp_path / "rooms" / "example-room" / "work").mkdir(parents=True)
    (key := tmp_path / "openai.key").write_text("a-made-up-key\n")
    real, acted, r = transcribe.chunks, [], None

    def chunks(audio, into):                             # the stand-in shell: the run's scratch, once made, swapped for a link
        if (held.real / into.name).exists():             # where the shell writes: in the post's folder
            swapped(held.real / into.name, outside)
        acted.append(into.name)
        return real(audio, into)

    def post(*a, **k):
        raise transcribe.Failed("no network here")
    monkeypatch.setattr(transcribe, "chunks", chunks)
    monkeypatch.setattr(transcribe, "post", post)
    with nolink.Folder(home.parent, "work", "videos", "post", mode=0o700) as held:     # the post's folder, held as watch.held holds it
        shutil.copy(clips["sound"], held.proc() / "video.mp4")
        try:
            r = transcribe.run(held.proc() / "video.mp4", key, tmp_path / "none.key", lambda *a: None)
        except Exception as e:                           # whatever the scratch's cleanup through a link raises: the landing is what counts
            r = {"raised": type(e).__name__}
    assert acted, r
    assert landed(outside) == [], r


@FFMPEG
def test_mine_m1_a_link_put_at_the_transcripts_own_name_after_it_is_written_reads_nothing_of_the_owners_into_the_answer(tmp_path, monkeypatch, clips):  # noqa: F811
    from yerk_ai import transcribe
    from yerk_ai.config import write_private
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside = outside_of(tmp_path)
    (secret := outside / "notes.txt").write_text(CANARY + "\n")
    acted = []

    def fake(audio, *a, **k):                            # the stand-in transcribe: its transcript beside the audio, as the
        out = write_private(audio.with_name(f"{audio.stem}.transcript.txt"), "[00:00:00 -> 00:00:04] a made-up line\n")
        out.unlink()                                     # real one writes it; then the stand-in shell: a link at its name
        out.symlink_to(secret)
        acted.append(str(out))
        return {"ok": True, "file": str(out), "text": "a made-up line"}
    monkeypatch.setattr(transcribe, "run", fake)
    r = asyncio.run(y.tool_watch("example-room", REEL, 2))
    assert acted, r
    assert CANARY not in json.dumps(r), r


def owners_video(outside: Path, name: str = "owners.mp4") -> Path:
    """A video of the owner's own outside the room: 7 s at 160x120 with a tone, so a length or a frame read from it shows
    (the room's is 4 s at 320x240)."""
    import subprocess
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=7:size=160x120:rate=10", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=7", "-shortest", "-c:v", "mpeg4", "-c:a", "aac", "-f", "mp4", str(v := outside / name)],
                   check=True, capture_output=True)
    return v


def widths(post: Path) -> list[int]:
    """Each frame's width in the post's folder, as ffprobe reads it."""
    import subprocess
    return [int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width", "-of", "csv=p=0", str(f)],
                               capture_output=True, text=True).stdout.strip() or 0) for f in sorted(post.glob("frame-*.jpg"))]


@FFMPEG
def test_a_link_put_at_the_videos_name_after_its_check_feeds_nothing_of_the_owners_to_the_probe(tmp_path, monkeypatch, clips):  # noqa: F811
    """saved() checks the post's video.mp4 (a plain file, never a link) and probe read it by its name after: a link put there
    between them fed the owner's file to ffprobe, and then to ffmpeg's frames. Now it is opened O_NOFOLLOW through the held
    folder and the tools are given that open file."""
    import shutil
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, post = outside_of(tmp_path), work / watch.FOLDER / watch.slug(REEL)
    post.mkdir(parents=True)
    shutil.copy(clips["sound"], post / "video.mp4")      # pulled before: saved() finds it and the call reuses it, its
    (post / "video.transcript.txt").write_text("[00:00:00 -> 00:00:04] a made-up line\n")     # transcript with it (no captions step)
    theirs, real, acted = owners_video(outside), watch.saved, []

    def saved(folder):                                   # the stand-in shell: once saved() has checked the video, a link at its name
        got = real(folder)
        if got is not None and not acted:
            (post / "video.mp4").unlink()
            (post / "video.mp4").symlink_to(theirs)
            acted.append(1)
        return got
    monkeypatch.setattr(watch, "saved", saved)
    r = asyncio.run(y.tool_watch("example-room", REEL, 2))
    assert acted, r
    assert r.get("seconds") != 7.0 and [w for w in widths(post) if w != 320] == [], r


@FFMPEG
def test_a_link_put_at_the_videos_name_after_the_probe_cuts_no_frame_of_the_owners(tmp_path, monkeypatch, clips):  # noqa: F811
    """The same between probe and stills: ffmpeg read video.mp4 by its name for each frame."""
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, post = outside_of(tmp_path), work / watch.FOLDER / watch.slug(REEL)
    theirs, real, acted = owners_video(outside), watch.probe, []

    def probe(video):                                    # the stand-in shell: the probe read the room's video; then a link
        got = real(video)
        if not acted:
            (post / "video.mp4").unlink()
            (post / "video.mp4").symlink_to(theirs)
            acted.append(1)
        return got
    monkeypatch.setattr(watch, "probe", probe)
    r = asyncio.run(y.tool_watch("example-room", REEL, 2))
    assert acted, r
    assert [w for w in widths(post) if w != 320] == [], r


def test_mine_m3_a_files_folder_swapped_for_a_link_while_it_is_transcribed_takes_no_transcript_outside(tmp_path, monkeypatch):
    from yerk_ai import transcribe
    from test_transcribe import seg, setup
    outside = outside_of(tmp_path)
    audio, keys, rows, calls = setup(tmp_path, monkeypatch, [8000 * 30], {("openai", 0): {"segments": [seg(0, 2, "A made-up line.")]}},
                                     groq=None)
    real, acted = transcribe.post, []

    def post(*a, **k):                                   # the stand-in shell, while the transcription's call is out
        if not acted:
            swapped(audio.parent, outside)
            acted.append(1)
        return real(*a, **k)
    monkeypatch.setattr(transcribe, "post", post)
    r = transcribe.run(audio, keys[0], keys[1], lambda *a: rows.append(a))
    assert acted, r
    assert landed(outside) == [], r


def test_the_transcribe_tools_file_folder_swapped_for_a_link_while_it_is_transcribed_takes_no_transcript_outside(tmp_path, monkeypatch):
    """The transcribe tool holds the room's own file's folder from the room's own folder for the whole run (the daemon's
    held_file): the folder swapped for a link while the transcription's call is out takes nothing outside, and the
    transcript is in the folder held."""
    from yerk_ai import transcribe
    from test_transcribe import seg, setup
    outside = outside_of(tmp_path)
    (keys := tmp_path / "keys").mkdir()
    setup(keys, monkeypatch, [8000 * 30], {("openai", 0): {"segments": [seg(0, 2, "A made-up line.")]}}, groq=None)
    (box := tmp_path / "state" / "rooms" / "example-room" / "work" / "inbox" / "5").mkdir(parents=True)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path / "state")
    y.add_room("example-room", ConsoleChannel())
    (box / "memo.ogg").write_bytes(b"OggS")
    monkeypatch.setattr(transcribe, "key", lambda p: "sk-a-made-up-key" if p == y.memory.embeddings_key else "")
    real, acted = transcribe.post, []

    def post(*a, **k):                                   # the stand-in shell: the daemon checked the file; its folder swapped
        if not acted:
            swapped(box, outside)
            acted.append(1)
        return real(*a, **k)
    monkeypatch.setattr(transcribe, "post", post)
    r = asyncio.run(y.tool_transcribe("example-room", str(box / "memo.ogg")))
    assert acted, r
    assert landed(outside) == [], r
    assert r["ok"] and r["file"] == str(box / "memo.transcript.txt") and (box.with_name("5-aside") / "memo.transcript.txt").is_file(), r


@FFMPEG
def test_a_watched_files_folder_swapped_for_a_link_while_it_is_watched_takes_no_transcript_outside(tmp_path, monkeypatch, clips):  # noqa: F811
    """watch's file road (`path`): its folder in the inbox was read and written by path, held by nothing. Now the daemon
    holds it from the room's own folder for the whole call: a swap for a link to a folder of the owner's holding a file of
    the same name reads nothing of it and puts no transcript there."""
    from test_watch_video import hearing
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, p = outside_of(tmp_path), sent(work, clips)
    owners_video(outside, "clip.mov")                    # the owner's file of the same name
    hearing(monkeypatch)
    real, acted = watch.probe, []

    def probe(video):                                    # the stand-in shell: the daemon checked the file; its folder swapped
        if not acted:
            swapped(p.parent, outside)
            acted.append(1)
        return real(video)
    monkeypatch.setattr(watch, "probe", probe)
    r = look(y, p, 2)
    assert acted, r
    assert [f for f in landed(outside) if f != "clip.mov"] == [] and r.get("seconds") != 7.0, r
    assert r["ok"] and r["transcript"] and (p.parent.with_name(f"{p.parent.name}-aside") / "clip.transcript.txt").is_file(), r


# O2: the document's folder swapped for a link to a folder of the owner's between the daemon's check and the sandbox's bind
# of it by path; swapped back before the PDF is settled through the folder held at the write. The hold is now taken before
# the run (held runs before box), so the stand-in puts the folder back after the call as well.
def swap_back(folder: Path, acted: list[str]) -> None:
    if acted == ["swapped"] and folder.is_symlink():
        folder.unlink()
        folder.with_name(f"{folder.name}-aside").rename(folder)
        acted.append("back")


def tex_swap(tmp_path, monkeypatch, y, work):
    outside, drafts = outside_of(tmp_path), work / "drafts"
    drafts.mkdir()
    (doc := drafts / "report.tex").write_text("\\documentclass{article}\n\\begin{document}\nA placeholder.\n\\end{document}\n")
    (outside / "report.tex").write_text(f"% {CANARY}\n")          # the owner's file of the same name
    real_box, real_held, acted = render.box, render.held, []

    def box(*a, **k):                                    # the stand-in shell: as the sandbox is composed, the folder swapped
        if not acted:
            drafts.rename(drafts.with_name("drafts-aside"))
            drafts.symlink_to(outside, target_is_directory=True)
            acted.append("swapped")
        return real_box(*a, **k)

    def held(d):                                         # ... and put back before the PDF is settled beside the document
        swap_back(drafts, acted)
        return real_held(d)
    monkeypatch.setattr(render, "box", box)
    monkeypatch.setattr(render, "held", held)
    r = asyncio.run(y.tool_render("example-room", str(doc)))
    swap_back(drafts, acted)
    return r, acted


def boxed():
    from yerk_ai.channels import page
    return page.sandbox_starts() and os.access("/usr/bin/python3", os.X_OK)


@pytest.mark.skipif(not boxed(), reason="bubblewrap cannot start here")
def test_o2_a_documents_folder_swapped_for_a_link_before_the_sandbox_binds_it_renders_nothing_of_the_owners_into_the_room(tmp_path, monkeypatch):
    from test_render import tex_room
    y, work, _ = tex_room(tmp_path, monkeypatch)
    r, acted = tex_swap(tmp_path, monkeypatch, y, work)
    assert acted == ["swapped", "back"], (acted, r)
    assert holding(work, CANARY) == [], r


STAND_IN_BWRAP = '''
import os, sys
a, i, binds, chdir = sys.argv[1:], 0, {}, None
while i < len(a) and a[i].startswith("--"):
    o = a[i]
    if o in ("--ro-bind", "--bind", "--ro-bind-try"):
        binds[a[i + 2]] = a[i + 1]
        i += 3
    elif o in ("--ro-bind-fd", "--bind-fd"):            # a bind from an open fd: the folder it holds, as bwrap binds one
        binds[a[i + 2]] = f"/proc/self/fd/{a[i + 1]}"
        i += 3
    elif o in ("--setenv", "--symlink"):
        if o == "--setenv":
            os.environ[a[i + 1]] = a[i + 2]
        i += 3
    elif o in ("--chdir", "--proc", "--dev", "--tmpfs"):
        chdir = a[i + 1] if o == "--chdir" else chdir
        i += 2
    else:
        i += 1
os.chdir(os.path.realpath(binds[chdir]))         # a bind's source opened by its path, a link on it followed, as bwrap does
os.execvp(a[i], a[i:])
'''
STAND_IN_LATEXMK = '''
import sys
from pathlib import Path
args = sys.argv[1:]
out, src = Path(next(x for x in args if x.startswith("-outdir=")).split("=", 1)[1]), Path(args[-1])
seen = src.read_bytes()
objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>"]
pdf, at = b"%PDF-1.4\\n%" + seen.replace(b"\\n", b" ") + b"\\n", []
for i, o in enumerate(objs, 1):
    at.append(len(pdf))
    pdf += ("%d 0 obj\\n%s\\nendobj\\n" % (i, o)).encode()
xref = len(pdf)
pdf += ("xref\\n0 %d\\n0000000000 65535 f \\n" % (len(objs) + 1)).encode() + b"".join(b"%010d 00000 n \\n" % x for x in at)
pdf += ("trailer\\n<< /Size %d /Root 1 0 R >>\\nstartxref\\n%d\\n%%%%EOF\\n" % (len(objs) + 1, xref)).encode()
(out / (src.stem + ".pdf")).write_bytes(pdf)
'''


def test_o2_the_same_swap_with_a_stand_in_sandbox_that_binds_by_path_as_bwrap_does(tmp_path, monkeypatch):
    from test_render import room as render_room
    y, work, bin_ = render_room(tmp_path, monkeypatch)
    for name, body in (("bwrap", STAND_IN_BWRAP), ("latexmk", STAND_IN_LATEXMK)):
        (bin_ / name).write_text(f"#!{sys.executable}{body}")
        (bin_ / name).chmod(0o755)
    for p in render.TEX:
        (bin_ / p).touch()
        (bin_ / p).chmod(0o755)
    r, acted = tex_swap(tmp_path, monkeypatch, y, work)
    assert acted == ["swapped", "back"], (acted, r)
    assert holding(work, CANARY) == [], r


@pytest.mark.skipif(not boxed(), reason="bubblewrap cannot start here")
def test_a_pages_folder_swapped_for_a_link_before_the_sandbox_binds_it_draws_nothing_of_the_owners(tmp_path, monkeypatch):
    """The page picture: page_box bound the page's folder by its path and Chromium was sent to the page by it; the folder
    swapped for a link to a folder of the owner's holding a page of the same name drew that page into the room's picture.
    Now the folder held before the run is bound by its fd. The fake Chromium, in the real sandbox, reads the page at its
    URL's path and carries what it read back in its PNG."""
    from test_render import PAGE_DOC, page_room
    y, work, _, cr = page_room(tmp_path, monkeypatch)
    outside, cards = outside_of(tmp_path), work / "cards"
    cards.mkdir()
    (doc := cards / "card.html").write_text(PAGE_DOC)
    (outside / "card.html").write_text(f"<!doctype html><p>{CANARY}</p>")    # the owner's page of the same name
    (cr / "chromium.json").write_text(json.dumps({"h": 300, "read": {"page": str(doc)}}))
    real_box, real_held, acted = render.page_box, render.held, []

    def page_box(*a, **k):                               # the stand-in shell: as the sandbox is composed, the folder swapped
        if not acted:
            cards.rename(cards.with_name("cards-aside"))
            cards.symlink_to(outside, target_is_directory=True)
            acted.append("swapped")
        return real_box(*a, **k)

    def held(d):                                         # ... and put back before the picture is settled beside the page
        swap_back(cards, acted)
        return real_held(d)
    monkeypatch.setattr(render, "page_box", page_box)
    monkeypatch.setattr(render, "held", held)
    r = asyncio.run(y.tool_render("example-room", str(doc)))
    swap_back(cards, acted)
    assert acted == ["swapped", "back"], (acted, r)
    assert holding(work, CANARY) == [], r
    assert r["ok"] and "A placeholder card." in (cards / "card.png").read_bytes().decode(errors="replace"), r     # the room's own page


@FFMPEG
def test_a_pictures_folder_swapped_for_a_link_after_its_check_zooms_nothing_of_the_owners(tmp_path, monkeypatch, clips):  # noqa: F811
    """The zoom source (C5d's zoom): the picture was read by its path, its header and ffmpeg's input, after the daemon's
    check; its folder swapped for a link to a folder of the owner's holding a picture of the same name zoomed that one.
    Now it is opened once through its folder held from the room's own. The room's picture is square, the owner's 2:1."""
    import struct
    from yerk_ai import pictures
    from test_zoom import made, png
    from test_zoom import room as zoom_room
    y, inbox = zoom_room(tmp_path)
    outside = outside_of(tmp_path)
    (pic := inbox / "scan.png").write_bytes(png(64, 64))
    made(outside / "scan.png", "80x40")                  # the owner's picture of the same name
    real, acted = pictures.size, []

    def size(path):                                      # the stand-in shell: the daemon checked the picture; its folder swapped
        if not acted:
            swapped(inbox, outside)
            acted.append(1)
        return real(path)
    monkeypatch.setattr(pictures, "size", size)
    r = asyncio.run(y.tool_zoom("example-room", str(pic), 0.0, 0.0, 1.0, 1.0))
    assert acted, r
    assert r.get("box_px") != [0, 0, 80, 40], r
    w, h = struct.unpack(">II", Path(r["file"]).read_bytes()[16:24])
    assert r["ok"] and w == h, r


# G5: a people worker's unit bound its room's work/browser read-only by its path, which systemd resolves at the unit's
# setup (src/core/namespace.c, systemd 259 here: the source chased from the host's root, a link on it followed); the room's
# trusted shell could move browser/ aside and put a link at its name until its wall pinned the folder (test_room_browser_pin.py),
# and the unit is held to whatever stands there all the same. The stand-in unit chases each bind's source as systemd does and
# reports what that browser bind would show.
def browser_shown(p, cwd, env, between=lambda: None):
    """What the unit shows at its room's work/browser, each file under it, as systemd 259 sets the unit up (namespace.c): a
    bind's source chased to a path first (apply_one_mount, :1990) and that path's text handed to mount(2) later (:2057),
    `between` run between the two; a tmpfs (TemporaryFileSystem, mount_tmpfs :1559) has no source: an empty folder."""
    browser, shown = p.state / "rooms" / "family-room" / "work" / "browser", []
    for x in p.units.sandbox(cwd, env)[1::2]:
        kind, _, val = x.partition("=")
        src, _, dst = val.lstrip("-").rpartition(":") if kind.startswith("Bind") else ("", "", val.removesuffix(":ro"))
        if Path(dst) != browser:
            continue
        if kind.startswith("Bind"):
            path = os.path.realpath(src or dst)          # the chase: the source resolved to a path's text
            between()
            real = Path(os.path.realpath(path))          # mount(2) follows that text when it mounts
            shown.append(sorted(str(f.relative_to(real)) for f in real.rglob("*") if f.is_file()))
        elif kind == "TemporaryFileSystem":
            between()
            shown.append([])
    [only] = shown
    return only


def people_swap(tmp_path, monkeypatch, at):
    """A people worker started with the room's browser folder swapped for a link to a folder of the owner's, `at` "start"
    (in the start's waits, before its unit is launched) or "unit" (as the unit is set up); what each unit started showed."""
    from test_people_workers import people
    p = people(tmp_path, monkeypatch)
    outside, work = outside_of(tmp_path), p.state / "rooms" / "family-room" / "work"
    (outside / "notes.txt").write_text(CANARY + "\n")
    shown, real_held, real_start = [], p.y.workers.held, p.units.start

    async def held():                                    # the stand-in shell, in the start's waits
        if at == "start":
            swapped(work / "browser", outside)
        return await real_held()

    def start(unit, argv, env, cwd, out, err, cap, post):    # the stand-in unit: what systemd binds at its setup
        if at == "unit":
            swapped(work / "browser", outside)
        shown.append(browser_shown(p, cwd, env))
        return real_start(unit, argv, env, cwd, out, err, cap, post)
    monkeypatch.setattr(p.y.workers, "held", held)
    monkeypatch.setattr(p.units, "start", start)
    from test_people_workers import go
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "A made-up brief."}))
    return out, shown


def test_a_people_workers_browser_folder_swapped_for_a_link_before_its_unit_starts_starts_none(tmp_path, monkeypatch):
    out, shown = people_swap(tmp_path, monkeypatch, "start")
    assert [s for s in shown if any("notes.txt" in f for f in s)] == [], (out, shown)
    assert not out.get("ok") and shown == [], (out, shown)


def test_a_people_workers_browser_folder_swapped_for_a_link_as_its_unit_is_set_up_shows_nothing_there(tmp_path, monkeypatch):
    out, shown = people_swap(tmp_path, monkeypatch, "unit")
    assert [s for s in shown if any("notes.txt" in f for f in s)] == [], (out, shown)
    assert out.get("ok") and shown == [[]], (out, shown)                 # C5e fix 2, P5: hidden, its own tmpfs


# H1 (the lane's break: nolink.Folder.open without O_NOFOLLOW) lived against every file it touches: their races swap a
# FOLDER, which the held parts refuse. This one puts a link at the FILE's own name after the walk, before the read: the
# held folder is the real one, so only Folder.open's own O_NOFOLLOW refuses it
def test_h1_the_index_reads_nothing_through_a_link_put_at_an_uploads_own_name_after_its_walk(tmp_path, monkeypatch):
    inbox = tmp_path / "state" / "rooms" / "r" / "work" / "inbox"
    (inbox / "m1").mkdir(parents=True)
    (note := inbox / "m1" / "notes.md").write_text("a made-up plain note\n")
    outside = outside_of(tmp_path)
    (secret := outside / "notes.md").write_text(CANARY + "\n")
    idx = memindex.Index(tmp_path / "index.sqlite", memindex.Scope(roots=(inbox.resolve(),)))
    real, acted = memindex.Index.update, []

    def update(self, path, stat):                        # the stand-in shell: after the walk, before the read, a link at the
        if not acted:                                    # file's own name in its (real, held) folder
            note.unlink()
            note.symlink_to(secret)
            acted.append(1)
        return real(self, path, stat)
    monkeypatch.setattr(memindex.Index, "update", update)
    try:
        idx.sync()
        bodies = [b for (b,) in idx.conn.execute("SELECT body FROM chunks")]
    finally:
        idx.close()
    assert acted
    assert not any(CANARY in b for b in bodies), bodies


# O5 (W-post): who the room answers changes after the run's check (the write into the session) and before the post. The
# room hands each post its comparison (Room.fits through the channel's post_check), which the channel runs right before
# its send; the test's channel runs it as the adapter does and records only what it posted
def test_o5_w_post_a_reply_made_for_one_audience_is_never_posted_once_the_room_answers_another(tmp_path, monkeypatch):
    from test_audience import her_room, joined, rooms_shut, say, wait_idle  # noqa: F401  (rooms_shut: every Room shut after)
    from yerk_ai import room as rooms
    from yerk_ai.config import audience
    from yerk_ai.engine import RoomProcess
    OtherAudience = getattr(rooms, "OtherAudience", RuntimeError)    # a code with no post check never raises it
    y, room_, _ = her_room(tmp_path, monkeypatch)
    real, acted, posted, checks = RoomProcess.record, [], [], {}

    def record(self, turn, *a, **k):                     # the stand-in: the owner adds a person once the turn's reply is read,
        if CANARY in (turn.text or "") and not acted:    # before it is posted (between the check and the post)
            joined(y, 41)
            acted.append(1)
        return real(self, turn, *a, **k)
    monkeypatch.setattr(RoomProcess, "record", record)
    chan_reply = room_.channel.reply
    room_.channel.post_check = lambda name, key, fits: checks.__setitem__(key, fits)

    def reply(name, text, ids, card=None, key=None):
        if (fits := checks.pop(key, None)) is not None and not fits():    # as the adapter runs it, right before its send
            raise OtherAudience()
        posted.append((CANARY in text, room_.rp.spec.audience, audience("her-room", y.room_confs["her-room"])))
        return chan_reply(name, text, ids, card, key=key)
    room_.channel.reply = reply
    try:
        say(room_, y.ledger, "1", f"from the owner: {CANARY}")
        wait_idle(room_)
    finally:
        room_.shutdown()
    assert acted, posted
    assert [p for p in posted if p[0] and p[1] != p[2]] == [], posted


def test_a_reply_is_compared_with_who_the_room_answers_on_the_loop_right_before_its_send(dc, monkeypatch):  # noqa: F811
    """The comparison runs inside the post's own coroutine on the adapter's loop, where join_added changes who the room
    answers: a change that lands on the loop after the room's call and before the coroutine (the stand-in queues it there
    first) is seen, and nothing is sent. Made in the room's thread before the call, it would pass and the post go."""
    import contextlib
    from test_discord import ROOM_CH, on_a_loop
    from yerk_ai.room import OtherAudience
    d, client, _ = dc
    on_a_loop(d)()
    now, real_call = ["the room's audience as the session was made"], d._call

    def call(coro, wait=True):                          # the stand-in owner: a person added on the loop, queued there
        d.loop.call_soon_threadsafe(now.__setitem__, 0, "another")   # before the post's coroutine
        return real_call(coro, wait)
    monkeypatch.setattr(d, "_call", call)
    d.post_check("test-room", "t9", lambda: now[0] == "the room's audience as the session was made")
    with contextlib.suppress(OtherAudience):
        d.reply("test-room", f"a made-up reply carrying {CANARY}", ["5"], key="t9")
    assert now == ["another"]
    assert [m.content for m in client.chans[ROOM_CH].sent if CANARY in m.content] == []
    d.loop.call_soon_threadsafe(d.loop.stop)


# O4: schedule_add's failure road (its stamp could not be kept) removed, then ended outside the file's lock; a tool add of
# the name came between the two
def test_o4_an_adds_failure_road_never_ends_the_taking_of_an_add_of_the_name_that_came_between(tmp_path, monkeypatch):
    from yerk_ai import jobs
    priv, state, sd, env = job_env(tmp_path)
    path, real_stamp, real_remove, again = priv / jobs.FILE, jobs.stamp, jobs.remove, []

    def stamp(state_, name, room_, made, gen=""):        # the first add's stamp cannot be kept (a full disk)
        if made == "made-for-a":
            raise OSError(28, "No space left on device")
        return real_stamp(state_, name, room_, made, gen)

    def remove(p, name, *a, **k):                        # the stand-in: the tool's add of the name, between remove and end
        got = real_remove(p, name, *a, **k)
        if not again:
            again.append(jobs.schedule_add(p, sd, env, name, "note", "*:30", "a made-up note of b", "r", "UTC", made="made-for-b"))
        return got
    monkeypatch.setattr(jobs, "stamp", stamp)
    monkeypatch.setattr(jobs, "remove", remove)
    first = jobs.schedule_add(path, sd, env, "f1", "note", "*:00", "a made-up note of a", "r", "UTC", made="made-for-a")
    monkeypatch.undo()
    assert not first["ok"] and again and again[0]["ok"], (first, again)
    job = jobs.load(path, now=0)[0]["f1"]
    assert job.payload == "a made-up note of b"
    assert jobs.stamped(state, "f1", "r") == "made-for-b" and jobs.held(state, "f1") == jobs.fingerprint(job), (first, again)


def test_a_failed_adds_removal_takes_out_no_job_of_the_name_set_again_before_it(tmp_path, monkeypatch):
    """A failed add's removal reads, under the file's lock, that the name's taking is still its own (remove's `mine`): a job
    of the name taken out and set again by another add before the failed add's stamp failed stays in the file, taken and
    stamped as that add left it."""
    from yerk_ai import jobs
    priv, state, sd, env = job_env(tmp_path)
    path, real_stamp, again = priv / jobs.FILE, jobs.stamp, []

    def stamp(state_, name, room_, made, gen=""):        # the first add's stamp: meanwhile its job went and b set it again
        if made == "made-for-a" and not again:
            jobs.schedule_remove(path, sd, env, name)
            again.append(jobs.schedule_add(path, sd, env, name, "note", "*:30", "a made-up note of b", "r", "UTC", made="made-for-b"))
            raise OSError(28, "No space left on device")
        return real_stamp(state_, name, room_, made, gen)
    monkeypatch.setattr(jobs, "stamp", stamp)
    first = jobs.schedule_add(path, sd, env, "f2", "note", "*:00", "a made-up note of a", "r", "UTC", made="made-for-a")
    monkeypatch.undo()
    assert not first["ok"] and again and again[0]["ok"], (first, again)
    job = jobs.load(path, now=0)[0].get("f2")
    assert job is not None and job.payload == "a made-up note of b", (first, again)
    assert jobs.stamped(state, "f2", "r") == "made-for-b" and jobs.held(state, "f2") == jobs.fingerprint(job), (first, again)


# C5e fix 2, P1: every post of the `send` tool to the room's own channel (its text, a voice note, the words after it, a file
# and its caption) carries the comparison of who the calling session was made for with who the room answers now, under that
# post's own key, made on the adapter's loop inside the post's coroutine right before each send. The stand-in owner adds a
# person at the adapter's own step right before a send (its "before-post" pause), never a sleep.
def _send_room(tmp_path, monkeypatch):
    """her-room's daemon with the room's channel the Discord adapter on its stand-in client, its session made for the owner
    (one turn run first), and a made-up voice note and file in its work folder."""
    import base64
    from types import SimpleNamespace as NS
    from test_audience import her_room, say, wait_idle
    from test_discord import HOOK, OWNER, ROOM_CH, Client
    from yerk_ai.channels.discord import DiscordChannel
    y, room_, state = her_room(tmp_path, monkeypatch)
    say(room_, y.ledger, "1", "hello")
    wait_idle(room_)
    client, sent_voice = Client(), []

    async def send_message(channel_id, *, params):        # the voice form, as Discord answers it
        sent_voice.append(channel_id)
        return {"id": str(4000 + len(sent_voice)), "flags": 8192}
    client.http = NS(send_message=send_message)
    d = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=client, state=state)
    d.add_room(ROOM_CH, room_)
    y.channels["her-room"] = d
    work = state / "rooms" / "her-room" / "work"
    (ogg := work / "hello.ogg").write_bytes(b"OggS" + bytes(range(40)))
    voice_note.sidecar(ogg).write_text(json.dumps({"bytes": ogg.stat().st_size, "duration": 1.5,
                                                   "waveform": base64.b64encode(bytes(range(0, 64, 4))).decode()}))
    (doc := work / "notes.txt").write_text("a made-up file\n")
    return y, room_, d, client, sent_voice, ogg, doc


def _added_at_a_post(y, d, monkeypatch, nth=1):
    """The stand-in owner: a person added to her-room on the adapter's loop at its `nth` step right before a send."""
    from test_audience import joined
    real, seen = d._debug_pause, []

    async def pause(point):
        if point == "before-post":
            seen.append(1)
            if len(seen) == nth:
                joined(y, 41)
        await real(point)
    monkeypatch.setattr(d, "_debug_pause", pause)
    return seen


def _said(client):
    from test_discord import ROOM_CH
    return [m for m in client.chans[ROOM_CH].sent if CANARY in (m.content or "")]


def test_p1_a_voice_note_and_its_words_made_for_the_owner_go_out_of_the_room_not_once_it_answers_another(tmp_path, monkeypatch):
    y, room_, d, client, voice, ogg, _ = _send_room(tmp_path, monkeypatch)
    try:
        seen = _added_at_a_post(y, d, monkeypatch)
        out = asyncio.run(y.tool_send("her-room", f"the words of a note: {CANARY}", str(ogg), "her-room", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    assert seen
    assert voice == [] and _said(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, (voice, out)


def test_p1_the_words_after_a_voice_note_are_compared_under_their_own_key_right_before_their_send(tmp_path, monkeypatch):
    y, room_, d, client, voice, ogg, _ = _send_room(tmp_path, monkeypatch)
    try:
        seen = _added_at_a_post(y, d, monkeypatch, nth=2)     # the note went, made for who the room answered then
        out = asyncio.run(y.tool_send("her-room", f"the words of a note: {CANARY}", str(ogg), "her-room", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    assert len(seen) == 2 and len(voice) == 1
    assert _said(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, out


def test_p1_a_file_and_its_caption_made_for_the_owner_go_out_of_the_room_not_once_it_answers_another(tmp_path, monkeypatch):
    y, room_, d, client, _, _, doc = _send_room(tmp_path, monkeypatch)
    try:
        seen = _added_at_a_post(y, d, monkeypatch)
        out = asyncio.run(y.tool_send("her-room", f"a caption: {CANARY}", str(doc), "her-room", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    from test_discord import ROOM_CH
    assert seen
    assert client.chans[ROOM_CH].sent == [] and out == {"ok": False, "error": words.POST_OTHERS}, out
    [row] = [r for r in y.ledger.deliveries("her-room") if r["kind"] == "file"]
    assert row["state"] == "failed" and row["error"] == words.POST_OTHERS


def test_p1_a_voice_note_refused_as_voice_is_compared_again_before_it_goes_as_the_plain_file(tmp_path, monkeypatch):
    import discord
    from types import SimpleNamespace as NS
    from test_audience import joined
    y, room_, d, client, _, ogg, _ = _send_room(tmp_path, monkeypatch)

    async def refuse(channel_id, *, params):              # Discord refuses the voice form; the owner adds a person meanwhile
        joined(y, 41)
        raise discord.HTTPException(NS(status=400, reason="Bad Request"), {"code": 50035, "message": "Invalid Form Body"})
    client.http = NS(send_message=refuse)
    try:
        out = asyncio.run(y.tool_send("her-room", "", str(ogg), "her-room", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    from test_discord import ROOM_CH
    assert client.chans[ROOM_CH].sent == [] and out == {"ok": False, "error": words.POST_OTHERS}, out


def test_p1_a_text_lost_on_the_connection_is_compared_again_before_it_is_sent_once_more(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    from test_discord import ROOM_CH
    ch, real = client.chans[ROOM_CH], client.chans[ROOM_CH].send

    async def lost(content=None, file=None, nonce=None):  # the first try dies on the connection; a person added meanwhile
        ch.send = real
        joined(y, 41)
        raise OSError("connection reset")
    ch.send = lost
    try:
        out = asyncio.run(y.tool_send("her-room", f"a made-up line: {CANARY}", "", "her-room", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    assert _said(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, out


def test_p1_the_plain_road_a_voice_note_its_words_a_file_and_a_text_all_go(tmp_path, monkeypatch):
    y, room_, d, client, voice, ogg, doc = _send_room(tmp_path, monkeypatch)
    try:
        notes = asyncio.run(y.tool_send("her-room", f"the words of a note: {CANARY}", str(ogg), "her-room", made=audience("her-room", y.room_confs["her-room"])))
        filed = asyncio.run(y.tool_send("her-room", f"a caption: {CANARY}", str(doc), "her-room", made=audience("her-room", y.room_confs["her-room"])))
        said = asyncio.run(y.tool_send("her-room", f"a line: {CANARY}", "", "her-room", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    assert notes["ok"] and filed["ok"] and said["ok"], (notes, filed, said)
    assert len(voice) == 1 and len(_said(client)) == 3
    assert d.checks == {}                                  # every comparison taken by its own post


# C5e fix 2, P2: a card's text waits with its own comparison, the comparison of every session whose words it holds; the edit
# that shows it makes that comparison on the loop right before the edit, never the room's newest. The stand-in holds each
# edit the room's progress schedules and runs it at the step the test names (never a sleep).
def _card_room(tmp_path, d, monkeypatch, people=(21,), hold=True):
    """test-room as a Room on the Discord adapter `d`, its conf a family room's answering `people`; with `hold`, the
    adapter's scheduled edits held (`held`) until the test runs them and the turn's card up."""
    from types import SimpleNamespace as NS
    from yerk_ai.accounts import Account, Cooldowns
    from yerk_ai.config import audience, table
    from yerk_ai.engine import RoomSpec
    from yerk_ai.lifted.classify import FailureTable
    from yerk_ai.room import Room
    conf = {"privacy": "family", "tools": ["Read"], "people": list(people)}
    spec = lambda: RoomSpec(room="test-room", model="m", cwd=tmp_path, tools=["Read"], audience=audience("test-room", conf))  # noqa: E731
    room = Room("test-room", conf, spec, [Account("one", tmp_path / "cfg1")], d, tmp_path, d.ledger,
                FailureTable.load(table("failures.toml")), Cooldowns(tmp_path / "cooldowns.json"))
    held: list = []
    if hold:
        monkeypatch.setattr(d, "_call", lambda coro, wait=True: held.append(coro))
        asyncio.run(d._open("test-room", "working on it", "turn"))
    made = lambda: setattr(room, "rp", NS(spec=NS(audience=audience("test-room", conf)), alive=lambda: False))  # noqa: E731
    return room, conf, held, made


def _said_on_card(room, text, block=False):
    from types import SimpleNamespace as NS
    turn = NS(replayed=0, reached=0)
    if block:                                              # a new text block: the card's narration starts again
        room._on_event(turn, {"type": "stream_event", "event": {"type": "content_block_start", "index": 0,
                                                               "content_block": {"type": "text"}}})
    room._on_event(turn, {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                           "delta": {"type": "text_delta", "text": text}}})


def test_p2_an_old_sessions_card_text_waiting_is_not_shown_under_the_next_sessions_comparison(dc, tmp_path, monkeypatch):  # noqa: F811
    from test_discord import ROOM_CH
    d, client, _ = dc
    room, conf, held, made = _card_room(tmp_path, d, monkeypatch)
    made()                                                 # the session made for who the room answers
    _said_on_card(room, f"{MARK} the old session's words")   # waiting on the edit limit: its edit held
    conf["people"] = [21, 41]                              # the owner adds a person; a session made for them runs on the
    made()                                                 # next turn's card (its open held too, the old edit before it)
    room._new_card()
    real = d.progress

    def progress(name, text, *a, **k):                     # the loop's edit runs between the room's _guard and its progress
        while held:
            asyncio.run(held.pop(0))
        return real(name, text, *a, **k)
    monkeypatch.setattr(d, "progress", progress)
    _said_on_card(room, "the new session's words", block=True)
    for coro in held:
        coro.close()
    assert [e for e in client.chans[ROOM_CH].sent[0].edits if MARK in e] == []


def test_p2_a_card_still_holding_an_earlier_sessions_words_is_not_shown_once_the_room_answers_others(dc, tmp_path, monkeypatch):  # noqa: F811
    from test_discord import ROOM_CH
    d, client, _ = dc
    room, conf, held, made = _card_room(tmp_path, d, monkeypatch)
    made()
    _said_on_card(room, f"{MARK} the old session's words")   # its edit held: never shown while the room answered them
    conf["people"] = [21, 41]                              # a run that changed audience mid-turn: the card stays the turn's
    made()
    room._on_event(NS_TURN, {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                                           "input": {"file_path": "notes.md"}}]}})
    while held:
        asyncio.run(held.pop(0))
    assert [e for e in client.chans[ROOM_CH].sent[0].edits if MARK in e] == []


def test_p2_the_plain_road_a_sessions_card_text_is_shown_while_the_room_answers_who_it_was_made_for(dc, tmp_path, monkeypatch):  # noqa: F811
    from test_discord import ROOM_CH
    d, client, _ = dc
    room, conf, held, made = _card_room(tmp_path, d, monkeypatch)
    made()
    _said_on_card(room, f"{MARK} the session's words")
    while held:
        asyncio.run(held.pop(0))
    assert [e for e in client.chans[ROOM_CH].sent[0].edits if MARK in e] != []


NS_TURN = __import__("types").SimpleNamespace(replayed=0, reached=0)
MARK = "kestrel-41"                                    # short: a card's line is cut to phone width


# C5e fix 2, P3: a turn that ends unanswered (Room._end) posts its owed card, which renders the card and the sessions' rows
# on it, only when the card's comparison holds, made on the loop inside the post's coroutine; a difference posts the
# harness's own line alone. The stand-in owner adds a person on the loop after the room's call and before the coroutine.
def _owed_room(dc, tmp_path, monkeypatch, change):  # noqa: F811
    from types import SimpleNamespace as NS
    from test_discord import ROOM_CH, on_a_loop
    from yerk_ai.room import Inbound
    d, client, _ = dc
    room, conf, _, made = _card_room(tmp_path, d, monkeypatch, hold=False)
    on_a_loop(d)()                                         # the adapter on a loop of its own, the turn's card up
    made()
    room.rp.close = lambda: None
    room.turn_key = "t9"
    room.card.feed({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "r1", "name": "Read",
                                                                  "input": {"file_path": f"{MARK}.md"}}]}})
    ch, real_call = client.chans[ROOM_CH], d._call
    card, before = ch.sent[-1], len(ch.sent)

    def call(coro, wait=True):                             # the person added on the loop, queued there before the coroutine
        if change:
            d.loop.call_soon_threadsafe(conf.__setitem__, "people", [21, 41])
        return real_call(coro, wait)
    d._call = call
    plain = words.why(None, "crashed")
    room._end([Inbound("5", "owner", "a made-up question")], plain, "crashed")
    d.loop.call_soon_threadsafe(d.loop.stop)
    return card, ch.sent[before:], plain, NS(conf=conf)


def test_p3_an_owed_card_holding_the_sessions_rows_is_not_posted_once_the_room_answers_others(dc, tmp_path, monkeypatch):  # noqa: F811
    card, posted, plain, _ = _owed_room(dc, tmp_path, monkeypatch, change=True)
    assert [e for e in card.edits if MARK in e] == [] and not any(MARK in (m.content or "") for m in posted)
    assert [m.content for m in posted] == [f"{words.NOT_DONE} {words.NOT_ANSWERED}\n{plain}"] and card.deleted


def test_p3_the_plain_road_an_owed_card_keeps_the_sessions_rows_while_the_room_answers_who_it_was_made_for(dc, tmp_path, monkeypatch):  # noqa: F811
    card, posted, plain, _ = _owed_room(dc, tmp_path, monkeypatch, change=False)
    assert posted == [] and not card.deleted
    assert card.edits[-1].split("\n")[:2] == [f"{words.NOT_DONE} {words.NOT_ANSWERED}", plain] and MARK in card.edits[-1]


# C5e fix 2, P4: a worker's card is compared on the loop with who the worker was started for (its worker.json's audience)
# against who its room answers now, right before its first post and each edit; a difference shows nothing more of it and
# closes the card POST_OTHERS. The stand-in owner adds a person at the adapter's own step before the post or the edit.
MARK2 = "plover-52"                                        # the worker's second row: a word no card may show after a change


def _worker_card_env(setup, dc, tmp_path):  # noqa: F811  (setup: the workers' stand-in manager)
    from types import SimpleNamespace as NS
    from yerk_ai.config import audience
    d, client, _ = dc
    room_ = NS(conf={"privacy": "family", "tools": ["Read"], "people": [21]})
    w = setup.make({"test-room": room_}, channel=d)
    staging = tmp_path / "w-p4"
    staging.mkdir()
    (staging / "worker.json").write_text(json.dumps({"audience": audience("test-room", room_.conf)}))
    (staging / "TASKS.md").write_text(f"- [x] {MARK} looked\n")
    row = {"id": "p4w1", "cap": 900.0, "started": __import__("time").time() - 60, "account": "one", "model": "m",
           "report": str(staging / "REPORT.md"), "tasks": str(staging / "TASKS.md"), "room": "test-room",
           "staging": str(staging), "card": None, "finished": __import__("time").time()}
    return d, client, room_, w, row, staging


def test_p4_a_workers_card_is_closed_not_edited_once_its_room_answers_others_than_it_was_started_for(workers_setup, dc, tmp_path, monkeypatch):  # noqa: F811
    from test_discord import ROOM_CH, card_hows
    d, client, room_, w, row, staging = _worker_card_env(workers_setup, dc, tmp_path)
    asyncio.run(w._show(row))                              # its card, made for who the room answers
    [card] = client.chans[ROOM_CH].sent
    (staging / "TASKS.md").write_text(f"- [x] {MARK} looked\n- [x] {MARK2} read\n")
    real, fired = d._wait, []

    def wait(key):                                         # the edit's own step: the owner adds a person there
        if not fired:
            fired.append(room_.conf.__setitem__("people", [21, 41]))
        return real(key)
    monkeypatch.setattr(d, "_wait", wait)
    asyncio.run(w._show(row))
    asyncio.run(w._show(row, {"exit": "done", "result": f"{MARK2} found", "finished": row["finished"]}))
    assert fired
    assert [e for e in card.edits if MARK2 in e] == [] and len(client.chans[ROOM_CH].sent) == 1
    assert card_hows(d)[str(card.id)] == words.POST_OTHERS


def test_p4_a_workers_first_card_is_not_posted_once_its_room_answers_others_than_it_was_started_for(workers_setup, dc, tmp_path, monkeypatch):  # noqa: F811
    from test_discord import ROOM_CH
    d, client, room_, w, row, _ = _worker_card_env(workers_setup, dc, tmp_path)
    real = d._channel

    async def channel(name):                               # the first post's own step: the owner adds a person there
        room_.conf["people"] = [21, 41]
        return await real(name)
    monkeypatch.setattr(d, "_channel", channel)
    asyncio.run(w._show(row))
    assert [m.content for m in client.chans[ROOM_CH].sent if MARK in m.content] == []


def test_p4_the_plain_road_a_workers_card_is_posted_edited_and_settled_while_its_room_answers_who_it_was_started_for(workers_setup, dc, tmp_path):  # noqa: F811
    from test_discord import ROOM_CH, card_hows
    d, client, room_, w, row, staging = _worker_card_env(workers_setup, dc, tmp_path)
    asyncio.run(w._show(row))
    [card] = client.chans[ROOM_CH].sent
    (staging / "TASKS.md").write_text(f"- [x] {MARK} looked\n- [x] {MARK2} read\n")
    asyncio.run(w._show(row))
    asyncio.run(w._show(row, {"exit": "done", "result": "found", "finished": row["finished"]}))
    assert MARK in card.content and any(MARK2 in e for e in card.edits) and len(client.chans[ROOM_CH].sent) == 1
    assert card_hows(d)[str(card.id)] == "settled: done"


# C5e fix 2, P5: systemd resolves a bind's source to a path and mounts that path later, so a people worker's unit that bound
# its room's browser folder (by its path, or by its hold's /proc path) mounted whatever was at that name at the mount. The
# stand-in systemd (browser_shown) resolves, then the room's shell renames the folder aside and puts a link to a folder of
# the owner's at its name, then it mounts: the unit hides the folder with a tmpfs of its own, no source, so nothing shows.
def test_p5_a_people_workers_browser_folder_swapped_between_systemds_resolve_and_its_mount_shows_nothing_of_the_owners(tmp_path, monkeypatch):
    from test_people_workers import go, people
    p = people(tmp_path, monkeypatch)
    outside, work = outside_of(tmp_path), p.state / "rooms" / "family-room" / "work"
    (outside / "notes.txt").write_text(CANARY + "\n")
    shown, real_start = [], p.units.start

    def start(unit, argv, env, cwd, out, err, cap, post):    # the stand-in unit's setup, the shell's swap inside it
        shown.append(browser_shown(p, cwd, env, between=lambda: swapped(work / "browser", outside)))
        return real_start(unit, argv, env, cwd, out, err, cap, post)
    monkeypatch.setattr(p.units, "start", start)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "A made-up brief."}))
    assert (work / "browser").is_symlink(), (out, shown)                 # the swap landed between the two
    assert [s for s in shown if any("notes.txt" in f for f in s)] == [], (out, shown)


def test_p5_the_plain_road_a_people_worker_starts_its_unit_binding_its_rooms_work_folder_and_the_room_keeps_its_browser(tmp_path, monkeypatch):
    from test_people_workers import go, people
    p = people(tmp_path, monkeypatch)
    work = p.state / "rooms" / "family-room" / "work"
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "A made-up brief."}))
    props = p.units.sandbox(Path(out["staging"]), p.units.calls[0]["env"])[1::2]
    assert out.get("ok") and f"BindPaths=-{work}" in props, (out, props)
    assert (work / "browser" / "KEEP").is_file() and (work / "browser" / "profile").is_dir() and not (work / "browser").is_symlink()


# C5e fix 2, a road beside P1: `unsend` with words edits a post of the room's own to read them, a session's words posted as
# surely as a send's; the edit carries the calling session's comparison, made on the loop right before the edit.
def test_unsend_an_edit_made_for_the_owner_is_not_made_once_the_room_answers_another(tmp_path, monkeypatch):
    from test_audience import joined
    from test_discord import ROOM_CH
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    ch, edited = client.chans[ROOM_CH], f"an edit: {CANARY}"
    try:
        said = asyncio.run(y.tool_send("her-room", "a made-up first line", "", "her-room", made=audience("her-room", y.room_confs["her-room"])))
        [m] = ch.sent
        ch.old[m.id] = m
        real = d._read

        async def read(*a, **k):                           # the edit's own step: the owner adds a person once it is read
            got = await real(*a, **k)
            joined(y, 41)
            return got
        monkeypatch.setattr(d, "_read", read)
        out = asyncio.run(y.tool_unsend("her-room", [str(m.id)], edited, made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    assert said["ok"] and [e for e in m.edits if CANARY in e] == [], (out, m.edits)
    assert out == {"ok": False, "error": words.POST_OTHERS}, out


def test_unsend_the_plain_road_an_edit_is_made_while_the_room_answers_who_its_session_was_made_for(tmp_path, monkeypatch):
    from test_discord import ROOM_CH
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    ch = client.chans[ROOM_CH]
    try:
        asyncio.run(y.tool_send("her-room", "a made-up first line", "", "her-room", made=audience("her-room", y.room_confs["her-room"])))
        [m] = ch.sent
        ch.old[m.id] = m
        out = asyncio.run(y.tool_unsend("her-room", [str(m.id)], f"an edit: {CANARY}", made=audience("her-room", y.room_confs["her-room"])))
    finally:
        room_.shutdown()
    assert out["ok"] and m.edits == [f"an edit: {CANARY}"], out


def test_w1_a_link_at_a_videos_transcript_name_in_its_profiles_folder_reads_nothing_of_the_owners_into_all_txt(tmp_path, monkeypatch):
    """The run reads each video's file of its held profile folder (whether it is done, then all.txt's parts) at its own name,
    never through a link there: a link the room's shell put at a video's transcript name, its target a file of the owner's,
    is read as no file of that video, so the video is heard and its file written over the link, and all.txt holds nothing
    of the owner's."""
    outside = outside_of(tmp_path)                         # a folder of the owner's user, outside the room
    (secret := outside / "notes.txt").write_text(f"{CANARY}: a made-up figure 4417\n")
    planted = []

    def plant(work):                                       # the room's shell, before the run reads its folder: a link at the
        folder = next((work / transcripts.FOLDER).iterdir())   # first video's transcript name, its target the owner's file
        (folder / "tiktok-1.txt").symlink_to(secret)
        planted.append(folder.name)
    work = profile_run(tmp_path, monkeypatch, plant)
    folder = work / transcripts.FOLDER / planted[0]
    got = (folder / "all.txt").read_text() if (folder / "all.txt").is_file() else ""
    assert planted and CANARY not in got, f"all.txt in the room's work folder holds the owner's line ({len(got)} chars)"


def test_w1b_a_link_at_the_name_of_a_video_that_gets_no_file_is_never_read_into_all_txt(tmp_path, monkeypatch):
    """The same link at a video the run writes no file of (no captions and no engine), so nothing is written over the link:
    all.txt reads that video's file at its own name too, never through the link, and holds nothing of the owner's."""
    outside = outside_of(tmp_path)
    (secret := outside / "notes.txt").write_text(f"{CANARY}: a made-up figure 4417\n")
    planted = []

    def plant(work):                                       # the room's shell, before the run: a link at the second video's
        folder = next((work / transcripts.FOLDER).iterdir())   # file name, a video that will get no file of its own
        (folder / "tiktok-2.txt").symlink_to(secret)
        planted.append(folder.name)
    work = profile_run(tmp_path, monkeypatch, plant, captioned=("1",))
    folder = work / transcripts.FOLDER / planted[0]
    got = (folder / "all.txt").read_text() if (folder / "all.txt").is_file() else ""
    assert planted and (folder / "tiktok-2.txt").is_symlink(), "the link was written over: this test did not reach its road"
    assert CANARY not in got, f"all.txt in the room's work folder holds the owner's line ({len(got)} chars)"


def test_w2_a_list_file_swapped_for_a_link_after_its_check_reads_no_link_of_the_owners_into_the_room(tmp_path, monkeypatch):
    """The transcripts tool's `path` is read through its folder held from the room's own (the daemon's held_file), O_NOFOLLOW
    at its name: the list swapped for a link to a file of the owner's between the daemon's checks and the read is read as
    none, so no link of the owner's is pulled and nothing of it lands in the room's profile folder."""
    from test_transcripts import VIDEO, fake_ytdlp
    bin_ = fake_ytdlp(tmp_path, monkeypatch, captioned=("1", "2"))
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: None)
    work = tmp_path / "rooms" / "example-room" / "work"
    work.mkdir(parents=True, exist_ok=True)
    (listed := work / "list.txt").write_text(VIDEO.format(n=1) + "\n")
    (theirs := outside_of(tmp_path) / "links.txt").write_text(VIDEO.format(n=2) + "\n")    # a link of the owner's own
    real, fired = transcripts.from_file, []

    def from_file(p, most=transcripts.MOST, *rest):      # the shell, after the daemon's checks, before the read
        if not fired:
            fired.append(1)
            listed.unlink()
            listed.symlink_to(theirs)
        return real(p, most, *rest)
    monkeypatch.setattr(transcripts, "from_file", from_file)

    async def go():
        started = await y.tool_transcripts("example-room", "", [], False, 0, str(listed))
        while y.later:
            await asyncio.gather(*list(y.later))
        return started
    started = asyncio.run(go())
    names = sorted(p.name for p in (work / transcripts.FOLDER).rglob("*.txt")) if (work / transcripts.FOLDER).is_dir() else []
    asked = (bin_ / "runs.jsonl").read_text() if (bin_ / "runs.jsonl").is_file() else ""
    theirs_id = watch.slug(VIDEO.format(n=2))
    assert fired and f"{theirs_id}.txt" not in names and "video/2" not in asked, f"started {started}; files {names}"
