"""The transcribe tool: a voice note or recording in a room's own folders (its inbox holds what was sent) becomes text with
a timestamp per segment, saved beside the audio as NAME.transcript.txt and returned to the room. Domain tools live outside
the harness as MCP servers (NON-GOALS); this one is a tool on Yerk's own MCP server because the daemon has the network
and a room's shell has none. It is the one transcription engine (decision 15), in the shape of the box's
tools/transcribe-2pass: ffmpeg cuts the audio into CHUNK-second mono mp3s, under both providers' 25 MB upload cap; pass 1
sends them to OpenAI's whisper-1 in parallel (verbose_json) and drops a segment only when it is near silence twice over
(DROP: whisper's "thanks for watching" over a quiet stretch); with a Groq key, pass 2 sends the same chunks to Groq's
whisper-large-v3-turbo, and a segment whose words the two passes disagree on past DIFFER is marked uncertain with both
readings, so a room says it as unsure instead of repeating a made-up word as fact; where pass 1 wrote no words and
pass 2 heard some, pass 2's lines stand in, marked (fill). With a Meta key, Meta's Muse in DIARIZATION mode says who
talks when (the box tool's third engine): WAV windows of WINDOW seconds every STEP, MUSE_PARALLEL at once, short enough
that Meta answers before it cuts a request at about 2 min; a window's letters (A, B) hold for that request only, so they
are matched across windows by the speaking time they share in each overlap (reconcile); a voice silent through an
overlap gets a new letter after it, so a short splice of each voice's speech from both sides of that break goes to Muse
in two orders, a third when those disagree, and a letter two put with one earlier voice takes its letter again (bridge). Each pass-1 segment takes
the letter covering most of it, so the words and their times stay whisper-1's. One voice writes no letters. The keys
are files in the private folder, the first line of each, read per call and never logged or returned:
OpenAI's is the install's one ([memory] embeddings_key, default secrets/openai.key), Groq's is secrets/groq.key, Meta's
secrets/meta.key. Every paid call is one spend row at the provider's list price (decision 32), and a recording whose
estimate passes GATE_USD waits for the owner's yes. The estimate is the chunks' and the windows': a bridge is a fraction
of a cent and cannot be known before the windows are in. With a Gemini key (secrets/gemini.key), Gemini hears how each
line was said (tone): each chunk's mp3 goes to it with that chunk's lines, numbered, and it answers the numbers of the lines
whose delivery carries more than their words (a laugh, a joke, sarcasm, a stressed word) with a note each; a note goes on its
line only when every word it stresses or quotes is in that line (mark), so the words and their times stay whisper-1's and a
note naming words of its own is left out, counted. Its spend row is the tokens its answer says it used.
"""
from __future__ import annotations

import base64
import difflib
import json
import math
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, TypeGuard

from . import nolink, words

EXTS = (".ogg", ".oga", ".opus", ".m4a", ".mp3", ".wav", ".webm")     # with any audio/* type: a voice note or recording
CHUNK = 840                  # seconds: 14 min of 64 kbit/s mono mp3 is 6.7 MB, under both providers' 25 MB upload cap
RATE = 8000                  # bytes a second of that mp3, so a chunk's length is read from its size
DROP = (0.9, -1.0)           # no_speech_prob over the first and avg_logprob under the second: both, or the segment stays
DIFFER = 0.3                 # a segment is uncertain when the passes disagree on more than this share of its words
GATE_USD = 1.0               # decision 32: a call estimated past this waits for the owner's yes
PARALLEL = 8
BUSY, QUICK = (429, 500, 502, 503, 504), 30    # QUICK seconds: a busy answer inside it is a refusal worth another try (Groq answers a chunk in about 2 s)
PASSES = {                   # engine: (url, model, list price a second, least seconds billed a request), read 2026-10-21
    "openai": ("https://api.openai.com/v1/audio/transcriptions", "whisper-1", 0.006 / 60, 0),       # its pricing page
    "groq": ("https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3-turbo", 0.04 / 3600, 10),   # its docs
    # Groq's model on DeepInfra's OpenAI-compatible endpoint: US$0.0002 a minute, no least, on its model page, read 2026-12-06. The
    # transcripts tool's engine alone (transcripts.engine), never one of run's passes: its key is not handed to run.
    "deepinfra": ("https://api.deepinfra.com/v1/openai/audio/transcriptions", "openai/whisper-large-v3-turbo", 0.0002 / 60, 0),
}
MUSE = ("https://api.meta.ai/v1/asr/transcribe", "muse-voice-transcribe-1.0", 0.18 / 3600, 0)   # PASSES' shape: Meta's page
WINDOW, STEP = 120, 60       # seconds, Muse timed 2026-11-12: 16 requests at once took 41 to 62 s on 120 s windows (8 at once on
                             # 180 s: 84 to 96 s), and Meta cuts one at about 120 s. Neighbours share 60 s: reconcile matches letters by it.
MUSE_PARALLEL, MUSE_WAIT = 16, 100   # Muse requests at once, as timed; seconds a window waits for its answer, under Meta's 120 s
NEAR = 3                     # seconds: a segment no turn touches takes the letter of the turn whose middle is this near its own
# A voice's letters joined across a silence (bridge): the numbers the experiment of 2026-11-12 ran with, on a 28-minute call.
CLIP, PIECES, PIECE = 10, 8, 8          # seconds of a voice's clip, at most this many pieces, a piece at most this long from a turn's start
DENSE, SHORT, PAD = (2.5, 15), 0.7, 0.15    # turns of DENSE s first, then longer ones, then ones of SHORT s or more padded PAD s a side
LEAST, BACK, FAR = 1.5, 3, 30           # a clip under LEAST s is left out; a break's voices: the BACK windows' before it, earlier ones of FAR s
SPACE = (0.2, 0.5)                      # seconds of silence in a splice after each piece, and more after each voice
APART = 5                               # a window heard two letters as two voices when each spoke this long in it: now and then Muse
                                        # gives one voice a second letter for 2 or 3 s (2.1 and 2.6 s that day), and that is no second voice
GROQ_KEY, META_KEY, GEMINI_KEY = "secrets/groq.key", "secrets/meta.key", "secrets/gemini.key"
DEEPINFRA_KEY = "secrets/deepinfra.key"      # the transcripts tool's engine ahead of Groq's (transcripts.engine)
TONE = ("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent", "gemini-3.8-flash")
TONE_RATES, TONE_CHANGE = ((0.75e-6, 3.75e-6), (1.5e-6, 7.5e-6)), "2027-01-01"   # US$ a token in (audio as text) and out
                             # (thinking as output), read 2026-11-27 on its pricing page; the second from TONE_CHANGE on
TONE_IN, TONE_OUT, TONE_WAIT = 37, 8192, 300   # tokens in a second (32 of audio, about 5 of lines), out at most, seconds a read waits
TONE_CHARS = 80              # the most of a note kept on its line
ASK = ("Listen to this recording. Below are its lines as a speech-to-text engine wrote them, numbered, each with its start "
       "and end (MM:SS from the start of this audio). For each line whose delivery carries more than its words, give its "
       "number and a short note in plain words on how it was said: a laugh (the speaker's, or another voice's over it), a "
       "joke or teasing, sarcasm, a deadpan line meant as a joke, hesitation, anger, a sigh. Put each word said with stress, "
       "as the line writes it, in `stress`. Leave out a line said plainly, never quote words a line does not have, and never "
       "rewrite a line.\n\n")
SCHEMA = {"type": "OBJECT", "required": ["lines"], "properties": {"lines": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["n", "tone"], "properties": {"n": {"type": "INTEGER"}, "tone": {"type": "STRING"},
                                                              "stress": {"type": "ARRAY", "items": {"type": "STRING"}}}}}}}
QUOTED = re.compile(r'"([^"]+)(?:"|$)|\u201c([^\u201d]+)(?:\u201d|$)' r"|(?<!\w)'(.+?)(?:'(?!\w)|$)|\u2018(.+?)(?:\u2019(?!\w)|$)")
RESULT_CHARS = 40_000        # the most of the text one result carries, under Claude Code's cap on a tool's answer
WORD = re.compile(r"[a-z0-9']+")
FILLERS = frozenset("um umm uh uhh uhm hmm mm erm".split())    # whisper-1 writes them, Groq's model leaves them out
Book = Callable[[str, float, str], None]     # (engine, usd, note): one spend row
Voices = list[tuple[str, list[tuple[float, float]]]]    # (letter, its clip) for each voice of a splice


class Failed(Exception):
    """A step that stops the call, in words a room can say."""


def is_audio(name: str, kind: str = "") -> bool:
    return Path(name).suffix.lower() in EXTS or kind.startswith("audio/")


def key(path: Path) -> str:
    """A key file's first line, or "" when it is missing or empty."""
    try:
        return path.read_text().split("\n", 1)[0].strip()
    except (OSError, UnicodeDecodeError):
        return ""


def chunks(audio: Path, into: Path) -> list[Path]:
    """The audio as CHUNK-second mono 16 kHz 64 kbit/s mp3s, in order, cut as tools/transcribe-2pass cuts it."""
    if not (exe := shutil.which("ffmpeg")):
        raise Failed("ffmpeg is not installed on this machine")
    p = subprocess.run([exe, "-v", "error", "-y", "-i", str(audio), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", "-f",
                        "segment", "-segment_time", str(CHUNK), str(into / "c%03d.mp3")], capture_output=True, text=True, timeout=900,
                       pass_fds=nolink.fds(audio))
    if p.returncode or not (out := sorted(into.glob("c*.mp3"))):
        raise Failed(f"ffmpeg could not read it as audio: {p.stderr.strip()[-160:] or 'no audio in it'}")
    return out


def starts(seconds: float) -> list[float]:
    """Where each Muse window starts: every STEP seconds until one reaches the end, so a recording under WINDOW is one."""
    return [i * STEP for i in range(1 + max(0, math.ceil((seconds - WINDOW) / STEP)))]


def windows(audio: Path, into: Path, at: list[float]) -> list[Path]:
    """The audio as mono 16 kHz 16-bit PCM WAVs of WINDOW seconds from each start in `at`, the one audio Muse takes, cut
    with -ss and -t, since `-f segment` cannot overlap them."""
    if not (exe := shutil.which("ffmpeg")):
        raise Failed("ffmpeg is not installed on this machine")
    out = []
    for i, start in enumerate(at):
        out.append(into / f"w{i:03d}.wav")
        p = subprocess.run([exe, "-v", "error", "-y", "-ss", str(start), "-t", str(WINDOW), "-i", str(audio), "-vn", "-ac", "1", "-ar",
                            "16000", "-c:a", "pcm_s16le", "-map_metadata", "-1", str(out[-1])], capture_output=True, text=True, timeout=900,
                           pass_fds=nolink.fds(audio))
        if p.returncode:
            raise Failed(f"ffmpeg could not cut window {i + 1}: {p.stderr.strip()[-160:]}")
    return out


def post(engine: str, secret: str, chunk: Path, timeout: float = 600) -> dict[str, Any]:
    """One chunk to one provider, verbose_json in English as the box tool asks."""
    url, model = PASSES[engine][0], PASSES[engine][1]
    edge = uuid.uuid4().hex
    head = "".join(f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                   for k, v in (("model", model), ("response_format", "verbose_json"), ("language", "en")))
    body = (f'{head}--{edge}\r\nContent-Disposition: form-data; name="file"; filename="{chunk.name}"\r\n'
            "Content-Type: audio/mpeg\r\n\r\n").encode() + chunk.read_bytes() + f"\r\n--{edge}--\r\n".encode()
    return send(url, model, secret, edge, body, timeout)


def muse(secret: str, wav: Path, timeout: float = MUSE_WAIT) -> dict[str, Any]:
    """One window to Meta's Muse in DIARIZATION mode, in the one shape its live API takes (the box tool's _muse_post): a
    `request` part of JSON, an `audio` part of WAV."""
    edge, ask = uuid.uuid4().hex, json.dumps({"model": MUSE[1], "mode": "DIARIZATION", "audioEncoding": "WAV"})
    body = (f'--{edge}\r\nContent-Disposition: form-data; name="request"\r\nContent-Type: application/json\r\n\r\n{ask}\r\n'
            f'--{edge}\r\nContent-Disposition: form-data; name="audio"; filename="{wav.name}"\r\nContent-Type: audio/wav\r\n\r\n'
            ).encode() + wav.read_bytes() + f"\r\n--{edge}--\r\n".encode()
    return send(MUSE[0], MUSE[1], secret, edge, body, timeout)


def gemini(secret: str, chunk: Path, lines: str, timeout: float = TONE_WAIT) -> dict[str, Any]:
    """One chunk's mp3 and its numbered lines to Gemini for how they were said, its answer JSON in SCHEMA's shape, at low
    thinking; the key in its own header, never in the URL."""
    body = json.dumps({"contents": [{"role": "user", "parts": [
        {"inlineData": {"mimeType": "audio/mp3", "data": base64.b64encode(chunk.read_bytes()).decode()}}, {"text": ASK + lines}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": TONE_OUT,
                             "thinkingConfig": {"thinkingLevel": "low"}}}).encode()
    return send(TONE[0], TONE[1], secret, "", body, timeout, {"x-goog-api-key": secret, "User-Agent": "yerk-ai", "Content-Type": "application/json"})


def send(url: str, model: str, secret: str, edge: str, body: bytes, timeout: float, head: dict[str, str] | None = None) -> dict[str, Any]:
    """A multipart body to one provider (or a body with its own `head`), the key never in the error: three tries on a busy
    answer inside QUICK seconds, one on a request that ran long (a timeout, or an error after QUICK), and the error says
    its code and seconds, never HTML."""
    last = ""
    for attempt in range(1, 4):
        req = urllib.request.Request(url, data=body, headers=head or {"Authorization": f"Bearer {secret}", "User-Agent": "yerk-ai",
                                                                      "Content-Type": f"multipart/form-data; boundary={edge}"})
        began = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return dict(json.loads(r.read()))
        except urllib.error.HTTPError as e:
            text = e.read()[:160].decode(errors="replace").strip()
            what, said, again = f"HTTP {e.code}", "" if "<" in text else text, e.code in BUSY
        except (urllib.error.URLError, OSError, ValueError) as e:
            cause = getattr(e, "reason", e)
            what, said, again = type(e).__name__, str(cause), not isinstance(cause, TimeoutError)
        took = time.monotonic() - began
        last = f"{what} after {took:.0f} s" + (f": {said}" if said else "")
        if not again or took > QUICK:
            break
        if attempt < 3:
            time.sleep(5 * attempt)
    raise Failed(f"{model} did not answer: {' '.join(last.replace(secret, '<key>').split())}")


def kept(data: dict[str, Any], offset: float) -> list[dict[str, Any]]:
    """A pass's segments, the chunk's offset added, less the near-silence ones whisper makes up (both DROP marks)."""
    return [{"start": float(s["start"]) + offset, "end": float(s["end"]) + offset, "text": str(s.get("text") or "").strip()}
            for s in data.get("segments") or []
            if not (float(s.get("no_speech_prob") or 0) > DROP[0] and float(s.get("avg_logprob") or 0) < DROP[1])]


def tokens(text: str) -> list[tuple[str, str]]:
    """(as written, as compared) per word: compared in lower case, by its letters, digits and apostrophes, a filler never."""
    return [(raw, n) for raw in text.split() if (n := "".join(WORD.findall(raw.lower().replace("’", "'")))) and n not in FILLERS]


def fill(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """One chunk's lines where pass 1 wrote no words (whisper-1 can write ♪ through minutes of a call): a pass-2 segment
    with words that shares more time with such pass-1 segments than with ones that have words takes their place, marked
    `second_only`, and a wordless pass-1 segment it overlaps goes; when pass 1 has no word in the whole chunk (marks, or no
    segment at all), every pass-2 segment with words does. Returns the chunk's lines in time order and the rest of pass 2,
    for check to read against the pass-1 segments left."""
    said = [bool(tokens(f["text"])) for f in first]

    def lean(s: dict[str, Any]) -> float:          # its seconds over wordless pass-1 segments less its seconds over the others
        return sum((-1 if w else 1) * max(0.0, min(s["end"], f["end"]) - max(s["start"], f["start"])) for f, w in zip(first, said))
    took = [bool(tokens(s["text"])) and (lean(s) > 0 or not any(said)) for s in second]
    only = [dict(s, second_only=True) for s, t in zip(second, took) if t]
    left = [f for f, w in zip(first, said) if w or not any(min(f["end"], s["end"]) > max(f["start"], s["start"]) for s in only)]
    return sorted(left + only, key=lambda s: s["start"]), [s for s, t in zip(second, took) if not t]


def check(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> None:
    """Marks each pass-1 segment of one chunk whose words pass 2 reads differently past DIFFER, with `other`, pass 2's
    reading of the same stretch. The two are aligned word by word across the whole chunk, so a segment boundary the two
    passes put in different places is no disagreement; words only pass 2 heard count against the segment before them."""
    a = [(k, n) for k, s in enumerate(first) for _, n in tokens(s["text"])]
    b = [t for s in second for t in tokens(s["text"])]
    if not a:
        return
    seg, size, differ = [k for k, _ in a], Counter(k for k, _ in a), Counter[int]()
    at = [0] * len(a) + [len(b)]                 # where each pass-1 word falls in pass 2's words
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [n for _, n in a], [n for _, n in b], autojunk=False).get_opcodes():
        for i in range(i1, i2):
            at[i] = j1 + (i - i1) * (j2 - j1) // (i2 - i1)
            differ[seg[i]] += tag != "equal"
        if (extra := (j2 - j1) - (i2 - i1)) > 0 and tag != "equal":
            differ[seg[max(i2 - 1, 0)]] += extra
    starts = {k: i for i, k in reversed(list(enumerate(seg)))}
    order = sorted(starts)
    for n, k in enumerate(order):
        if differ[k] / size[k] > DIFFER:
            lo, hi = 0 if n == 0 else at[starts[k]], at[starts[order[n + 1]]] if n + 1 < len(order) else len(b)
            first[k]["other"] = " ".join(raw for raw, _ in b[lo:hi]) or words.NO_WORDS


def turns(data: dict[str, Any], offset: float) -> list[dict[str, Any]]:
    """A Muse answer's turns as {start, end, speaker} in seconds from the recording's start (its startMs and endMs, the
    window's offset added), one with no letter, no words or no length left out; an answer with no list of turns fails, naming what
    it has, so a change in its shape is said, never read as silence."""
    try:
        return [{"start": float(t["startMs"]) / 1000 + offset, "end": float(t["endMs"]) / 1000 + offset, "speaker": str(t["speaker"]).strip()}
                for t in data["turns"] if str(t.get("speaker") or "").strip() and str(t.get("transcript") or "").strip()
                and float(t["endMs"]) > float(t["startMs"])]
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise Failed(f"its answer did not read as turns ({type(e).__name__} {e}; its keys: {', '.join(sorted(map(str, data)))})") from None


def reconcile(per: list[list[dict[str, Any]]], at: list[float]) -> tuple[list[dict[str, Any]], int, list[list[dict[str, Any]]]]:
    """Each window's turns (seconds from the recording's start, the window's own letters; the windows start at `at`) as
    one list in the recording's letters, how many letters after the recording's first voices got a new letter, matched by
    none, and each window's turns in the recording's letters. Window 1's letters are the recording's. A later window's
    letters are matched to the ones they share the most speaking time with inside its overlap with the window before,
    both clipped to it, the pairs taken by that time, most first, one to one; a letter left over gets the next letter
    unused. A turn inside an overlap is kept from the earlier window only."""
    out, prev = list(per[0] if per else []), per[0] if per else []
    used, new, each = {t["speaker"] for t in out}, 0, per[:1]
    for i in range(1, len(per)):
        lo, hi = at[i], at[i - 1] + WINDOW
        shared = defaultdict[tuple[str, str], float](float)   # seconds shared, a float: a Counter types its counts as int
        for a in prev:
            for b in per[i]:
                if (both := min(a["end"], b["end"], hi) - max(a["start"], b["start"], lo)) > 0:
                    shared[(b["speaker"], a["speaker"])] += both
        to: dict[str, str] = {}
        for (mine, theirs), _ in sorted(shared.items(), key=lambda kv: (-kv[1], kv[0])):
            if mine not in to and theirs not in to.values():
                to[mine] = theirs
        late = bool(used)                          # no window before heard anyone: these are the recording's first voices
        for mine in sorted({t["speaker"] for t in per[i]} - set(to)):
            to[mine] = next((c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in used), f"S{len(used) + 1}")
            used.add(to[mine])
            new += late
        prev = [dict(t, speaker=to[t["speaker"]]) for t in per[i]]
        each.append(prev)
        out += [dict(t, start=max(t["start"], hi)) for t in prev if t["end"] > hi]
    return sorted(out, key=lambda t: (t["start"], t["end"])), new, each


def speaker(s: dict[str, Any], heard: list[dict[str, Any]]) -> str | None:
    """The letter whose turns cover the most of a segment's span; for a segment no turn touches, the letter of the turn
    whose middle is nearest the segment's, within NEAR seconds, else none."""
    cover = Counter[str]()
    for t in heard:
        if (both := min(s["end"], t["end"]) - max(s["start"], t["start"])) > 0:
            cover[t["speaker"]] += both
    if cover:
        return cover.most_common(1)[0][0]
    mid = (s["start"] + s["end"]) / 2
    near = min(((abs((t["start"] + t["end"]) / 2 - mid), str(t["speaker"])) for t in heard), default=None)
    return near[1] if near and near[0] <= NEAR else None


def clip(said: list[dict[str, Any]], near: float) -> list[tuple[float, float]]:
    """A voice's dense speech near `near` as (start, end) pieces in time order, about CLIP seconds in at most PIECES, the
    same stretch never twice: its turns of DENSE seconds, nearest first, each from its start and at most PIECE long; then a
    longer turn's first PIECE seconds; then turns of SHORT seconds or more, padded PAD each side. A piece cut from the middle
    of a long turn holds its pauses, and a short one alone Muse often does not hear."""
    def rank(t: dict[str, Any]) -> tuple[int, float]:
        n = t["end"] - t["start"]
        return 0 if DENSE[0] <= n <= DENSE[1] else 1 if n > DENSE[1] else 2, abs((t["start"] + t["end"]) / 2 - near)
    pieces: list[tuple[float, float]] = []
    for t in sorted((t for t in said if t["end"] - t["start"] >= SHORT), key=rank):
        if sum(e - s for s, e in pieces) >= CLIP or len(pieces) >= PIECES:
            break
        s, e = ((t["start"], min(t["end"], t["start"] + PIECE)) if t["end"] - t["start"] >= DENSE[0] else
                (max(0.0, t["start"] - PAD), t["end"] + PAD))
        if not any(min(e, b) > max(s, a) for a, b in pieces):
            pieces.append((s, e))
    return sorted(pieces)


def breaks(heard: list[dict[str, Any]], each: list[list[dict[str, Any]]], at: list[float]) -> list[tuple[Voices, Voices]]:
    """Where a voice may have come back under a new letter, as (the voices before, the letters minted there): a window,
    past the first one that heard any voice, with letters that matched nothing. The voices before are the ones the BACK
    windows before it heard and any earlier one with FAR seconds of speech, clipped nearest its start from what the
    windows before it heard; a minted letter is clipped from it on, nearest the end of the minute it shares with the
    window before. A clip under LEAST seconds is left out, and a break left with none on a side is not bridged."""
    def of(x: str, windows: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
        return [t for w in windows for t in w if t["speaker"] == x]
    talk, seen, out = Counter[str](), set[str](), []
    for t in heard:
        talk[t["speaker"]] += t["end"] - t["start"]
    for i, mine in enumerate({t["speaker"] for t in w} for w in each):
        if seen and (minted := sorted(mine - seen)):
            recent = sorted({t["speaker"] for w in each[max(0, i - BACK):i] for t in w})
            before = [(g, clip(of(g, each[:i]), at[i])) for g in recent + sorted(g for g in seen - set(recent) if talk[g] >= FAR)]
            after = [(u, clip(of(u, each[i:]), at[i - 1] + WINDOW)) for u in minted]
            before, after = ([(x, p) for x, p in side if sum(e - s for s, e in p) >= LEAST] for side in (before, after))
            if before and after:
                out.append((before, after))
        seen |= mine
    return out


def splice(voices: Voices, wavs: list[Path], at: list[float], into: Path) -> tuple[list[tuple[str, float, float]], float]:
    """The voices' clips as one WAV as the windows are (mono, 16 kHz, 16-bit), each piece read from the window it starts
    in, which holds it (a piece is under a minute long), SPACE[0] seconds of silence after each piece and SPACE[1] more
    after each voice; a piece past the end of the audio is filled with silence. Returns each voice's (letter, start, end)
    in it, and its seconds."""
    def size(seconds: float) -> int:               # bytes of that audio
        return 2 * round(seconds * 16000)
    pcm, spans = bytearray(), []
    for who, pieces in voices:
        begin = len(pcm) / size(1)
        for s, e in pieces:
            i = max(k for k, x in enumerate(at) if x <= s)
            with wave.open(str(wavs[i]), "rb") as w:
                w.setpos(min(w.getnframes(), size(s - at[i]) // 2))
                pcm += w.readframes(size(e - s) // 2).ljust(size(e - s), b"\0") + bytes(size(SPACE[0]))
        spans.append((who, begin, len(pcm) / size(1)))
        pcm += bytes(size(SPACE[1]))
    with wave.open(str(into), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        out.writeframes(bytes(pcm))
    return spans, len(pcm) / size(1)


def letters(spans: list[tuple[str, float, float]], data: dict[str, Any]) -> dict[str, str | None]:
    """Each voice's letter in a splice's Muse answer: the one covering most of its span, None for one no turn touches
    (speaker() given only the turns that touch it, so never a nearest one)."""
    said = turns(data, 0.0)
    return {who: speaker({"start": a, "end": b}, [t for t in said if t["end"] > a and t["start"] < b]) for who, a, b in spans}


def usable(got: dict[str, str | None] | None, apart: list[set[str]]) -> TypeGuard[dict[str, str | None]]:
    """A splice's letters are used unless it failed (None) or gave one letter to two voices that a single window heard
    as two (`apart`: the letters that spoke APART seconds in each window)."""
    return got is not None and not any(x != y and a is not None and got[y] == a and any({x, y} <= w for w in apart)
                                       for x, a in got.items() for y in got)


def join(found: list[tuple[Voices, Voices]], tries: list[list[dict[str, str | None] | None]],
         apart: list[set[str]]) -> tuple[dict[str, str], list[str]]:
    """{letter: the earliest letter of the group it joins} for each minted letter that two used splices of its break
    (`tries`, each break's splices' letters) each put with voices of exactly one group, the same group in both, unless a
    window heard it apart from a letter of that group; and the letters left unsure. One that two heard with no earlier
    voice is a new voice, in neither. The breaks are taken in window order, so a join made at an earlier one counts at a
    later one."""
    root, unsure = dict[str, str](), list[str]()
    for (before, after), got in zip(found, tries):
        used = [g for g in got if usable(g, apart)]
        for u, _ in after:
            votes = Counter(frozenset(root.get(x, x) for x, _ in before if g[x] == g[u]) for g in used if g[u] is not None)
            with_, n = votes.most_common(1)[0] if votes else (frozenset[str](), 0)
            if n >= 2 and len(with_) <= 1:
                if not with_:                      # two heard it, with no earlier voice: a new one
                    continue
                r = next(iter(with_))
                if not any(u in w and x in w for w in apart for x in (r, *(k for k, v in root.items() if v == r))):
                    root[u] = r
                    continue
            unsure.append(u)
    return root, unsure


def bridge(heard: list[dict[str, Any]], each: list[list[dict[str, Any]]], at: list[float], wavs: list[Path], into: Path, secret: str,
           book: Book) -> tuple[dict[str, str], list[str]]:
    """A voice's letters joined across a silence: each break's voices (breaks) spliced in two orders, the voices before
    then the minted letters and the reverse, all sent to Muse at once; where those two leave a letter unsure and one of
    them is used, a third order is sent once, with the voices before reversed (with one voice before, the same order again).
    Returns join's joins and the letters left unsure. Each request answered is one spend row at Muse's price for its
    seconds; a splice that cannot be cut, or a request that fails or runs long, joins nothing and is never an error."""
    found, sent = breaks(heard, each, at), list[Path]()
    apart = [{x for x in {t["speaker"] for t in w} if sum(t["end"] - t["start"] for t in w if t["speaker"] == x) >= APART} for w in each]

    def send(orders: list[Voices]) -> list[dict[str, str | None] | None]:
        paths = [into / f"b{len(sent) + k:03d}.wav" for k in range(len(orders))]
        try:
            cut = [splice(o, wavs, at, p) for o, p in zip(orders, paths)]
        except (OSError, EOFError, wave.Error):
            return [None] * len(orders)
        sent.extend(paths)

        def one(k: int) -> dict[str, str | None] | None:
            try:
                data = muse(secret, paths[k])
                book(f"meta/{MUSE[1]}", max(cut[k][1], MUSE[3]) * MUSE[2], f"bridge {len(sent) - len(paths) + k + 1} of {len(sent)}, {cut[k][1]:.0f} s")
                return letters(cut[k][0], data)
            except Failed:
                return None
        with ThreadPoolExecutor(max_workers=MUSE_PARALLEL) as pool:
            return list(pool.map(one, range(len(orders))))
    got = send([o for before, after in found for o in (before + after, after + before)])
    tries = [got[2 * n:2 * n + 2] for n in range(len(found))]
    unsure = set(join(found, tries, apart)[1])       # Muse's answers vary: the two can disagree on a voice a third one settles
    redo = [n for n, (_, after) in enumerate(found) if unsure & {u for u, _ in after} and any(usable(g, apart) for g in tries[n])]
    third = [found[n][0][::-1] + found[n][1] if not usable(tries[n][0], apart) else found[n][1] + found[n][0][::-1] for n in redo]
    for n, g in zip(redo, send(third)):
        tries[n].append(g)
    return join(found, tries, apart)


def rates(day: str = "") -> tuple[float, float]:
    """Gemini's list price a token in and out on `day` (YYYY-MM-DD, today when empty): TONE_RATES' second from TONE_CHANGE."""
    return TONE_RATES[(day or time.strftime("%Y-%m-%d")) >= TONE_CHANGE]


def listed(lines: list[dict[str, Any]], offset: float) -> str:
    """A chunk's lines as Gemini reads them: `N. [MM:SS-MM:SS] words`, numbered from 1, the times from the chunk's start."""
    def mmss(t: float) -> str:
        return f"{max(0, int(t - offset)) // 60:02d}:{max(0, int(t - offset)) % 60:02d}"
    return "\n".join(f"{n}. [{mmss(s['start'])}-{mmss(s['end'])}] {s['text']}" for n, s in enumerate(lines, 1))


def notes(data: dict[str, Any]) -> list[Any]:
    """A Gemini answer's notes, its first candidate's text read as SCHEMA's JSON; an answer that does not read so fails,
    naming why (a block, a finish reason, or the shape it has), never read as a recording said plainly."""
    try:
        return list(json.loads("".join(str(x.get("text") or "") for x in data["candidates"][0]["content"]["parts"]
                                       if not x.get("thought")))["lines"])
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
        first = (data.get("candidates") or [{}])[0] if isinstance(data.get("candidates"), list) else {}
        why = (data.get("promptFeedback") or {}).get("blockReason") or (first.get("finishReason") if isinstance(first, dict) else "")
        raise Failed(f"its answer did not read as notes ({why or type(e).__name__}; its keys: {', '.join(sorted(map(str, data)))})") from None


def mark(lines: list[dict[str, Any]], said: list[Any]) -> int:
    """Each note on the line its number names (1 is the first of `lines`) as `tone`: its words on one line, cut to TONE_CHARS,
    then the words it says were stressed (a `stress` that is not a list is none). A note is left out when no line has its
    number, it says nothing, or a word it stresses or quotes (QUOTED: double or single, straight or curly, one never closed
    running to the end, read before the cut) is not in the line's words, since a read never says words of its own. Returns the count left out."""
    out = 0
    for x in said:
        n = x.get("n") if isinstance(x, dict) else None
        if not isinstance(n, int) or not 1 <= n <= len(lines):
            out += 1
            continue
        have = {w for _, w in tokens(lines[n - 1]["text"])}
        say = " ".join(str(x.get("tone") or "").split())
        stress = [s for y in (x.get("stress") if isinstance(x.get("stress"), list) else []) if isinstance(y, str) and tokens(s := " ".join(y.split()))]
        quoted, say = ["".join(q) for q in QUOTED.findall(say)], say[:TONE_CHARS].strip(" ;,.")
        if not (say or stress) or any(not {k for _, k in tokens(w)} <= have for w in stress + quoted):
            out += 1
            continue
        lines[n - 1]["tone"] = "; ".join(p for p in (say, words.TONE_STRESS.format(words=", ".join(stress)) if stress else "") if p)
    return out


def tone(parts: list[Path], per: list[list[dict[str, Any]]], secret: str, book: Book) -> tuple[int, list[int], str]:
    """Each chunk's lines (`per`, the recording's times) read by Gemini for how they were said, in parallel, a chunk with no
    line never sent, and its notes put on its lines (mark). Returns how many notes were left out, the chunks whose read
    failed (from 1) and the first one's error. Each answer is one spend row for the tokens it says it used, else at its
    estimate."""
    def one(i: int) -> list[Any] | Failed | None:
        if not per[i]:
            return None
        try:
            data = gemini(secret, parts[i], listed(per[i], i * CHUNK))
        except (Failed, OSError) as e:                 # a read never stops the call: its chunk's lines go without notes
            return e if isinstance(e, Failed) else Failed(f"its chunk could not be read ({type(e).__name__})")
        use, (cin, cout) = data.get("usageMetadata") or {}, rates()
        spent = ((use.get("promptTokenCount") or 0) * cin + ((use.get("candidatesTokenCount") or 0) + (use.get("thoughtsTokenCount") or 0)) * cout
                 if use.get("promptTokenCount") else (parts[i].stat().st_size / RATE * TONE_IN) * cin + TONE_OUT * cout)
        book(f"google/{TONE[1]}", spent, f"tone, chunk {i + 1} of {len(parts)}")
        try:
            return notes(data)
        except Failed as e:
            return e
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        got = list(pool.map(one, range(len(parts))))
    left = sum(mark(per[i], g) for i, g in enumerate(got) if isinstance(g, list))
    bad = [(i + 1, str(g)) for i, g in enumerate(got) if isinstance(g, Failed)]
    return left, [i for i, _ in bad], bad[0][1] if bad else ""


def hhmmss(t: float) -> str:
    s = max(0, int(t))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def line(s: dict[str, Any]) -> str:
    said = (words.UNCERTAIN.format(first=s["text"], second=s["other"]) if "other" in s else
            words.SECOND_ONLY.format(text=s["text"]) if "second_only" in s else s["text"])
    return (f"[{hhmmss(s['start'])} -> {hhmmss(s['end'])}] {s['speaker'] + ': ' if s.get('speaker') else ''}{said}"
            + (words.TONE_NOTE.format(tone=s["tone"]) if s.get("tone") else ""))


def run(audio: Path, openai_key: Path, groq_key: Path, book: Book, owner_yes: bool = False, meta_key: Path | None = None,
        gemini_key: Path | None = None, *, scratch: Path | None = None, into: nolink.Folder | None = None,
        figures: bool = True) -> dict[str, Any]:
    """The tool's whole call, blocking (the daemon runs it off the loop): {"ok": False, "error"} on any stop, else the
    transcript's file, text and counts. Pass 2 runs when the Groq key is there; a chunk it failed on stays unchecked.
    The speakers run when the Meta key is there; a window that failed leaves every line unlabelled, so no window starts
    after it, and the file says why. A voice given a new letter after a silence is joined back to its earlier one where
    Muse says so (bridge); a bridge that fails joins nothing. The tone runs when the Gemini key is there, beside the
    speakers' last steps; a chunk it failed on has no notes, and the file's tone line says why, as it does with no key.
    Its scratch (the chunks and the windows ffmpeg cuts) is a folder of its own made 0700 in `scratch`, the room's own
    folder, which no shell of the room writes (the system's temp folder when none is given), never the audio's folder. The
    audio's folder is held for the whole run (`into`, the daemon's, held from the room's own folder; else opened by its path
    at the start): the audio opened O_NOFOLLOW through it once and ffmpeg given that open file, never its name, and the
    transcript made new in it through its fd (nolink), so a swap of the folder meanwhile takes nothing out of it. `figures`
    false (a room with people, config.owner_alone): the gate's refusal names no amount (OVER_GATE_PEOPLE)."""
    try:
        folder = into or nolink.Folder(audio.parent, make=False)
    except OSError as e:
        return {"ok": False, "error": str(e)}
    try:
        return transcribed(audio, folder, openai_key, groq_key, book, owner_yes, meta_key, gemini_key, scratch, figures)
    finally:
        if into is None:
            folder.close()


def transcribed(audio: Path, folder: nolink.Folder, openai_key: Path, groq_key: Path, book: Book, owner_yes: bool, meta_key: Path | None,
                gemini_key: Path | None, scratch: Path | None, figures: bool = True) -> dict[str, Any]:
    secrets = {e: key(p) for e, p in (("openai", openai_key), ("groq", groq_key), ("meta", meta_key), ("gemini", gemini_key)) if p}
    if not secrets["openai"]:
        return {"ok": False, "error": words.NO_SPEECH_KEY}
    engines, why = [e for e in PASSES if secrets.get(e)], "" if secrets.get("meta") else words.NO_META_KEY     # with a key given
    try:
        with tempfile.TemporaryDirectory(prefix=".transcribe-", dir=scratch) as tmp, nolink.given(folder, audio.name) as src:
            parts = chunks(src, Path(tmp))
            secs = [p.stat().st_size / RATE for p in parts]
            at = [] if why else starts(sum(secs))
            wsecs = [min(WINDOW, sum(secs) - s) for s in at]
            usd = {e: [max(s, PASSES[e][3]) * PASSES[e][2] for s in secs] for e in engines}
            usd["meta"] = [max(s, MUSE[3]) * MUSE[2] for s in wsecs]
            usd["gemini"] = [s * TONE_IN * rates()[0] + TONE_OUT * rates()[1] for s in secs] if secrets.get("gemini") else []
            if (est := sum(map(sum, usd.values()))) > GATE_USD and not owner_yes:
                return {"ok": False, "error": (words.OVER_GATE if figures else words.OVER_GATE_PEOPLE).format(minutes=round(sum(secs) / 60), usd=est)}
            wins: list[Path] = []
            try:
                wins = windows(src, Path(tmp), at) if at else []
            except (Failed, OSError, subprocess.SubprocessError) as e:
                why = str(e)
            stop = threading.Event()                   # a Muse window failed: the letters are lost, so no window starts after it

            def one(job: tuple[str, int]) -> tuple[tuple[str, int], dict[str, Any] | Failed | None]:
                e, i = job
                if e == "meta" and stop.is_set():
                    return job, None
                try:
                    data = muse(secrets[e], wins[i]) if e == "meta" else post(e, secrets[e], parts[i])
                except Failed as err:
                    if e == "meta":
                        stop.set()
                    return job, err
                model, what, of, s = (MUSE[1], "window", len(wins), wsecs[i]) if e == "meta" else (PASSES[e][1], "chunk", len(parts), secs[i])
                book(f"{e}/{model}", usd[e][i], f"{what} {i + 1} of {of}, {s:.0f} s")
                return job, data
            with ThreadPoolExecutor(max_workers=PARALLEL) as ex, ThreadPoolExecutor(max_workers=MUSE_PARALLEL) as mx:
                meta = mx.map(one, [("meta", i) for i in range(len(wins))])
                got = dict(ex.map(one, [(e, i) for e in engines for i in range(len(parts))])) | dict(meta)
            if bad := [f"chunk {i + 1}: {r}" for i in range(len(parts)) if isinstance(r := got[("openai", i)], Failed)]:
                return {"ok": False, "error": "; ".join(bad)}
            if lost := [i for i in range(len(wins)) if isinstance(got[("meta", i)], Failed)]:
                unsent = sum(got[("meta", i)] is None for i in range(len(wins)))
                why = (words.MUSE_FAILED.format(windows=", ".join(str(i + 1) for i in lost), of=len(wins), error=got[("meta", lost[0])])
                       + (words.MUSE_UNSENT.format(n=unsent) if unsent else ""))
            per: list[list[dict[str, Any]]] = []
            unchecked = []
            for i in range(len(parts)):
                first = kept(r, i * CHUNK) if isinstance(r := got[("openai", i)], dict) else []
                if isinstance(second := got.get(("groq", i)), dict):
                    first, rest = fill(first, kept(second, i * CHUNK))
                    check([s for s in first if "second_only" not in s], rest)
                elif "groq" in engines:
                    unchecked.append(str(i + 1))
                per.append(first)
            segs = [s for first in per for s in first]
            with ThreadPoolExecutor(max_workers=1) as side:     # the tone beside the speakers' last steps, while the chunks are here
                read = side.submit(tone, parts, per, secrets["gemini"], book) if secrets.get("gemini") else None
                try:                                   # with no window lost, every answer is there to read
                    heard, _, each = ([], 0, []) if why else reconcile(
                        [turns(r, at[i]) for i in range(len(wins)) if isinstance(r := got[("meta", i)], dict)], at)
                except Failed as e:
                    heard, each, why = [], [], str(e)
                joins, unsure = bridge(heard, each, at, wins, Path(tmp), secrets["meta"], book) if each else ({}, [])    # while the WAVs are here
                left, failed, error = read.result() if read else (0, [], "")
    except (Failed, OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": str(e)}
    heard = [dict(t, speaker=joins.get(t["speaker"], t["speaker"])) for t in heard]    # each turn in its group's earliest letter
    said = Counter[str]()
    for t in heard:
        said[t["speaker"]] += t["end"] - t["start"]
    for s in segs if len(said) > 1 else []:
        if who := speaker(s, heard):
            s["speaker"] = who
    talk = (words.NO_SPEAKERS.format(why=why or words.NO_TURNS) if why or not said else words.ONE_VOICE if len(said) == 1 else
            words.SPEAKERS.format(who=", ".join(f"{k} {int(v) // 60}:{int(v) % 60:02d}" for k, v in sorted(said.items())))
            + (words.UNMATCHED.format(n=len(unsure), s="s" * (len(unsure) != 1)) if unsure else ""))
    n, only, text = sum("other" in s for s in segs), sum("second_only" in s for s in segs), "\n".join(line(s) for s in segs)
    how = (words.UNCHECKED if "groq" not in engines else
           words.PART_CHECKED.format(chunks=", ".join(unchecked), n=n, of=len(segs) - only) if unchecked else
           words.CHECKED.format(n=n, of=len(segs) - only)) + (words.SECOND_ONLY_HEAD.format(n=only) if only else "")
    head = words.TRANSCRIPT_HEAD.format(name=audio.name, minutes=round(sum(secs) / 60, 1), how=how)
    top = "" if talk == words.ONE_VOICE else f"{talk}\n"           # one voice: the file as it was before speakers
    toned, chunk = sum(bool(s.get("tone")) for s in segs), ", ".join(map(str, failed))
    feel = (words.NO_TONE.format(why=words.NO_GEMINI_KEY) if not read else       # every chunk with lines failed: none was read
            words.NO_TONE.format(why=words.TONE_FAILED.format(chunks=chunk, of=len(parts), error=error)) if len(failed) == sum(map(bool, per)) > 0 else
            words.TONE_READ.format(n=toned, of=len(segs), model=TONE[1]) + (words.TONE_DROPPED.format(n=left, s="s" * (left != 1)) if left else "")
            + (words.TONE_PART.format(chunks=chunk, error=error) if failed else ""))
    out = folder.write(f"{audio.stem}.transcript.txt", f"{head}\n{top}{feel}\n{text}\n")
    shown = text if len(text) <= RESULT_CHARS else text[:text.rfind("\n", 0, RESULT_CHARS)] + "\n" + words.MORE_IN_FILE
    return {"ok": True, "file": str(out), "about": head, "uncertain": n, "segments": len(segs), "text": shown,
            "speakers": {k: round(v) for k, v in sorted(said.items())}, "speakers_how": talk, "speakers_joined": len(joins),
            "tone": toned, "tone_how": feel, "next": words.TRANSCRIBED_NEXT}
