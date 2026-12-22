"""What moves in a video, as part of the watch tool: its stills show a moment each, so a look, a gesture or an ending that
falls between two of them is never seen, and a room answers off the wrong half of a joke. With the owner's switch on
(yerkd.toml's [video] motion, which `yerk setup on motion` writes; the daemon gives it to an owner's room alone) and a
Gemini key (transcribe.GEMINI_KEY), the video itself goes to Gemini, picture and sound in one request, sampled at FPS
frames a second, with its saved transcript attached, since a read without the lines swaps who is speaking. What goes is
a small copy ffmpeg makes in the call's own folder (small): one container and one size whatever was pulled, under the
request's cap, at most MOST seconds long. Its answer is JSON in SCHEMA's shape, the whole in a sentence or two and the
moments in order with their times; a moment whose time does not read or lies past the video's end is left out, counted
(told). The read is saved beside the video as NAME.motion.txt under a head line that says it is a read to check against
the frames, so a video read before is never sent or paid again (one read while it had no transcript is made once more
when it has one). One spend row a read, the tokens its answer says it
used at transcribe's prices for the model, else its estimate. A step that fails never stops the watch call: the frames
and the transcript come as before, and the result's note says why there is no read.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from . import nolink, transcribe, words

FPS = 2                      # frames a second Gemini samples (1 unless asked): a look held under a second is still seen
MOST = 600                   # seconds: a longer video is not read, its frames and its transcript stand
BYTES = 14 << 20             # the most the copy weighs: base64 makes it a third more, under the 20 MB one request may be
WIDE, RATE, SOUND = 480, 400_000, 64_000    # the copy: pixels wide at most, bits a second of picture at most, of mono sound
SHOWN = 2 * FPS              # the copy's own frames a second: twice what is sampled, so each sample has a frame near it
FRAME, HEARD = 70, 32        # tokens Gemini counts for a frame and for a second of sound (its media resolution and video
                             # pages, read 2026-12-21): the estimate's, when an answer names no count
OUT, WAIT, COPY_WAIT = 8192, 300, 300       # tokens out at most; seconds the read waits, and ffmpeg's copy
CHARS = 400                  # the most of one moment, or of the whole, kept
ASK = ("Watch this video with its sound. Say what happens in it as `moments`, in order, 40 at most: each with `at`, its time as MM:SS "
       "from the start, and `what`, one or two plain sentences on what is seen then: who does what, a gesture, a look, a "
       "pause, a cut, words on the screen, and the line said over it. Cover the whole video, the last seconds too, since "
       "the ending is often the point. In `whole`, say in one or two sentences what the video is and where its joke or its "
       "point lies, as the picture and the sound carry it together. Describe what is there and never guess a name.\n\n")
LINES = ("Its transcript, as a speech-to-text engine wrote it, each line with its start and end: take who says which line "
         "from it, never from the picture alone.\n\n")
NO_LINES = "It has no transcript: say who speaks a line only where the picture shows it."
SCHEMA = {"type": "OBJECT", "required": ["whole", "moments"], "properties": {"whole": {"type": "STRING"}, "moments": {
    "type": "ARRAY", "items": {"type": "OBJECT", "required": ["at", "what"],
                               "properties": {"at": {"type": "STRING"}, "what": {"type": "STRING"}}}}}}
AT = re.compile(r"(?:(\d+):)?(\d+):(\d\d)")
See = Callable[[Path, float, str, nolink.Folder, nolink.Folder], tuple[dict[str, str], str]]   # read, as the daemon binds it


def small(video: Path, seconds: float, tmp: nolink.Folder) -> bytes:
    """The video as the copy Gemini is sent: an mp4 at most WIDE wide at SHOWN frames a second with mono sound, its picture
    at RATE bits a second or the fewer that keep `seconds` of it under BYTES, cut by ffmpeg into the run's own folder `tmp`
    from the video's open file, never its name. Failed, in words, when ffmpeg is missing, fails or runs long, and when the
    copy is still over BYTES."""
    if not (exe := shutil.which("ffmpeg")):
        raise transcribe.Failed(words.WATCH_NO_FFMPEG)
    rate, out = int(min(RATE, BYTES * 8 * 0.9 / max(seconds, 1) - SOUND)), tmp.real / "motion.mp4"
    try:
        with nolink.reading(video) as src:
            p = subprocess.run([exe, "-y", "-v", "error", "-i", str(src), "-vf", f"fps={SHOWN},scale='min({WIDE},iw)':-2",
                                "-b:v", str(rate), "-maxrate", str(rate), "-bufsize", str(2 * rate), "-ac", "1", "-b:a", str(SOUND),
                                "-movflags", "+faststart", str(out)], capture_output=True, text=True, timeout=COPY_WAIT,
                               pass_fds=nolink.fds(src))
        said = words.no_paths(next((x.strip() for x in reversed(p.stderr.splitlines()) if x.strip()), ""))[:160]
    except subprocess.TimeoutExpired:
        raise transcribe.Failed(words.MOTION_NO_COPY.format(why=words.WATCH_SLOW.format(seconds=COPY_WAIT))) from None
    if p.returncode or not tmp.is_file(out.name):
        raise transcribe.Failed(words.MOTION_NO_COPY.format(why=said or words.WATCH_NO_WHY))
    with tmp.open(out.name) as f:
        data = f.read()
    if len(data) > BYTES:
        raise transcribe.Failed(words.MOTION_NO_COPY.format(why=words.MOTION_BIG.format(mb=len(data) >> 20, most=BYTES >> 20)))
    return data


def gemini(secret: str, copy: bytes, lines: str, timeout: float = WAIT) -> dict[str, Any]:
    """The copy and the transcript to Gemini in one request, the video sampled at FPS frames a second, its answer JSON in
    SCHEMA's shape at low thinking; the key in its own header, never in the URL (transcribe.send, on its tries)."""
    said = ASK + (LINES + lines if lines else NO_LINES)
    body = json.dumps({"contents": [{"role": "user", "parts": [
        {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(copy).decode()}, "videoMetadata": {"fps": FPS}},
        {"text": said}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": OUT,
                             "thinkingConfig": {"thinkingLevel": "low"}}}).encode()
    return transcribe.send(transcribe.TONE[0], transcribe.TONE[1], secret, "", body, timeout,
                           {"x-goog-api-key": secret, "User-Agent": "yerk-ai", "Content-Type": "application/json"})


def spent(data: dict[str, Any], seconds: float) -> float:
    """What one read cost at the model's list price today (transcribe.rates): the tokens its answer says it used, thinking
    as output, else the estimate, `seconds` of FPS frames and sound in and OUT out."""
    use, (cin, cout) = data.get("usageMetadata") or {}, transcribe.rates()
    if not use.get("promptTokenCount"):
        return seconds * (FPS * FRAME + HEARD) * cin + OUT * cout
    return use["promptTokenCount"] * cin + ((use.get("candidatesTokenCount") or 0) + (use.get("thoughtsTokenCount") or 0)) * cout


def told(data: dict[str, Any], seconds: float) -> tuple[str, list[str], int]:
    """A Gemini answer as the whole, the moments as `[MM:SS] what` lines in time order, and how many were left out: one
    that says nothing, or whose time does not read as MM:SS or lies more than a second past the video's end, since a time
    the video does not have is a moment it does not have. An answer that does not read as SCHEMA's JSON fails, naming why
    (a block, a finish reason or the shape it has), never read as a video in which nothing happens."""
    try:
        got = json.loads("".join(str(x.get("text") or "") for x in data["candidates"][0]["content"]["parts"] if not x.get("thought")))
        whole, moments = " ".join(str(got.get("whole") or "").split())[:CHARS], list(got["moments"])
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
        first = (data.get("candidates") or [{}])[0] if isinstance(data.get("candidates"), list) else {}
        why = (data.get("promptFeedback") or {}).get("blockReason") or (first.get("finishReason") if isinstance(first, dict) else "")
        raise transcribe.Failed(words.MOTION_UNREAD.format(why=why or type(e).__name__, keys=", ".join(sorted(map(str, data))))) from None
    kept: list[tuple[int, str]] = []
    for x in moments:
        m = AT.fullmatch(str(x.get("at") or "").strip()) if isinstance(x, dict) else None
        what = " ".join(str(x.get("what") or "").split())[:CHARS] if isinstance(x, dict) else ""
        t = int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]) if m else -1
        if what and 0 <= t <= seconds + 1:
            kept.append((t, what))
    return whole, [f"[{t // 60:02d}:{t % 60:02d}] {what}" for t, what in sorted(kept, key=lambda k: k[0])], len(moments) - len(kept)


def read(video: Path, seconds: float, lines: str, at: nolink.Folder, tmp: nolink.Folder, *, key: Path,
         book: transcribe.Book) -> tuple[dict[str, str], str]:
    """The watch call's read of what moves in `video`, `seconds` long, with its transcript `lines` ("" for none), blocking
    (the call is off the loop): the result's two keys, `motion` (the read under its head line, at most
    transcribe.RESULT_CHARS, cut at a line) and `motion_file`, and the note when there is no read. The file beside the video
    in its held folder `at` is read when it is there, O_NOFOLLOW through the folder's fd, so nothing is sent or paid twice,
    but a read made with no transcript once `lines` has one, since without them it guesses who speaks: that one is made
    again, once; else the copy (small, in `tmp`) goes to Gemini on the key at `key`, its first line read here and never logged or
    returned, one spend row through `book`, and the read is written new in `at`. A video past MOST seconds, no key, a copy
    that cannot be made and an answer that fails or does not read each leave no file and say why."""
    name, none = f"{video.stem}.motion.txt", {"motion": "", "motion_file": ""}
    try:
        if not at.is_file(name) or (lines and words.MOTION_WITHOUT in at.read(name).partition("\n")[0]):   # or read with no lines
            if seconds > MOST:
                return none, words.MOTION_NONE.format(why=words.MOTION_LONG.format(minutes=MOST // 60))
            if not (secret := transcribe.key(key)):
                return none, words.MOTION_NONE.format(why=words.NO_GEMINI_KEY)
            data = gemini(secret, small(video, seconds, tmp), lines)
            book(f"google/{transcribe.TONE[1]}", spent(data, seconds), f"motion, {seconds:.0f} s")
            whole, moments, left = told(data, seconds)
            if not (whole or moments):
                return none, words.MOTION_NONE.format(why=words.MOTION_EMPTY)
            head = words.MOTION_HEAD.format(name=video.name, model=transcribe.TONE[1], fps=FPS, lines=words.MOTION_WITH if lines else
                                            words.MOTION_WITHOUT) + (words.MOTION_LEFT.format(n=left, s="s" * (left != 1)) if left else "")
            at.write(name, "\n".join([head, *([words.MOTION_WHOLE.format(whole=whole)] if whole else []), *moments]) + "\n")
        text = at.read(name).strip()
    except (transcribe.Failed, OSError, subprocess.SubprocessError) as e:      # a link at its name (Linked) is one: never read through
        why = str(e) if isinstance(e, transcribe.Failed) else nolink.UNREAD if isinstance(e, nolink.Linked) else words.WATCH_NO_WHY
        return none, words.MOTION_NONE.format(why=why)
    if len(text) > transcribe.RESULT_CHARS:
        cut = text.rfind("\n", 0, transcribe.RESULT_CHARS)
        text = text[:cut if cut > 0 else transcribe.RESULT_CHARS] + "\n" + words.MORE_IN_FILE
    return {"motion": text, "motion_file": str(at.path / name)}, ""
