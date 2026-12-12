"""The transcripts tool: every video on a profile (a TikTok account, a YouTube channel, any page yt-dlp lists as a playlist)
as text in one run from the profile's link, one file a video and one file of them all, under transcripts/<site>-<name>/ in
the room's work folder, so a room asked for a creator's every word never calls watch once a video. The daemon lists the
profile in the room's turn (one `yt-dlp --flat-playlist -J`, nothing downloaded), says the count and the most it can cost,
and holds a run past transcribe's US$1 gate for the owner's yes; the rest runs in the background and the room is asked a
turn at its end. A video is read the cheapest way it can be: its own captions, free, when its page has them; else its
sound alone, streamed by yt-dlp into ffmpeg and out as a 16 kHz mono mp3 held in memory, never a video or a sound file on
the disk. Short clips are glued into CHUNK-second files with GAP seconds of silence between them, so a provider's least
seconds billed a request (Groq's 10) is paid once a chunk, not once a clip, and each glued chunk is heard in ONE pass, by
the cheapest engine whose key is there (engine): DeepInfra's whisper-large-v3-turbo (US$0.012 an hour), else
Groq's whisper-large-v3-turbo when its key is there (US$0.04 an hour), else OpenAI's whisper-1; no frames, no second pass,
no speakers, no tone. The sound is played to the engine faster when a check shows its words hold: the first chunk of a run
with more than one is heard at 1x, its files written from that reading, then again at each of SPEEDS in turn, fastest
first; the first whose words share HOLD with the 1x reading is kept for the rest, and when none does the run stays at 1x
with nothing lost. Each line goes back to its video by the middle of its time. The pulls run PULLS at once across every
room's run (PULLING) under nice and ionice's idle class, ffmpeg on one thread, so the run waits on the network and never on
the owner's machine; a site that meets a burst with its bot check (YouTube) is paced across every room's run too (PACED):
fewer at once and a pause between two starting. The first video a site answers with its bot check or its rate limit (WALL)
stops the run: no pull starts after it, and the rest are left for a later run. A video whose file is there already is never
pulled or paid again, so a second run on the same profile takes only what is new. A site with an account the owner saved is
read signed in with its cookies, paced by the account's turn in every room's run in PACED's place, and an Instagram profile
listed by the account (signin); read signed in, the account's sign-in check is a wall too (signin.WALL).
"""
from __future__ import annotations

import contextlib
import difflib
import functools
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import captions, nolink, signin, transcribe, watch, words
from .config import write_private

FOLDER = "transcripts"       # under a room's work folder: a folder a profile
ALL = "all.txt"              # the one file of every video's transcript, in the profile's order
MOST = 5000                  # the most videos one run takes (`most` asks fewer)
PULLS = 12                   # videos read at once, each under nice and the idle I/O class, however many rooms run
PULLING = threading.BoundedSemaphore(PULLS)    # held by each video's read in every room's run, so two rooms still read 12
CHUNK = 840                  # seconds of sound one request carries as heard: 14 min of 32 kbit/s mp3 is 3.4 MB, under the 25 MB cap
GAP = 1.0                    # seconds of silence between two videos in a chunk, so a line never runs from one into the next: half a second as heard at 2x
SPEEDS, HOLD = (2.0, 1.5), 0.9    # the speeds the check tries, fastest first, the first that holds kept, and the share of words it must keep
CARRY = 24_000_000           # bytes one request may carry: under both providers' 25 MB upload cap (transcribe.CHUNK's note)
BYTES = 4000                 # bytes a second of the 16 kHz mono 32 kbit/s mp3 ffmpeg writes, so a clip's length is its size
OVER = 576                   # bytes a clip's mp3 runs past its length at most: 4 frames of 144 (measured 0.072 to 0.124 s, 3.4 frames)
GUESS = 60                   # seconds a video the listing gives no length counts for in the estimate
LIST_TIMEOUT, PULL_TIMEOUT = 600, 300    # seconds the listing, and one video's read, may take before it is killed
FILE_BYTES = 1 << 20         # the most of a file of links read: 5000 links of 200 characters
NICE = ("nice", "-n", "19", "ionice", "-c", "3")     # the lowest CPU and disk priority, the owner's machine first
FORMAT = "ba/w"              # its sound alone where the site offers it, else the smallest file that has it
STREAM = ("--downloader", "m3u8,dash:ffmpeg", "--downloader-args", "ffmpeg_o:-movflags +frag_keyframe+empty_moov")   # HLS, DASH: piped, never in pieces
KINDS = ("json3", "vtt", "srt")    # caption files read, the first a page offers
CUE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")
WALL = re.compile(r"not a bot|captcha|rate-limited|HTTP Error 429|Too Many Requests|try again later", re.I)    # a bot check or rate limit, as yt-dlp says it
HEAD = re.compile(r"^\[[^\]\s]+\] [^:\s]+: ")    # yt-dlp's "[site] <id>: " before its words, which names the one video
TICK = 1.0                   # seconds at most a pull waiting its site's turn goes before it looks again for a stop or the wall
Book = transcribe.Book


class Pace:
    """One site's pulls in every room's run: at most `most` under way, each started `apart` seconds after the one before it."""

    def __init__(self, most: int, apart: float) -> None:
        self.most, self.apart, self.under, self.last, self.ready = most, apart, 0, float("-inf"), threading.Condition()

    def turn(self, off: Callable[[], bool]) -> bool:
        """Waits for a pull's turn: True once it may start, end() owed after it; False as soon as off() is (the run stopped
        or met the site's bot check), no turn taken."""
        with self.ready:
            while not off():
                if (wait := self.last + self.apart - time.monotonic()) <= 0 and self.under < self.most:
                    self.under, self.last = self.under + 1, time.monotonic()
                    return True
                self.ready.wait(min(wait, TICK) if wait > 0 else TICK)
            return False

    def end(self) -> None:
        with self.ready:
            self.under -= 1
            self.ready.notify_all()


YOUTUBE = Pace(2, 15.0)      # about 240 videos an hour: yt-dlp's wiki puts a signed-out reader's limit near 300 an hour,
                             # and its `-t sleep` waits 10 to 20 s between two videos
PACED = {"youtube": YOUTUBE, "youtu": YOUTUBE}      # by watch.site's label (youtube.com's, youtu.be's): one line for both


def low() -> tuple[list[str], dict[str, str]]:
    """NICE's words (nice alone where ionice is not on the PATH) and the clean environment watch runs yt-dlp in."""
    return ([*NICE] if shutil.which("ionice") else list(NICE[:3]), {k: os.environ.get(k, d) for k, d in (
        ("PATH", os.defpath), ("LANG", "C.UTF-8"), ("HOME", str(Path.home())))})


def run_quiet(argv: list[str], timeout: float, cwd: str | Path, stdin: Any = subprocess.DEVNULL) -> tuple[int, str, str]:
    """A program run as watch runs yt-dlp, under NICE: a clean environment, a process group of its own killed whole past
    `timeout`, in `cwd`, a folder of the caller's own; its exit code, what it printed and what it said."""
    nice, env = low()
    with subprocess.Popen([*nice, *argv], stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                          errors="replace", env=env, start_new_session=True, cwd=cwd) as p:
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            raise watch.Failed(words.WATCH_SLOW.format(seconds=timeout))
    return p.returncode, out, err


def entries(page: dict[str, Any]) -> list[dict[str, Any]]:
    """A flat listing's videos, in its order: a channel's tabs (a YouTube channel lists its videos, shorts and streams as
    playlists of their own) opened one level, each video once by its id, a link to it always there."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for e in page.get("entries") or []:
        if not isinstance(e, dict):
            continue
        for v in (e.get("entries") or []) if e.get("_type") == "playlist" else [e]:
            link = str(v.get("url") or v.get("webpage_url") or "") if isinstance(v, dict) else ""
            if not isinstance(v, dict) or not watch.is_link(link) or (key := str(v.get("id") or link)) in seen:
                continue
            seen.add(key)
            d = v.get("duration")
            out.append({"id": re.sub(r"[^A-Za-z0-9_-]", "", key)[:watch.SLUG] or str(len(out) + 1), "url": link,
                        "title": " ".join(str(v.get("title") or "").split())[:200],
                        "seconds": float(d) if isinstance(d, (int, float)) and d > 0 else None})
    return out


def listing(url: str, most: int = MOST, accounts: dict[str, Path] | None = None) -> dict[str, Any]:
    """The profile's videos by one `yt-dlp --flat-playlist -J`, nothing downloaded, signed in where `accounts` has the
    site's: {"ok", "name", "videos"} or {"ok": False, "error"} in words. An Instagram profile, which yt-dlp cannot list, is
    listed by its saved account (signin.instagram), else said so, marked `shut` for the daemon to name the ways past it (a
    room's browser add-on lists it signed in, from_file then); a link to one video is no profile, and says watch is its way."""
    if not (exe := shutil.which("yt-dlp")):
        return {"ok": False, "error": words.WATCH_NO_YTDLP}
    account = (accounts or {}).get(signin.site(url))
    if watch.INSTAGRAM.fullmatch((h := watch.urlsplit(url).hostname or "")) and not watch.POST.match(watch.urlsplit(url).path):
        return signin.instagram(url, account, most, until=LIST_TIMEOUT) if account else {
            "ok": False, "error": words.TRANSCRIPTS_INSTAGRAM.format(way=words.TRANSCRIPTS_INSTAGRAM_NO_BROWSER), "shut": True}
    with signin.signed(account) as (signed, private), tempfile.TemporaryDirectory(prefix=".transcripts-", dir=private) as here:
        try:
            code, out, err = run_quiet([exe, "--flat-playlist", "-J", "--no-warnings", *signed, "--playlist-end", str(max(1, most)), "--", url], LIST_TIMEOUT, here)
            page = json.loads(out) if not code else None
        except (watch.Failed, ValueError, OSError) as e:
            return {"ok": False, "error": words.TRANSCRIPTS_NOT_LISTED.format(why=str(e) or words.WATCH_NO_WHY)}
        if not isinstance(page, dict):
            return {"ok": False, "error": words.TRANSCRIPTS_NOT_LISTED.format(why=captions.said(err))}
        if page.get("_type") != "playlist":
            return {"ok": False, "error": words.TRANSCRIPTS_ONE_VIDEO}
        for tab in [e for e in page.get("entries") or [] if isinstance(e, dict) and str(e.get("ie_key") or "").endswith("Tab")
                    and watch.is_link(str(e.get("url") or ""))][:3]:     # a tab with no web address is never handed to yt-dlp
            with contextlib.suppress(watch.Failed, ValueError, OSError):    # a channel's tabs (its videos, its shorts) listed in turn
                code, out, _ = run_quiet([exe, "--flat-playlist", "-J", "--no-warnings", *signed, "--playlist-end", str(max(1, most)), "--", str(tab["url"])],
                                         LIST_TIMEOUT, here)
                if not code and isinstance(got := json.loads(out), dict):
                    tab.update(entries=got.get("entries") or [], _type="playlist")
    videos = entries(page)[:max(1, most)]
    if not videos:
        return {"ok": False, "error": words.TRANSCRIPTS_NONE}
    name = str(page.get("uploader_id") or page.get("title") or page.get("id") or "profile")
    return {"ok": True, "name": f"{watch.site(watch.urlsplit(url)) or h}-{re.sub(r'[^A-Za-z0-9_-]', '', name)[:watch.SLUG] or 'profile'}",
            "title": str(page.get("title") or name), "videos": videos}


def from_file(p: Path, most: int = MOST, at: nolink.Folder | None = None) -> dict[str, Any]:
    """A file of video links in the profile's order, one a line (the hands plug-in's reels action saves an Instagram profile's
    as hands-reels/instagram-<name>.txt), as listing's answer: each line that is a link, once, the first `most`; its run named
    for the file's stem, so the list of a profile its browser saved runs in the folder a listing of it would, and a second
    list of it takes only what is new. Its first FILE_BYTES alone are read: through `at`, its folder held, when given (the
    daemon's, a room's file: O_NOFOLLOW at its name, so one swapped for a link after the checks is read as none)."""
    with (at.open(p.name) if at is not None else p.open("rb")) as f:
        text = f.read(FILE_BYTES).decode(errors="replace")
    given = [x.strip() for x in text.splitlines() if watch.is_link(x)]
    if not given:
        return {"ok": False, "error": words.TRANSCRIPTS_FILE_NO_LINKS.format(name=p.name)}
    return {"ok": True, "name": re.sub(r"[^A-Za-z0-9_-]", "", p.stem)[:watch.SLUG] or "links", "videos": [
        {"id": watch.slug(x), "url": x, "title": "", "seconds": None} for x in dict.fromkeys(given)][:max(1, most)]}


def folder_for(root: Path, name: str) -> Path:
    """The profile's folder, 0700, made as watch.held makes one (a link in its way stops the run, in its words); the
    daemon's tool holds it open for the whole run (watch.held) and gives the run its /proc path."""
    with watch.held(root, name):
        return root / name


def engine(groq_key: Path, openai_key: Path, deepinfra_key: Path | None = None) -> tuple[str, str]:
    """The one pass's engine and its key, the cheapest whose key is there: DeepInfra's (Groq's model at under a third of
    its price), else Groq's, else OpenAI's; ("", "") with none."""
    for name, path in (("deepinfra", deepinfra_key), ("groq", groq_key), ("openai", openai_key)):
        if path and (secret := transcribe.key(path)):
            return name, secret
    return "", ""


def estimate(videos: list[dict[str, Any]], name: str) -> float:
    """What the run is told to cost on `name` for the lengths given: every video's sound heard at 1x (no captions, no speed-up),
    its mp3's OVER and the silence glued after it (pause's own bytes), GUESS seconds for one with no length, the engine's least
    seconds billed once, plus the speed check's one chunk heard at each of SPEEDS (at most a full chunk, the clip that filled
    it, every gap). Under what run pays only where a clip under that least is heard alone, since run pays the least on each request."""
    lengths = [v["seconds"] or GUESS for v in videos]
    glued = (OVER + len(pause())) / BYTES * len(lengths)    # each clip's mp3 past its length and the silence after it, in seconds
    seconds = sum(lengths) + glued
    check = min(seconds, CHUNK * SPEEDS[0] + max(lengths, default=0.0) + glued) * sum(1 / s for s in SPEEDS)
    return (seconds + transcribe.PASSES[name][3] + check) * transcribe.PASSES[name][2] if name else 0.0


def paced(videos: list[dict[str, Any]]) -> float:
    """The least seconds the pulls of `videos` take at their sites' pace (PACED): until the slowest site's last one starts."""
    n = Counter(PACED.get(watch.site(watch.urlsplit(v["url"]))) for v in videos)
    return max((p.apart * (c - 1) for p, c in n.items() if p), default=0.0)


def cues(text: str) -> list[tuple[float, float, str]]:
    """A WebVTT or SubRip file's cues as (start, end, words), its numbers, styles and tags left out."""
    out: list[tuple[float, float, str]] = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = block.strip().split("\n")
        at = next((i for i, x in enumerate(lines) if CUE.search(x)), None)
        if at is None:
            continue
        g = [int(x or 0) for x in CUE.search(lines[at]).groups()]    # type: ignore[union-attr]
        said = " ".join(re.sub(r"<[^>]+>", "", x).strip() for x in lines[at + 1:])
        if said := " ".join(said.split()):
            out.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, said))
    return out


def track(info: dict[str, Any]) -> tuple[str, str]:
    """The one caption track to read and its file type, ("", "") for none: captions.track's pick when the page offers
    json3 (YouTube's); else the page's language's uploaded track, then any uploaded one, then its auto-generated one, the
    first of KINDS it offers, never live chat."""
    have = {n: captions.offered(info.get(n)) for n in ("subtitles", "automatic_captions")}
    kind, key = captions.track({**info, **have})
    if key:
        return key, "json3"
    lang = captions.primary(str(info.get("language") or "en"))
    for name in ("subtitles", "automatic_captions"):
        keys = sorted((k for k in have[name] if k != "live_chat" and captions.KEY.fullmatch(k)), key=lambda k: captions.primary(k)[:2] != lang[:2])
        for k in keys if name == "subtitles" else keys[:1]:
            if ext := next((x for x in KINDS if x in have[name][k]), ""):
                return k, ext
    return "", ""


def read_captions(exe: str, info_file: Path, key: str, ext: str, signed: list[str] | None = None) -> list[tuple[float, float, str]]:
    """The one track saved by yt-dlp from the -J answer, read into cues and deleted: json3 by captions.lines' parser
    (its lines read back), the others by cues; `signed`, signin.signed's words, when the site is read signed in."""
    code, _, err = run_quiet([exe, "--load-info-json", str(info_file), *(signed or []), "--skip-download", "--no-warnings", "--write-subs",
                              "--write-auto-subs", "--sub-langs", key, "--sub-format", ext, "-o", str(info_file.with_suffix(""))], PULL_TIMEOUT,
                              info_file.parent)
    got = info_file.with_name(f"{info_file.stem}.{key}.{ext}")
    if not got.is_file() or got.is_symlink():
        raise watch.Failed(captions.said(err))
    if ext == "json3":
        return [(0.0, 0.0, x) for x in captions.lines(got)]
    try:
        return cues(got.read_text(encoding="utf-8", errors="replace"))
    finally:
        got.unlink(missing_ok=True)


def sound(exe: str, info_file: Path, signed: list[str] | None = None) -> bytes:
    """The video's sound alone as a 16 kHz mono 32 kbit/s mp3 in memory: yt-dlp writes the file to its standard output (HLS
    and DASH through ffmpeg, STREAM), ffmpeg reads it there and writes the mp3 to its own, both in a folder beside the info
    file made read-only first, so nothing of it is on the disk: a site yt-dlp would keep in pieces there fails in words."""
    if not (ff := shutil.which("ffmpeg")):
        raise watch.Failed(words.WATCH_NO_FFMPEG)
    nice, env = low()
    (here := info_file.parent / "sound").mkdir(mode=0o500)
    with subprocess.Popen([*nice, exe, "--load-info-json", str(info_file), *(signed or []), "-f", FORMAT, *STREAM, "-o", "-", "--no-part", "--no-warnings", "--quiet"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, start_new_session=True, cwd=here) as y, \
         subprocess.Popen([*nice, ff, "-v", "error", "-threads", "1", "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k",
                           "-write_xing", "0", "-id3v2_version", "0", "-f", "mp3", "pipe:1"], stdin=y.stdout, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env, start_new_session=True, cwd=here) as f:
        if y.stdout:
            y.stdout.close()                     # ffmpeg holds it now, so yt-dlp hears a pipe closed early
        try:
            out, said = f.communicate(timeout=PULL_TIMEOUT)
            _, why = y.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            for p in (y, f):
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)
            raise watch.Failed(words.WATCH_SLOW.format(seconds=PULL_TIMEOUT))
    if y.returncode or not out:                  # a pull cut short leaves part of the sound: never heard as the whole video
        raise watch.Failed(words.TRANSCRIPTS_PIECES if b"[Errno 13]" in why else captions.said(why.decode(errors="replace")) if why.strip()
                           else words.no_paths(said.decode(errors="replace").strip())[:160] or words.WATCH_NO_SOUND)
    return out


def silence(seconds: float, cwd: str | Path) -> bytes:
    """`seconds` of silence in the clips' own mp3 form, glued between two videos; ffmpeg run in `cwd`."""
    ff = shutil.which("ffmpeg") or "ffmpeg"
    p = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r=16000:cl=mono:d={seconds}", "-b:a", "32k", "-write_xing", "0",
                        "-id3v2_version", "0", "-f", "mp3", "pipe:1"], capture_output=True, timeout=60, cwd=cwd)
    return p.stdout


@functools.cache
def pause() -> bytes:
    """The GAP of silence run glues after each clip, made once by silence in a folder of its own: its own bytes (4,320 for
    1 s, 30 whole mp3 frames, 1.08 s) are what each chunk is counted by and the estimate takes, never GAP's seconds; b""
    where ffmpeg cannot make it, and then none is glued or counted."""
    with contextlib.suppress(OSError, subprocess.SubprocessError), tempfile.TemporaryDirectory(prefix=".transcripts-") as here:
        return silence(GAP, here)
    return b""


def faster(mp3: bytes, speed: float, cwd: str | Path) -> bytes:
    """A chunk played `speed` times as fast, pitch kept (ffmpeg's atempo), in memory; ffmpeg run in `cwd`."""
    if speed == 1:
        return mp3
    ff = shutil.which("ffmpeg") or "ffmpeg"
    p = subprocess.run([*NICE[:3], ff, "-v", "error", "-threads", "1", "-f", "mp3", "-i", "pipe:0", "-af", f"atempo={speed}", "-ac", "1",
                        "-ar", "16000", "-b:a", "32k", "-f", "mp3", "pipe:1"], input=mp3, capture_output=True, timeout=600, cwd=cwd)
    if p.returncode or not p.stdout:
        raise watch.Failed(words.no_paths(p.stderr.decode(errors="replace").strip())[-160:] or words.WATCH_NO_WHY)
    return p.stdout


def hear(name: str, secret: str, mp3: bytes, n: int) -> list[dict[str, Any]]:
    """One chunk to the one engine, verbose_json in English as transcribe.post asks, sent from memory through
    transcribe.send (its tries and its words): its segments less the near-silence ones (transcribe.kept)."""
    url, model = transcribe.PASSES[name][0], transcribe.PASSES[name][1]
    edge = uuid.uuid4().hex
    head = "".join(f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                   for k, v in (("model", model), ("response_format", "verbose_json"), ("language", "en")))
    body = (f'{head}--{edge}\r\nContent-Disposition: form-data; name="file"; filename="chunk-{n:04d}.mp3"\r\n'
            "Content-Type: audio/mpeg\r\n\r\n").encode() + mp3 + f"\r\n--{edge}--\r\n".encode()
    return transcribe.kept(transcribe.send(url, model, secret, edge, body, 600), 0.0)


def agree(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> float:
    """The share of words two readings of one chunk have in common, compared as transcribe compares its passes."""
    x, y = ([n for s in r for _, n in transcribe.tokens(str(s.get("text") or ""))] for r in (a, b))
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x or y else 1.0


def place(segs: list[dict[str, Any]], pieces: list[tuple[str, float, float]], speed: float) -> dict[str, list[tuple[float, float, str]]]:
    """A chunk's lines, each to the video whose span holds its middle (times as heard, times `speed` to the chunk's own),
    in that video's own time; a line in a gap goes to none."""
    out: dict[str, list[tuple[float, float, str]]] = {}
    for s in segs:
        a, b = float(s["start"]) * speed, float(s["end"]) * speed
        mid, said = (a + b) / 2, " ".join(str(s.get("text") or "").split())
        if said and (hit := next(((vid, lo, hi) for vid, lo, hi in pieces if lo <= mid < hi), None)):
            vid, lo, hi = hit
            out.setdefault(vid, []).append((max(0.0, a - lo), max(0.0, min(hi, b) - lo), said))
    return out


def text_of(lines: list[tuple[float, float, str]]) -> str:
    return "\n".join(f"[{transcribe.hhmmss(a)} -> {transcribe.hhmmss(b)}] {t}" if b else t for a, b, t in lines)


def write_video(folder: Path, v: dict[str, Any], source: str, lines: list[tuple[float, float, str]]) -> Path:
    """One video's file, <id>.txt: its head (its title, its link, its length and where the words came from), then its lines."""
    head = words.TRANSCRIPTS_HEAD.format(title=v["title"] or v["id"], url=v["url"], seconds=round(v["seconds"] or 0), source=source)
    return write_private(folder / f"{v['id']}.txt", f"{head}\n{text_of(lines) or words.NO_WORDS}\n")


def run(url: str, videos: list[dict[str, Any]], folder: Path, groq_key: Path, openai_key: Path, book: Book,
        stop: threading.Event | None = None, line: float = float("inf"), accounts: dict[str, Path] | None = None,
        deepinfra_key: Path | None = None) -> dict[str, Any]:
    """The background run, blocking: each video not done before read PULLS at once (captions, else its sound), a paced
    site's in its turn (PACED), a site in `accounts` read signed in, in the account's turn instead (signin.take), the sound
    glued as it comes and each full chunk heard beside the pulls, the first of several at 1x, then faster (the check), each
    video's file written as its words are in, then the one file of them all. Once `stop` is set (the daemon stopping) no
    video is pulled and no chunk heard, each counted failed, so the run ends with the pulls under way; once a site answers
    with its bot check (WALL; signed in, signin.WALL), no pull starts, each video not read left for a later run, and what
    was pulled is still heard. Each request's dollars are held against `line` (the gate it was let through) before it is
    sent: once one would pass it, no more is heard. Returns the counts, the speed heard at, the check's words, the
    dollars, each video that failed with why, and the videos left at the bot check with its words."""
    exe, (name, secret) = shutil.which("yt-dlp"), engine(groq_key, openai_key, deepinfra_key)
    if not exe:
        return {"ok": False, "error": words.WATCH_NO_YTDLP}
    todo = [v for v in videos if own_text(folder, f"{v['id']}.txt") is None]     # a link at its name is no file of it
    done: dict[str, Any] = {"captions": 0, "heard": 0, "failed": [], "left": 0}
    lock, usd = threading.Lock(), [0.0]
    state: dict[str, Any] = {"speed": 1.0, "check": "", "over": False, "wall": ""}
    chunk, stop = list[tuple[dict[str, Any], bytes]](), stop or threading.Event()

    def held(seconds: float) -> float:
        """The dollars a request of `seconds` books, held against `line` before it is sent; 0.0 once one would pass it."""
        cost = max(seconds, transcribe.PASSES[name][3]) * transcribe.PASSES[name][2]
        with lock:
            state["over"] = state["over"] or usd[0] + cost > line
            usd[0] += 0.0 if state["over"] else cost
            return 0.0 if state["over"] else cost

    def pay(cost: float, note: str) -> None:             # its dollars were held before the request
        book(f"{name}/{transcribe.PASSES[name][1]}", cost, note)

    def off() -> bool:                                   # a turn waited for gives way to a stop or the wall
        return stop.is_set() or bool(state["wall"])

    def one(v: dict[str, Any], tmp: Path) -> tuple[dict[str, Any], str, Any]:
        site = signin.site(v["url"])
        account = (accounts or {}).get(site)             # signed in: the account's turn, one read of the site at a time
        pace = None if account else PACED.get(watch.site(watch.urlsplit(v["url"])))     # else a paced site's, in every room's run
        turned = signin.take(site, off) if account else pace is not None and pace.turn(off)
        try:
            if stop.is_set():
                return v, "failed", words.TRANSCRIPTS_STOPPED
            return (v, "left", state["wall"]) if state["wall"] else pulled(v, tmp, account)    # past the bot check: never pulled
        finally:
            if turned and account:
                signin.give(site)
            elif turned and pace:
                pace.end()

    def pulled(v: dict[str, Any], tmp: Path, account: Path | None) -> tuple[dict[str, Any], str, Any]:
        wall = signin.WALL if account else WALL          # signed in, the account's sign-in check is a wall too
        PULLING.acquire()                                # one of PULLS reads across every room's run, held to its end
        try:
            if stop.is_set() or state["wall"]:           # stopped or walled while it waited for a read: never pulled
                return (v, "failed", words.TRANSCRIPTS_STOPPED) if stop.is_set() else (v, "left", state["wall"])
            with signin.signed(account) as (signed, private), tempfile.TemporaryDirectory(dir=private or tmp) as here:   # its own, gone after
                code, out, err = run_quiet([exe, "-J", "--no-playlist", "--no-warnings", *signed, "--", v["url"]], PULL_TIMEOUT, here)
                if code or not out.strip().startswith("{"):
                    raise watch.Failed(captions.said(err))
                info = json.loads(out)
                v["seconds"] = v["seconds"] or (float(info["duration"]) if isinstance(info.get("duration"), (int, float)) else None)
                v["title"] = v["title"] or " ".join(str(info.get("title") or "").split())[:200]
                write_private(info_file := Path(here) / "info.json", out)
                key, ext = track(info)
                if key:
                    try:
                        if got := read_captions(exe, info_file, key, ext, signed):
                            return v, "captions", got
                    except (watch.Failed, OSError) as e:
                        if wall.search(str(e)):          # its captions refused at the bot check: never paid for as sound
                            raise
                if not name:
                    raise watch.Failed(words.NO_SPEECH_KEY)
                return v, "sound", sound(exe, info_file, signed)
        except (watch.Failed, ValueError, OSError, subprocess.SubprocessError) as e:
            why = words.no_paths(str(e))[:200] or words.WATCH_NO_WHY
            if not wall.search(why):
                return v, "failed", why
            with lock:                                   # the first bot check stops the run: no pull starts after it
                state["wall"] = state["wall"] or HEAD.sub("", why) + (words.TRANSCRIPTS_WALLED if account else "")
            return v, "left", why
        finally:
            PULLING.release()

    def heard(mine: list[tuple[dict[str, Any], bytes]], n: int, check: bool) -> None:
        pieces, glued, at, used, cost = [], b"", 0.0, 1.0 if check else float(state["speed"]), 0.0    # the check's chunk filed at 1x
        if stop.is_set():
            with lock:
                done["failed"] += [(v, words.TRANSCRIPTS_STOPPED) for v, _ in mine]
            return
        try:
            gap = pause()                                # the bytes each chunk was counted by; made once, a run all captions needs no ffmpeg
            for v, mp3 in mine:
                pieces.append((v["id"], at, at + len(mp3) / BYTES))
                glued += mp3 + gap
                at += (len(mp3) + len(gap)) / BYTES
            if not (cost := held(at / used)):            # past the line the run was let through: this chunk and the rest unheard
                with lock:
                    done["failed"] += [(v, words.TRANSCRIPTS_AT_LINE) for v, _ in mine]
                return
            segs = hear(name, secret, faster(glued, used, tmp), n)
            pay(cost, words.TRANSCRIPTS_PAID.format(n=n, speed=f"{used:g}"))
        except (watch.Failed, transcribe.Failed, OSError, subprocess.SubprocessError) as e:
            with lock:
                usd[0] -= cost                           # a chunk not heard books nothing
                done["failed"] += [(v, words.TRANSCRIPTS_NOT_HEARD.format(why=words.no_paths(str(e))[:160])) for v, _ in mine]
            return
        got = place(segs, pieces, used)
        for v, _ in mine:
            write_video(folder, v, words.TRANSCRIPTS_HEARD.format(speed=f"{used:g}"), got.get(v["id"], []))
        with lock:
            done["heard"] += len(mine)
        said: list[str] = []
        for speed in SPEEDS if check else ():           # the check, once the paid 1x reading is filed: the chunk again, fastest first
            try:
                share = 0.0
                if not (cost := held(at / speed)):
                    raise watch.Failed(words.TRANSCRIPTS_AT_LINE)
                fast = hear(name, secret, faster(glued, speed, tmp), n)
                pay(cost, words.TRANSCRIPTS_PAID.format(n=n, speed=f"{speed:g}"))
                share = agree(segs, fast)
                said.append(words.TRANSCRIPTS_CHECK.format(share=round(share * 100), speed=f"{speed:g}"))
            except (watch.Failed, transcribe.Failed, OSError, subprocess.SubprocessError) as e:     # a slower speed is tried next
                with lock:
                    usd[0] -= cost                       # a check not heard books nothing
                said.append(words.TRANSCRIPTS_CHECK_FAILED.format(speed=f"{speed:g}", why=words.no_paths(str(e))[:160]))
            state.update(speed=speed if share >= HOLD else 1.0, check=words.TRANSCRIPTS_CHECK_THEN.join(said))
            if share >= HOLD or state["over"]:           # kept, or past the line, where no slower check is heard either
                break

    with tempfile.TemporaryDirectory(prefix=".transcripts-") as t, ThreadPoolExecutor(max_workers=PULLS) as pool, \
         ThreadPoolExecutor(max_workers=transcribe.PARALLEL // 2) as ears:
        tmp, n, waits = Path(t), 0, list[Any]()

        def close() -> None:                             # the open chunk heard
            nonlocal n
            n, mine = n + 1, chunk[:]
            chunk.clear()
            if n == 1:                                   # more than one chunk is coming: the check runs on this one, first
                heard(mine, n, True)
            else:
                waits.append(ears.submit(heard, mine, n, False))
        for v, how, got in pool.map(lambda v: one(v, tmp), todo):
            if how == "captions":
                write_video(folder, v, words.TRANSCRIPTS_CAPTIONS, got)
                done["captions"] += 1
            elif how == "left":                          # at the bot check: no file, so a later run pulls it
                done["left"] += 1
            elif how == "failed" or len(got) + len(pause()) > CARRY:     # a clip one request cannot carry fails alone, never glued
                done["failed"].append((v, got if how == "failed" else words.TRANSCRIPTS_TOO_BIG.format(mb=f"{(CARRY - len(pause())) / 1e6:.2f}")))
            else:
                if chunk and sum(len(m) + len(pause()) for _, m in chunk) + len(got) + len(pause()) > CARRY:
                    close()                              # heard without it, so one long clip never takes its neighbours down
                chunk.append((v, got))
            if how == "sound" and sum(len(m) for _, m in chunk) >= CHUNK * SPEEDS[0] * BYTES:
                close()
        if chunk:
            waits.append(ears.submit(heard, chunk[:], n + 1, False))
        for w in waits:
            w.result()
    combined = all_file(folder, url, videos)
    return {"ok": True, "folder": str(folder), "all": str(combined), "videos": len(videos), "before": len(videos) - len(todo),
            "captions": done["captions"], "heard": done["heard"], "failed": [(v["url"], why) for v, why in done["failed"]],
            "speed": state["speed"], "check": state["check"], "usd": round(usd[0], 4), "engine": name, "left": done["left"],
            "wall": state["wall"]}


def most_failed(failed: list[tuple[str, str]]) -> tuple[str, int]:
    """The reason the most videos failed for and how many, each read without yt-dlp's "[site] <id>: " (HEAD); of a tie the
    first met; ("", 0) for none."""
    said = Counter(HEAD.sub("", why) for _, why in failed)
    return said.most_common(1)[0] if said else ("", 0)


def own_text(folder: Path, name: str) -> str | None:
    """A file of the run's held folder read at its own name and never through a link there (O_NOFOLLOW at the name, a plain
    file only): None when the name is none, a link or no plain file. The folder is the room's, which its shell writes."""
    try:
        fd = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        return f.read().decode(errors="replace") if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else None


def all_file(folder: Path, url: str, videos: list[dict[str, Any]]) -> Path:
    """The one file of them all: its head (the profile's link, how many of its videos have words), then each video's file
    whole in the listing's order, a blank line between two; a video with no file is left out and counted."""
    parts = [t.strip() for v in videos if (t := own_text(folder, f"{v['id']}.txt")) is not None]
    head = words.TRANSCRIPTS_ALL_HEAD.format(url=url, n=len(parts), of=len(videos))
    return write_private(folder / ALL, head + "\n\n" + "\n\n".join(parts) + "\n")
