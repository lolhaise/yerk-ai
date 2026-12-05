"""Checks the transcripts tool (transcripts.py): every video on a profile as text in one run from the profile's link, one file a
video and one file of them all. Offline, a fake yt-dlp put first on PATH answers by its argv: the listing prints a placeholder
profile, a video's -J its page, a caption run writes a WebVTT file, and `-o -` writes a real second of sound made by ffmpeg to
its standard output; a fake engine stands in for the paid pass (no key is read, nothing is sent, no money). A video with
captions is read free, two with none are glued into one chunk and heard once, each line goes back to its own video, nothing
but text is left in the room's folder and a second run pays nothing. An Instagram profile, which lists only to a signed-in
reader, and a link to one video are said in words with the way; a run past US$1 waits for the owner's yes; a started run
answers at once and asks the room one turn at its end."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from yerk_ai import transcripts, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel

FFMPEG = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
PROFILE = "https://www.tiktok.com/@placeholder.maker"
VIDEO = "https://www.tiktok.com/@placeholder.maker/video/{n}"
FAKE = '''
import json, subprocess, sys
from pathlib import Path

here = Path(__file__).parent
knobs = json.loads((here / "knobs.json").read_text())
args = sys.argv[1:]
with (here / "runs.jsonl").open("a") as f:
    f.write(json.dumps(args) + "\\n")
if "--flat-playlist" in args:
    print(json.dumps(knobs["listing"]))
elif "-J" in args:
    vid = args[-1].rsplit("/", 1)[-1]
    print(json.dumps({"id": vid, "title": "clip " + vid, "duration": 1, **knobs.get("pages", {}).get(vid, {})}))
elif "--write-subs" in args:
    out = args[args.index("-o") + 1]
    lang, ext = args[args.index("--sub-langs") + 1], args[args.index("--sub-format") + 1]
    Path(f"{out}.{lang}.{ext}").write_text("WEBVTT\\n\\n00:00:00.500 --> 00:00:01.500\\na placeholder caption line\\n")
elif "-o" in args and args[args.index("-o") + 1] == "-":
    sys.stdout.buffer.write(subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=1", "-f", "wav", "pipe:1"],
                                           capture_output=True).stdout)
'''


def fake_ytdlp(tmp_path, monkeypatch, n=3, captioned=("1",)):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    exe = bin_ / "yt-dlp"
    exe.write_text(f"#!{sys.executable}\n{FAKE}")
    exe.chmod(0o755)
    entries = [{"_type": "url", "id": str(i), "url": VIDEO.format(n=i), "title": f"clip {i}", "duration": 1} for i in range(1, n + 1)]
    pages = {c: {"subtitles": {"eng-US": [{"ext": "vtt", "url": "https://captions.example.com/x.vtt"}]}} for c in captioned}
    (bin_ / "knobs.json").write_text(json.dumps({"listing": {"_type": "playlist", "id": "placeholder.maker", "title": "placeholder.maker",
                                                             "uploader_id": "placeholder.maker", "entries": entries}, "pages": pages}))
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    return bin_


def test_a_profile_lists_its_videos_and_a_reel_profile_or_one_video_is_said_with_the_way(tmp_path, monkeypatch):
    bin_ = fake_ytdlp(tmp_path, monkeypatch)
    got = transcripts.listing(PROFILE)
    assert got["ok"] and got["name"] == "tiktok-placeholdermaker" and [v["id"] for v in got["videos"]] == ["1", "2", "3"]
    assert transcripts.listing(PROFILE, most=2)["videos"][-1]["id"] == "2"
    runs = (bin_ / "runs.jsonl").read_text().count("\n")
    shut = transcripts.listing("https://www.instagram.com/placeholder.maker/")
    assert shut == {"ok": False, "error": words.TRANSCRIPTS_INSTAGRAM} and (bin_ / "runs.jsonl").read_text().count("\n") == runs
    knobs = json.loads((bin_ / "knobs.json").read_text())
    (bin_ / "knobs.json").write_text(json.dumps({**knobs, "listing": {"_type": "video", "id": "1"}}))
    assert transcripts.listing(VIDEO.format(n=1)) == {"ok": False, "error": words.TRANSCRIPTS_ONE_VIDEO}


def test_captions_and_cues_read_as_lines():
    vtt = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.500\n<c>hello</c> there\n\n00:01:00,000 --> 00:01:01,000\nagain\n"
    assert transcripts.cues(vtt) == [(1.0, 2.5, "hello there"), (60.0, 61.0, "again")]
    assert transcripts.track({"subtitles": {"eng-US": [{"ext": "vtt"}], "live_chat": [{"ext": "json"}]}}) == ("eng-US", "vtt")
    assert transcripts.track({"automatic_captions": {"en": [{"ext": "json3"}]}}) == ("en", "json3")
    assert transcripts.track({}) == ("", "")


def test_each_line_goes_back_to_its_own_video_by_its_middle():
    pieces = [("a", 0.0, 10.0), ("b", 12.0, 20.0)]
    segs = [{"start": 1, "end": 3, "text": "one"}, {"start": 5.5, "end": 6.5, "text": "two"}, {"start": 10.2, "end": 11.5, "text": "gap"}]
    assert transcripts.place(segs, pieces, 2.0) == {"a": [(2.0, 6.0, "one")], "b": [(0.0, 1.0, "two")]}


@FFMPEG
def test_a_profile_run_reads_captions_free_glues_the_rest_into_one_heard_chunk_and_keeps_only_text(tmp_path, monkeypatch):
    fake_ytdlp(tmp_path, monkeypatch)
    sent, rows = [], []

    def hear(name, secret, mp3, n):                 # the paid pass: a line in the middle of each glued second of sound
        sent.append(len(mp3))
        return [{"start": 0.2, "end": 0.8, "text": "first said"}, {"start": 3.2, "end": 3.8, "text": "second said"}]
    monkeypatch.setattr(transcripts, "hear", hear)
    key = tmp_path / "groq.key"
    key.write_text("placeholder-key\n")
    folder = transcripts.folder_for(tmp_path / "work" / transcripts.FOLDER, "tiktok-placeholdermaker")
    videos = transcripts.listing(PROFILE)["videos"]
    r = transcripts.run(PROFILE, videos, folder, key, tmp_path / "none.key", lambda e, usd, note: rows.append((e, usd, note)))
    assert r["ok"] and (r["captions"], r["heard"], r["failed"], r["speed"]) == (1, 2, [], 1.0) and len(sent) == 1
    assert "a placeholder caption line" in (folder / "1.txt").read_text() and words.TRANSCRIPTS_CAPTIONS in (folder / "1.txt").read_text()
    assert "first said" in (folder / "2.txt").read_text() and "second said" in (folder / "3.txt").read_text()
    assert "second said" not in (folder / "2.txt").read_text()
    every = (folder / transcripts.ALL).read_text()
    assert every.index("clip 1") < every.index("clip 2") < every.index("clip 3") and "3 of 3" in every
    assert sorted(p.name for p in folder.iterdir()) == ["1.txt", "2.txt", "3.txt", transcripts.ALL]     # no video, no sound
    assert [e for e, _, _ in rows] == ["groq/whisper-large-v3-turbo"] and rows[0][1] > 0
    again = transcripts.run(PROFILE, videos, folder, key, tmp_path / "none.key", lambda *a: rows.append(a))
    assert (again["before"], again["heard"], len(sent), len(rows)) == (3, 0, 1, 1)


def test_the_tool_holds_a_costly_run_for_the_owner_and_a_started_one_asks_the_room_a_turn_at_its_end(tmp_path, monkeypatch):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    many = [{"id": str(i), "url": VIDEO.format(n=i), "title": "", "seconds": 600.0} for i in range(400)]
    monkeypatch.setattr(transcripts, "listing", lambda url, most: {"ok": True, "name": "tiktok-placeholder", "videos": many[:most]})
    monkeypatch.setattr(transcripts, "engine", lambda g, o: ("groq", "placeholder"))
    asked = []
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: asked.append((room, msg.text)))

    async def go():
        held = await y.tool_transcripts("example-room", PROFILE, [], False, 0)
        assert not held["ok"] and "past the US$1" in held["error"] and not asked
        monkeypatch.setattr(transcripts, "run", lambda *a: {"ok": True, "folder": "f", "all": "a", "videos": 3, "before": 0, "captions": 1,
                                                            "heard": 2, "failed": [], "speed": 2.0, "check": "c", "usd": 0.01, "engine": "groq"})
        started = await y.tool_transcripts("example-room", PROFILE, [], False, 3)
        assert started["ok"] and started["videos"] == 3 and "background" in started["line"]
        while y.later:
            await asyncio.gather(*list(y.later))
        assert asked and asked[0][0] == "example-room" and asked[0][1].startswith("[transcripts of tiktok-placeholder finished] 3 of 3")
        assert "example-room" not in y.transcribing
        both = await y.tool_transcripts("example-room", PROFILE, [VIDEO.format(n=1)], False, 0)
        assert both == {"ok": False, "error": words.TRANSCRIPTS_BOTH}
    asyncio.run(go())
