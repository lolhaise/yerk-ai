"""Checks the watch tool's read of what moves in a video (motion.py). Offline: test_watch_video's fake yt-dlp and fake
transcribe.run give a four-second video and its transcript, and Gemini is a fake of motion.gemini that keeps what it was
sent and answers in the live shape, so no key, no network and no money. With the switch off, as an install starts, a watch
result is what it was and nothing is sent; with `[video] motion = true` in yerkd.toml and a Gemini key, an owner's room
gets `motion` and `motion_file`: the small copy and the transcript sent once, the read saved beside the video under its
head line, a moment past the video's end left out and counted, one spend row for the tokens used, and a second call
reading the file with nothing sent or paid. A video file sent to the room is read the same way, beside the file. A read
made while the video's transcript was missing is made once more when the transcript is there, and never again. A read
that fails, a missing key, a video too long and an answer that does not read each leave the frames and the transcript
and say why in the note. A room with people never gets a read. `yerk setup on motion` writes the switch between its
markers and `off motion` takes it out."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import urllib.error
from pathlib import Path
from typing import Any

import pytest

import test_watch_video
from yerk_ai import motion, nolink, setup, transcribe, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel
from test_setup import END, MARK, layer, lines  # noqa: F401  (layer: a fixture)
from test_watch_video import FFMPEG, INBOX, REEL, SAID, ask, clips, hearing, look, page, room, sent  # noqa: F401  (clips: a fixture)

KEY = "gemini-test-key-123456"
ON = "[video]\nmotion = true\n"
USED = {"promptTokenCount": 1000, "candidatesTokenCount": 150, "thoughtsTokenCount": 50}
WHOLE = "A placeholder card counts up over a test tone, and the count is the whole of it."
MOMENTS = ({"at": "00:03", "what": "The count  reaches\nits last number."}, {"at": "00:00", "what": "A test card with a count on it."},
           {"at": "00:59", "what": "A wave the video never shows."}, {"at": "soon", "what": "A time that is none."},
           {"at": "00:02", "what": ""}, "a line that is no moment")


def answer(*moments: object, whole: str = WHOLE, used: dict[str, int] | None = None) -> dict[str, Any]:
    """A Gemini answer in its live shape: the read as JSON text in the first candidate's parts, a thought part before it."""
    return {"candidates": [{"content": {"parts": [{"text": "weighing the cut", "thought": True},
                                                  {"text": json.dumps({"whole": whole, "moments": list(moments)})}]},
                            "finishReason": "STOP"}]} | ({"usageMetadata": used} if used else {})


def moving(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clips: dict[str, str], got: object = None, conf: str = ON,  # noqa: F811
           key: bool = True, **knobs: object) -> tuple[Yerkd, Path, list[dict[str, Any]], list[dict[str, Any]]]:
    """test_watch_video's room on a copy of the example layer whose yerkd.toml is `conf` and whose secrets hold a Gemini
    key (unless `key` is false), at this year's prices; Gemini a fake that keeps each ask and answers `got` (raised when it
    is an exception). Returns the daemon, the room's work folder, the asks and the spend rows."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    (priv / "yerkd.toml").write_text(conf)
    (priv / "secrets").mkdir(exist_ok=True)
    if key:
        (priv / transcribe.GEMINI_KEY).write_text(KEY + "\n")
    monkeypatch.setattr(test_watch_video, "EXAMPLE_PRIVATE", priv)
    monkeypatch.setattr(transcribe, "TONE_CHANGE", "9999-12-31")
    y, work, _ = room(tmp_path, monkeypatch, clips, **knobs)
    asks: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []

    def gemini(secret: str, copy: bytes, said: str, timeout: float = 300) -> dict[str, Any]:
        asks.append({"key": secret, "copy": copy, "lines": said})
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, dict) else answer(*MOMENTS, used=USED)
    monkeypatch.setattr(motion, "gemini", gemini)
    monkeypatch.setattr(y.ledger, "spend", lambda **row: rows.append(row) or 1)
    return y, work, asks, rows


def head(name: str, with_lines: bool = True, left: int = 0) -> str:
    return words.MOTION_HEAD.format(name=name, model="gemini-3.8-flash", fps=2, lines=words.MOTION_WITH if with_lines else
                                    words.MOTION_WITHOUT) + (words.MOTION_LEFT.format(n=left, s="s" * (left != 1)) if left else "")


@FFMPEG
def test_with_the_switch_off_a_watch_result_is_what_it_was_and_nothing_is_sent(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, asks, rows = moving(tmp_path, monkeypatch, clips, conf="", info=page())
    hearing(monkeypatch)
    r = ask(y, REEL)
    assert r["ok"] and "motion" not in r and "motion_file" not in r and r["note"] == words.WATCH_NO_CAPTIONS
    assert asks == [] and [row["engine"] for row in rows] == ["openai/whisper-1"]
    assert not (work / "videos" / r["slug"] / "video.motion.txt").exists()
    assert not y.moves("example-room")


@FFMPEG
def test_with_the_switch_on_the_video_goes_to_gemini_with_its_transcript_and_the_read_is_saved_beside_it(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, asks, rows = moving(tmp_path, monkeypatch, clips, info=page())
    hearing(monkeypatch)
    r = ask(y, REEL)
    folder = work / "videos" / "instagram-Ab1_cD-2eF"
    assert r["ok"] and len(r["frames"]) == 6 and SAID in r["transcript"] and r["note"] == words.WATCH_NO_CAPTIONS
    [sent_] = asks                                                        # one request: the copy and the transcript, on the key
    assert sent_["key"] == KEY and sent_["lines"] == r["transcript"]
    assert sent_["copy"][4:8] == b"ftyp" and 0 < len(sent_["copy"]) < motion.BYTES     # an mp4 of the call's own, under the cap
    assert r["motion_file"] == str(folder / "video.motion.txt") and r["motion"] == (folder / "video.motion.txt").read_text().strip()
    assert r["motion"].splitlines() == [                                  # in time order; four left out: past the end, no time, no words, no moment
        head("video.mp4", left=4), f"in short: {WHOLE}", "[00:00] A test card with a count on it.", "[00:03] The count reaches its last number."]
    assert "a read, never a record" in r["motion"] and "check a detail against the frames" in r["motion"]
    assert rows[-1] == {"room": "example-room", "tool": "watch", "engine": "google/gemini-3.8-flash",
                        "usd": round(1000 * 0.75e-6 + 200 * 3.75e-6, 6), "note": f"motion, {r['seconds']:.0f} s"}
    assert [row["engine"] for row in rows] == ["openai/whisper-1", "google/gemini-3.8-flash"]
    assert KEY not in json.dumps(r) and "gemini-test" not in (folder / "video.motion.txt").read_text()
    assert [p.name for p in (tmp_path / "rooms" / "example-room").iterdir() if p.name.startswith(".watch-")] == []   # the copy is gone
    again = ask(y, REEL, frames=1)                                        # read before: its file, nothing sent, nothing paid
    assert again["reused"] and again["motion"] == r["motion"] and again["motion_file"] == r["motion_file"]
    assert len(asks) == 1 and len(rows) == 2
    assert [f["at"] for f in again["frames"]] == ["0m02s"] and "[00:03] " in again["motion"]    # what comes after the last still is in the read


@FFMPEG
def test_a_video_file_sent_to_the_room_is_read_the_same_way_and_its_read_is_beside_the_file(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, asks, rows = moving(tmp_path, monkeypatch, clips, got=answer({"at": "0:01", "what": "The card holds still."}, whole=""))
    hearing(monkeypatch)
    video = sent(work, clips)
    r = look(y, video)
    beside = video.with_name("clip.motion.txt")
    assert r["ok"] and r["motion_file"] == str(beside) and r["motion"] == beside.read_text().strip()
    assert r["motion"].splitlines() == [head("clip.mov"), "[00:01] The card holds still."]          # no whole said: no line for it
    assert [a["lines"] for a in asks] == [r["transcript"]] and asks[0]["copy"][4:8] == b"ftyp"
    assert rows[-1]["note"] == "motion, 4 s" and rows[-1]["usd"] == round(4 * (2 * 70 + 32) * 0.75e-6 + 8192 * 3.75e-6, 6)   # no count: its estimate
    assert look(y, video)["motion"] == r["motion"] and len(asks) == 1


@FFMPEG
def test_a_video_with_no_sound_is_read_with_no_transcript_and_its_head_line_says_so(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, asks, _ = moving(tmp_path, monkeypatch, clips, video="silent")
    hearing(monkeypatch)
    r = ask(y, REEL)
    assert r["ok"] and r["transcript"] == "" and [a["lines"] for a in asks] == [""]
    assert r["motion"].splitlines()[0] == head("video.mp4", with_lines=False, left=4)
    assert r["note"] == words.WATCH_NO_SOUND


@FFMPEG
def test_a_read_made_while_the_transcript_was_missing_is_made_once_more_when_it_is_there(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, asks, rows = moving(tmp_path, monkeypatch, clips, info=page())
    hearing(monkeypatch, error="whisper-1 did not answer: HTTP 503 after 1 s")
    first = ask(y, REEL)                                                  # its sound was not transcribed: read with no lines, and said so
    assert first["ok"] and first["transcript"] == "" and first["motion"].splitlines()[0] == head("video.mp4", with_lines=False, left=4)
    hearing(monkeypatch)
    second = ask(y, REEL)                                                 # the transcript came: the read is made again with it, once
    assert SAID in second["transcript"] and second["motion"].splitlines()[0] == head("video.mp4", left=4)
    assert [a["lines"] for a in asks] == ["", second["transcript"]]
    third = ask(y, REEL)
    assert third["motion"] == second["motion"] and len(asks) == 2
    assert [row["engine"] for row in rows].count("google/gemini-3.8-flash") == 2


@FFMPEG
@pytest.mark.parametrize("how", ["failed", "blocked", "empty", "no key", "long", "no copy"])
def test_a_read_that_cannot_be_made_leaves_the_frames_and_the_transcript_and_the_note_says_why(tmp_path, monkeypatch, clips, how):  # noqa: F811
    refused = transcribe.Failed("gemini-3.8-flash did not answer: HTTP 503 after 1 s")
    got = {"failed": refused, "blocked": {"promptFeedback": {"blockReason": "SAFETY"}}, "empty": answer(whole="")}.get(how)
    y, work, asks, rows = moving(tmp_path, monkeypatch, clips, got=got, key=how != "no key", info=page())
    hearing(monkeypatch)
    if how == "long":
        monkeypatch.setattr(motion, "MOST", 2)
    if how == "no copy":                                                  # ffmpeg's copy alone fails: the probe and the frames run as they do
        real = subprocess.run
        monkeypatch.setattr(motion.subprocess, "run", lambda argv, **given: subprocess.CompletedProcess(
            argv, 1, "", "/tmp/x/in.mp4: no such encoder\n") if "-movflags" in argv else real(argv, **given))
    r = ask(y, REEL)
    why = {"failed": str(refused), "blocked": words.MOTION_UNREAD.format(why="SAFETY", keys="promptFeedback"), "empty": words.MOTION_EMPTY,
           "no key": words.NO_GEMINI_KEY, "long": words.MOTION_LONG.format(minutes=0),
           "no copy": words.MOTION_NO_COPY.format(why="in.mp4: no such encoder")}[how]
    assert r["ok"] and (r["motion"], r["motion_file"]) == ("", "") and SAID in r["transcript"]
    assert r["note"].endswith(words.MOTION_NONE.format(why=why)), r["note"]
    assert len(asks) == (how in ("failed", "blocked", "empty")) and not list(work.rglob("*.motion.txt"))
    assert [row["engine"] for row in rows].count("google/gemini-3.8-flash") == (how in ("blocked", "empty"))   # an answer is paid for


def test_the_switch_is_yerkd_tomls_and_an_owner_rooms_alone(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    assert not y.moves("example-room")                                    # unset: off
    for value, on in ((True, True), ("true", True), (False, False), ("yes", False), (1, False)):
        y.conf["video"] = {"motion": value}
        assert y.moves("example-room") is on, value
    y.conf["video"] = "motion"                                            # no table: off, never an error
    assert not y.moves("example-room")
    y.conf["video"] = {"motion": True}
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    assert not y.moves("example-room") and not y.moves("no-such-room")    # a room with people: never


def test_a_moment_with_no_time_or_past_the_end_is_left_out_and_an_answer_of_another_shape_fails_with_why():
    whole, moments, left = motion.told(answer(*MOMENTS, {"at": "1:02:03", "what": "x" * 900}), 3723.0)
    assert whole == WHOLE and left == 3 and moments[:3] == [
        "[00:00] A test card with a count on it.", "[00:03] The count reaches its last number.", "[00:59] A wave the video never shows."]
    assert moments[3] == "[62:03] " + "x" * motion.CHARS                  # an hour form reads; a moment is cut to fit
    assert motion.told(answer({"at": "00:05", "what": "the last second"}), 4.0)[1:] == (["[00:05] the last second"], 0)   # a second's grace
    assert motion.told(answer({"at": "00:06", "what": "past it"}), 4.0)[1:] == ([], 1)
    for bad, why in (({}, "KeyError"), ({"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]}, "MAX_TOKENS"),
                     ({"candidates": [{"content": {"parts": [{"text": json.dumps({"whole": "x"})}]}}]}, "KeyError")):
        with pytest.raises(transcribe.Failed) as e:
            motion.told(bad, 4.0)
        assert str(e.value) == words.MOTION_UNREAD.format(why=why, keys=", ".join(sorted(bad))), bad


def test_the_request_is_the_video_at_two_frames_a_second_with_its_transcript_and_the_key_is_never_in_the_url_or_an_error(monkeypatch):
    seen: list[dict[str, Any]] = []

    def refuse(req, timeout):
        seen.append(body := json.loads(req.data))
        assert req.full_url == transcribe.TONE[0] and "key=" not in req.full_url and req.get_header("X-goog-api-key") == "AIza-test-123456"
        assert body["generationConfig"] == {"responseMimeType": "application/json", "responseSchema": motion.SCHEMA,
                                            "maxOutputTokens": 8192, "thinkingConfig": {"thinkingLevel": "low"}}
        raise urllib.error.HTTPError(req.full_url, 400, "no", {}, io.BytesIO(b'{"error": "API key not valid: AIza-test-123456"}'))
    monkeypatch.setattr(transcribe.urllib.request, "urlopen", refuse)
    for lines_, text in ((SAID, motion.ASK + motion.LINES + SAID), ("", motion.ASK + motion.NO_LINES)):
        with pytest.raises(transcribe.Failed) as e:
            motion.gemini("AIza-test-123456", b"a video", lines_)
        assert "HTTP 400" in str(e.value) and "<key>" in str(e.value) and "AIza-test" not in str(e.value)
        assert seen[-1]["contents"][0]["parts"] == [
            {"inlineData": {"mimeType": "video/mp4", "data": "YSB2aWRlbw=="}, "videoMetadata": {"fps": 2}}, {"text": text}]
    assert "MM:SS" in motion.ASK and "the last seconds" in motion.ASK and "who says which line" in motion.LINES


def test_the_copys_bit_rate_falls_with_the_videos_length_so_ten_minutes_stay_under_one_request(tmp_path, monkeypatch):
    (video := tmp_path / "video.mp4").write_bytes(b"not read: ffmpeg is a stand-in here")
    ran: list[list[str]] = []

    def ffmpeg(argv, **given):
        ran.append(argv)
        assert given["timeout"] == motion.COPY_WAIT and given["pass_fds"] == nolink.fds(argv[argv.index("-i") + 1])   # its open file
        Path(argv[-1]).write_bytes(b"\0" * (len(ran) * 8))
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(motion.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(motion.subprocess, "run", ffmpeg)
    with nolink.scratch(tmp_path, ".watch-") as t:
        assert motion.small(video, 60.0, t) == b"\0" * 8 and motion.small(video, 600.0, t) == b"\0" * 16
        short, long_ = ran
        assert short[:4] == ["/usr/bin/ffmpeg", "-y", "-v", "error"] and short[-1] == str(t.real / "motion.mp4")
        assert short[short.index("-vf") + 1] == "fps=4,scale='min(480,iw)':-2" and short[short.index("-ac") + 1] == "1"
        assert (short[short.index("-b:v") + 1], long_[long_.index("-b:v") + 1]) == ("400000", "112160")
        assert (600 * (112160 + 64000)) / 8 < motion.BYTES and motion.BYTES * 4 / 3 < 20 << 20       # as base64, under 20 MB
        monkeypatch.setattr(motion, "BYTES", 4)                             # a copy still past the cap is never sent
        with pytest.raises(transcribe.Failed) as e:
            motion.small(video, 60.0, t)
        assert str(e.value) == words.MOTION_NO_COPY.format(why=words.MOTION_BIG.format(mb=0, most=0))
    monkeypatch.setattr(motion.shutil, "which", lambda name: None)
    with nolink.scratch(tmp_path, ".watch-") as t, pytest.raises(transcribe.Failed) as e:
        motion.small(video, 60.0, t)
    assert str(e.value) == words.WATCH_NO_FFMPEG


def test_setup_on_motion_writes_the_switch_between_its_markers_and_off_takes_it_out(layer, capsys):  # noqa: F811
    priv, state = layer
    y = priv / "yerkd.toml"
    assert setup.state("motion", setup.menu()["motion"], priv, state).kind == "off"
    assert setup.switch("motion", True, priv, state, restart=False) == 0
    out = lines(capsys)
    assert out[:2] == [f"{words.DONE} wrote [video] in yerkd.toml", f"{words.DONE} motion is on"]
    assert y.read_text() == "\n" + MARK.format(name="motion") + ON + END.format(name="motion")
    assert setup.state("motion", setup.menu()["motion"], priv, state).kind == "on"
    assert setup.switch("motion", False, priv, state, restart=False) == 0
    assert lines(capsys)[:2] == [f"{words.DONE} took [video] out of yerkd.toml", f"{words.DONE} motion is off"]
    assert not y.exists() and setup.state("motion", setup.menu()["motion"], priv, state).kind == "off"
