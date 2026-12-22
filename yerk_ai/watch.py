"""The watch tool: a video in a post (an Instagram reel or post, a TikTok, an X post, a YouTube link, any page yt-dlp knows)
pulled from its link into the calling room's work folder under videos/<slug>/, with still frames spread evenly through it
and its sound transcribed, so a room answers off the video and not off the caption, the cover picture and the comments a
page gives. It is a tool on Yerk's own MCP server because the daemon has the network and a room's shell has none. yt-dlp is
the program on the daemon's PATH, never imported (Yerk's venv does not carry it), run in a clean environment in a process
group of its own, one download at a time across rooms, and killed with its group past WATCH_TIMEOUT. ffprobe reads the
length and the streams, ffmpeg takes the frames, and the transcript is the page's own captions when it has them, read
free before the download (captions.py), else transcribe.run's, on its keys, its US$1 gate and its spend rows. A post
already pulled is never pulled or transcribed again: its folder keeps the video, the transcript beside it and the link it
came from, so another post whose slug is the same gets a folder of its own. A video file sent to a room (`path`), which a
room's Read cannot open, is watched where it is (run_file): nothing pulled, the same frames under videos/, the transcript
beside it as transcribe writes one. A Discord message's link (`message`) is watched from the video attached to it, which
the daemon's bot saves to the room's inbox as a file sent to it (the adapter's pull), then run_file. An Instagram post
shut to a logged-out reader, as yt-dlp is (an account that limits who sees it, an age check, a login-only post: "Instagram
sent an empty media response"), comes back marked `shut`, and the daemon names the way: a room's own browser add-on reads
it signed in and saves its video in the room's work folder (the hands plug-in's video action), then run_file on that path.
With `see` (motion.read as the daemon binds it, where the owner's switch is on), a video with a picture is also read for
what moves in it, picture and sound together, its transcript attached: the result's `motion` and `motion_file`, beside
the video, and its note when there is no read; without it the result is as it was, with neither key.
"""
from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import SplitResult, parse_qs, urlsplit

from . import captions, motion, nolink, transcribe, words

FOLDER = "videos"            # under a room's work folder: a folder a post
WATCH_TIMEOUT = 300          # seconds one download may take before yt-dlp is killed with its process group
FRAME_TIMEOUT = 60           # seconds one frame, or the probe, may take
FRAMES, MOST = 6, 12         # the frames a call takes unless asked, and the most it takes
SLUG = 48                    # the most characters of a post's own id its folder's name keeps
CAP = "300M"                 # yt-dlp's --max-filesize: a video past it is skipped, nothing saved
FORMAT = "bv*[height<=720]+ba/b[height<=720]/b"    # the best picture at 720 lines or under with the best sound, else one file
SOURCE = "url.txt"           # the link a folder's post was pulled from
SCRATCH = ".watch-"          # a call's own folder in the room's own folder: yt-dlp and ffmpeg write there, never in the post's
MOST_BYTES = 300 << 20       # CAP in bytes: a video attached to a Discord message past it is not saved
DISCORD = re.compile(r"https://(?:(?:www|ptb|canary)\.)?discord(?:app)?\.com/channels/(?:\d+|@me)/(\d+)/(\d+)/?")
INSTAGRAM = re.compile(r"(?:(?:www|m)\.)?instagram\.com|instagr\.am", re.I)    # a host and a path (a post, a reel or a tv link,
POST = re.compile(r"/(?:[A-Za-z0-9._]{1,30}/)?(?:p|reels?|tv)/[A-Za-z0-9_-]{5,80}(?:/|$)")   # never a story) hands' video reads
SHUT = re.compile(r"empty media response|login required|registered users|locked behind the login|redirected to the login page|"
                  r"restricted video", re.I)    # yt-dlp's words for a post shut to it (its story reader's own are no post's)
BROWSER = re.compile(r"^mcp__([A-Za-z0-9_-]+?)__browser$")    # an add-on's browser tool as a room's allow names it (hands')
KINDS = (".mp4", ".mov", ".m4v", ".mkv", ".avi", ".3gp", ".mpg", ".mpeg", ".wmv")    # a video file as a phone or a camera saves it
ONE = threading.Lock()       # one download at a time across rooms; a caller waits its turn, never fails for it
GUARD = threading.Lock()     # held while a call picks its folder
POSTS: dict[Path, threading.Lock] = {}     # one call at a time a post, so two at once never pay twice for its transcript
Hear = Callable[[Path, nolink.Folder], dict[str, Any]]    # transcribe.run on the video in its held folder, as the daemon calls it


class Failed(Exception):
    """A step that stops the call, in words a room can say."""


class Shut(Failed):
    """An Instagram post yt-dlp could not read logged out, in its first sentence: the daemon says the way past it."""


def shut(url: str, why: str) -> bool:
    """An Instagram post, reel or tv link, as the hands plug-in's video action takes one, whose yt-dlp words say a login, a
    follow, an age check or an empty media response: shut to a logged-out reader, so a signed-in browser is the one way to
    it. A story's link is never one (that action refuses it). `url` is one is_link took, so it parses."""
    u = urlsplit(url.strip())
    return bool(INSTAGRAM.fullmatch(u.hostname or "") and POST.match(u.path) and SHUT.search(why))


def browses(conf: dict[str, Any]) -> bool:
    """Whether a room has an add-on's browser tool, one its allow names whose server is in its mcp tables: the hands
    plug-in's, whose video action reads an Instagram post signed in."""
    servers = dict(conf.get("mcp") or {})
    return any((m := BROWSER.match(str(t))) is not None and m.group(1) in servers for t in conf.get("allow") or [])


def is_link(url: str) -> bool:
    """An http or https address with a host."""
    try:
        u = urlsplit(url.strip())
        return u.scheme in ("http", "https") and bool(u.hostname)
    except ValueError:
        return False


def message(url: str) -> tuple[int, int] | None:
    """A Discord message's link (discord.com/channels/SERVER/CHANNEL/MESSAGE, as Copy Message Link gives it): its channel's
    id and its own, else None. The server is not read from it: the bot reads the channel's own (the adapter's pull)."""
    return (int(m[1]), int(m[2])) if (m := DISCORD.fullmatch(url.strip())) else None


def is_video(name: str, kind: str = "") -> bool:
    """A video file by its name or its type, never one transcribe takes for a recording (a .webm can be either)."""
    return (Path(name).suffix.lower() in KINDS or kind.startswith("video/")) and not transcribe.is_audio(name, kind)


def site(u: SplitResult) -> str:
    """The host's second-level label: instagram, tiktok, x, youtube."""
    labels = (u.hostname or "").split(".")
    return re.sub(r"[^A-Za-z0-9_-]", "", labels[-2] if len(labels) > 1 else labels[0])


def slug(url: str) -> str:
    """A post's folder name: its site, a hyphen, then the link's last non-empty path segment (a `v` in its query over that,
    a watch link's video) kept to letters, digits, _ and -, at most SLUG long; with none, 10 hex of the link's sha1."""
    u = urlsplit(url)
    last = parse_qs(u.query).get("v", [""])[0] or next((s for s in reversed(u.path.split("/")) if s), "")
    return f"{site(u)}-{re.sub(r'[^A-Za-z0-9_-]', '', last)[:SLUG] or hashlib.sha1(url.encode()).hexdigest()[:10]}"


def post(url: str) -> str:
    """What makes two links one post: the site, the path and a `v`; a share's tracking query is not."""
    u = urlsplit(url.strip())
    return f"{site(u)}{u.path.rstrip('/')}?{parse_qs(u.query).get('v', [''])[0]}"


def held(root: Path, name: str, home: Path | None = None) -> nolink.Folder:
    """root/name made 0700 and held open (nolink) from `home`, the room's own folder `root` is below (else from root's own
    folder), part by part with O_NOFOLLOW: every use after acts in the folder opened, whatever its name points at later. A
    link on the way stops the call in words (WATCH_LINKED, naming the part a link is at)."""
    base, parts = (home, root.relative_to(home).parts) if home else (root.parent, (root.name,))
    try:
        return nolink.Folder(base, *parts, name, mode=0o700)
    except nolink.Linked:
        raise Failed(words.WATCH_LINKED.format(name=next((p.name for p in (root, root / name) if p.is_symlink()), name))) from None


def regular(folder: nolink.Folder, name: str) -> bool:
    try:
        return stat.S_ISREG(os.stat(name, dir_fd=folder.fd, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return False


def folder_for(root: Path, url: str, home: Path | None = None) -> nolink.Folder:
    """The post's folder, made 0700, holding its link and held open from the room's own folder (held): slug(url), or that
    with 10 hex of the link's sha1 after it when another post's link is there already. A room's shell writes in its work
    folder and the daemon reads and writes as the owner, so a link in it is never followed: a linked folder stops the call,
    a link inside the folder is removed, and the folder swapped for a link after this leaves every write in the one held."""
    d = held(root, slug(url), home)
    try:
        if regular(d, SOURCE) and post(d.read(SOURCE)) != post(url):
            d.close()
            d = held(root, f"{d.real.name}-{hashlib.sha1(url.encode()).hexdigest()[:10]}", home)
        for x in os.listdir(d.fd):
            if stat.S_ISLNK(os.stat(x, dir_fd=d.fd, follow_symlinks=False).st_mode):
                os.unlink(x, dir_fd=d.fd)
        if not regular(d, SOURCE):
            d.write(SOURCE, url + "\n")
    except BaseException:
        d.close()
        raise
    return d


def saved(folder: Path) -> Path | None:
    """The newest video.EXT in the folder: one dot, so never its transcript, a part file or a stream yt-dlp merges."""
    got = [p for p in folder.glob("video.*") if p.name.count(".") == 1 and p.suffix not in (".part", ".ytdl") and p.is_file()
           and not p.is_symlink()]
    return max(got, key=lambda p: p.stat().st_mtime, default=None)


def last(text: str) -> str:
    return next((x.strip() for x in reversed(text.splitlines()) if x.strip()), "")


def pull(exe: str, url: str, folder: Path) -> tuple[Path, float]:
    """One yt-dlp run into `folder`: the file it saved and the seconds it took, else Failed. Popen and not subprocess.run,
    since run kills only yt-dlp at its timeout, never the ffmpeg it started to join the picture and the sound."""
    argv = [exe, "--no-playlist", "--no-warnings", "--no-progress", "--restrict-filenames", "--max-filesize", CAP, "-f", FORMAT,
            "--merge-output-format", "mp4", "-o", str(folder / "video.%(ext)s"), "--print", "after_move:filepath", "--no-simulate", url]
    env = {"PATH": os.environ.get("PATH", os.defpath), "LANG": os.environ.get("LANG", "C.UTF-8"), "HOME": os.environ.get("HOME", str(Path.home()))}
    t0 = time.monotonic()
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                          start_new_session=True) as p:
        try:
            out, err = p.communicate(timeout=WATCH_TIMEOUT)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)          # the whole group: yt-dlp and the ffmpeg it runs
            p.wait()
            raise Failed(words.WATCH_TIMED_OUT.format(seconds=WATCH_TIMEOUT))
    said = Path(last(out) or ".")                         # the path --print gave, else the newest video.* there
    got = said if said.parent == folder and said.is_file() and not said.is_symlink() else saved(folder)
    if p.returncode or got is None:
        why = re.split(r"\s+Use --|; please report this issue", last(err).removeprefix("ERROR: "), maxsplit=1)[0]   # its advice
        if why and shut(url, why):                        # its first sentence: the rest is advice on cookies flags
            raise Shut(words.no_paths(re.split(r"(?<=[a-z])\.\s", why, maxsplit=1)[0].rstrip("."))[:300])
        raise Failed(words.WATCH_FAILED.format(why=words.no_paths(why)[:300]) if why else words.WATCH_NOTHING)    # on its flags
    return got, time.monotonic() - t0


def probe(video: Path) -> tuple[float, bool, bool]:
    """The video's length in seconds, one decimal, and whether it has a sound stream and a picture stream, by ffprobe."""
    if not (exe := shutil.which("ffprobe")):
        raise Failed(words.WATCH_NO_FFMPEG)
    try:
        with nolink.reading(video) as src:            # O_NOFOLLOW at its name in the held folder, ffprobe given its fd
            p = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(src)],
                               capture_output=True, text=True, timeout=FRAME_TIMEOUT, pass_fds=nolink.fds(src))
        data = json.loads(p.stdout)
        kinds = {str(s.get("codec_type")) for s in data.get("streams") or []}
        return round(float(data["format"]["duration"]), 1), "audio" in kinds, "video" in kinds
    except subprocess.TimeoutExpired:
        why = words.WATCH_SLOW.format(seconds=FRAME_TIMEOUT)
    except (ValueError, KeyError, TypeError, AttributeError):
        why = words.no_paths(last(p.stderr))[:160] or words.WATCH_NO_WHY
    raise Failed(words.WATCH_NOT_READ.format(name=video.name, why=why))


def stills(video: Path, seconds: float, n: int, at: nolink.Folder, tmp: nolink.Folder) -> tuple[list[dict[str, str]], str]:
    """`n` still pictures spread evenly through the video, at seconds * (i + 0.5) / n, in the held folder `at`, the ones an
    earlier call left there removed first: each a JPEG at most 1280 wide, named by its number and its time, cut by ffmpeg
    into the run's own folder `tmp` and made new in `at` through the two fds (nolink: a link at its name replaced, never
    written through); and the note for any that did not come. The video is read through its open file, never its name."""
    if not (exe := shutil.which("ffmpeg")):
        raise Failed(words.WATCH_NO_FFMPEG)
    for old in fnmatch.filter(os.listdir(at.fd), "frame-*.jpg"):
        os.unlink(old, dir_fd=at.fd)
    out, why = [], ""
    with nolink.reading(video) as src:                # O_NOFOLLOW at its name in the held folder, ffmpeg given its fd
        for i in range(n):
            t = seconds * (i + 0.5) / n
            name = f"frame-{i + 1:02d}-{int(t) // 60:02d}m{int(t) % 60:02d}s.jpg"
            try:
                p = subprocess.run([exe, "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1", "-vf",
                                    "scale='min(1280,iw)':-2", "-q:v", "4", str(tmp.real / name)], capture_output=True, text=True,
                                   timeout=FRAME_TIMEOUT, pass_fds=nolink.fds(src))
                said = last(p.stderr)
            except subprocess.TimeoutExpired:
                said = words.WATCH_SLOW.format(seconds=FRAME_TIMEOUT)
            if regular(tmp, name):
                out.append({"at": f"{int(t) // 60}m{int(t) % 60:02d}s", "file": str(at.path / at.take(tmp, name))})
            else:
                why = words.no_paths(said)[:160] or words.WATCH_NO_WHY
    return out, words.WATCH_FRAMES_LOST.format(got=len(out), of=n, why=why) if why else ""


def heard(video: Path, hear: Hear, at: nolink.Folder) -> tuple[str, str, str]:
    """The transcript's text as a result carries it (at most transcribe.RESULT_CHARS, cut at a line), its file, and the
    note when there is none: the file beside the video in its held folder `at` when it is there, else transcribe.run's,
    which writes it there; read O_NOFOLLOW through the folder's fd, so a link put at its name is never read through."""
    name = f"{video.stem}.transcript.txt"
    if not regular(at, name):
        r = hear(video, at)
        if not r.get("ok"):
            return "", "", words.WATCH_NO_TRANSCRIPT.format(why=r.get("error") or words.WATCH_NO_WHY)
    try:
        text = at.read(name).strip()
    except OSError as e:                              # a link put at its name (Linked), or no file there after all
        return "", "", words.WATCH_NO_TRANSCRIPT.format(why=nolink.UNREAD if isinstance(e, nolink.Linked) else words.WATCH_NO_WHY)
    kept = at.path / name
    if len(text) > transcribe.RESULT_CHARS:
        cut = text.rfind("\n", 0, transcribe.RESULT_CHARS)
        text = text[:cut if cut > 0 else transcribe.RESULT_CHARS] + "\n" + words.MORE_IN_FILE
    return text, str(kept), ""


def captioned(exe: str, url: str, video: Path, tmp: Path) -> tuple[dict[str, Any], str]:
    """The captions step, before the download and outside ONE: the page's facts by captions.probe, and its one caption
    track written as the transcript beside `video`, so heard() reads it and nothing is paid; and the words for the note,
    what came or why none did. The -J answer and the track yt-dlp saves are in the run's own folder `tmp`, never the
    post's. A missing track or a step that fails never stops the call."""
    info: dict[str, Any] = {}
    try:
        info = captions.probe(exe, url, tmp)
        kind, key = captions.track(info)
        if not kind or not key or not (said := captions.lines(captions.pull(exe, tmp / captions.INFO, key, tmp))):
            return info, words.WATCH_NO_CAPTIONS
        captions.write(video, said, info, kind)
        return info, words.WATCH_FROM_CAPTIONS if kind == "manual" else words.WATCH_FROM_AUTO_CAPTIONS
    except Failed as e:
        return info, words.WATCH_CAPTIONS_FAILED.format(why=e)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return info, words.WATCH_CAPTIONS_FAILED.format(why=getattr(e, "strerror", None) or words.WATCH_NO_WHY)
    finally:
        (tmp / captions.INFO).unlink(missing_ok=True)


def run(url: str, frames: int, root: Path, hear: Hear, home: Path | None = None,
        see: motion.See | None = None) -> tuple[dict[str, Any], float]:
    """The tool's whole call, blocking (the daemon runs it off the loop): {"ok": False, "error"} on any stop, else the
    video, its length, its frames, its transcript, where that came from and whether it was pulled before; and the seconds
    its download took. With no transcript beside the video, the page's captions are tried first, and a download that
    fails with a transcript there returns the transcript alone, its note saying why there is no video. An Instagram post
    shut to a logged-out reader is {"ok": False, "error": yt-dlp's first sentence, "shut": True}, for the daemon's words.
    The post's folder held from `home`, the room's own folder (folder_for), for the whole call: yt-dlp and ffmpeg write in a
    folder of the call's own made in `home` (SCRATCH, which no shell of the room writes), each output then made new in the
    post's folder through the two fds; ffprobe and the transcript are given its /proc path, and the answer names the real one."""
    holds: list[nolink.Folder] = []
    try:
        r, took = pulled(url, frames, root, hear, home, holds, see)
        return (holds[0].named(r) if holds else r), took
    finally:
        for d in holds:
            d.close()


def pulled(url: str, frames: int, root: Path, hear: Hear, home: Path | None, holds: list[nolink.Folder],
           see: motion.See | None = None) -> tuple[dict[str, Any], float]:
    url, n, took, said = url.strip(), max(1, min(MOST, int(frames))), 0.0, ""
    info: dict[str, Any] = {}
    try:
        with GUARD:
            holds.append(d := folder_for(root, url, home))
            mine = POSTS.setdefault(d.real, threading.Lock())
        with mine, nolink.scratch(home or root.parent, SCRATCH) as t:      # the tools write there; each output then made new in d
            folder, kept = d.proc(), "video.transcript.txt"            # each name's kind read through the fd, never a link's
            if not regular(d, kept) and (exe := shutil.which("yt-dlp")):
                info, said = captioned(exe, url, saved(folder) or folder / "video.mp4", t.real)
            with ONE:
                reused = (video := saved(folder)) is not None
                if video is None:
                    if not (exe := shutil.which("yt-dlp")):
                        return {"ok": False, "error": words.WATCH_NO_YTDLP}, took
                    try:
                        got, took = pull(exe, url, t.real)
                        video = folder / d.take(t, got.name)
                    except Failed as e:
                        if not regular(d, kept):
                            raise
                        text, file, _ = heard(folder / "video.mp4", hear, d)     # the file is there, so nothing is paid
                        return {"ok": True, "slug": d.real.name, "folder": str(folder), "title": str(info.get("title") or ""),
                                "video": "", "seconds": round(info.get("duration") or 0.0, 1), "frames": [], "transcript": text,
                                "transcript_file": file, "source": captions.source(text), "reused": False,
                                "note": "; ".join(x for x in (str(e), said) if x)}, took
            seconds, sound, picture = probe(video)
            shots, lost = stills(video, seconds, n, d, t) if picture else ([], words.WATCH_NO_PICTURE)
            text, file, why = heard(video, hear, d) if sound or regular(d, kept) else ("", "", words.WATCH_NO_SOUND)
            moved, unseen = see(video, seconds, text, d, t) if see and picture else ({}, "")      # after the transcript: it goes with it
    except Shut as e:
        return {"ok": False, "error": str(e), "shut": True}, took
    except Failed as e:
        return {"ok": False, "error": str(e)}, took
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": words.WATCH_BROKE.format(why=getattr(e, "strerror", None) or words.WATCH_NO_WHY)}, took
    return {"ok": True, "slug": d.real.name, "folder": str(folder), "title": str(info.get("title") or ""), "video": str(video),
            "seconds": seconds, "frames": shots, "transcript": text, "transcript_file": file, "source": captions.source(text),
            "reused": reused, "note": "; ".join(x for x in (lost, said if text else "", why, unseen) if x), **moved}, took


def run_file(video: Path, frames: int, root: Path, hear: Hear, home: Path | None = None,
             at: nolink.Folder | None = None, see: motion.See | None = None) -> tuple[dict[str, Any], float]:
    """The tool's call on a video file in the room's own folders (`path`, checked by the daemon), blocking, in run's shape:
    nothing pulled, so no captions and no seconds of download; its frames in a folder of their own under `root`, file-<its
    name>-<10 hex of its path's sha1>, so two files of one name never share one, held from `home` as in folder_for (a link
    there stops the call; ffmpeg cuts in a folder of the call's own in `home` and each frame is made new in the folder held,
    through the fds); its transcript beside it, where transcribe
    writes one, read from that file when it is there, so a video transcribed or watched before is never paid for twice.
    The file is read, and its transcript written and read, through its folder `at`, which the daemon holds from the room's
    own folder for the whole call (else its folder opened by its path): never by its name by path."""
    n = max(1, min(MOST, int(frames)))
    folder = root / f"file-{re.sub(r'[^A-Za-z0-9_-]', '', video.stem)[:SLUG] or 'video'}-{hashlib.sha1(str(video).encode()).hexdigest()[:10]}"
    try:
        with GUARD:
            d = held(root, folder.name, home)
            mine = POSTS.setdefault(folder, threading.Lock())
        with d, mine, nolink.scratch(home or root.parent, SCRATCH) as t, contextlib.nullcontext(at) if at else nolink.Folder(video.parent, make=False) as v:
            src = v.path / video.name                   # through the hold: its /proc path, the name opened O_NOFOLLOW in it
            seconds, sound, picture = probe(src)
            shots, lost = d.named(stills(src, seconds, n, d, t)) if picture else ([], words.WATCH_NO_PICTURE)
            kept = regular(v, f"{video.stem}.transcript.txt")
            text, file, why = v.named(heard(src, hear, v)) if sound or kept else ("", "", words.WATCH_NO_SOUND)
            moved, unseen = v.named(see(src, seconds, text, v, t)) if see and picture else ({}, "")    # beside the file, as its transcript
    except Failed as e:
        return {"ok": False, "error": str(e)}, 0.0
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": words.WATCH_BROKE.format(why=getattr(e, "strerror", None) or words.WATCH_NO_WHY)}, 0.0
    return {"ok": True, "slug": folder.name, "folder": str(folder), "title": "", "video": str(video), "seconds": seconds,
            "frames": shots, "transcript": text, "transcript_file": file, "source": captions.source(text), "reused": False,
            "note": "; ".join(x for x in (lost, why, unseen) if x), **moved}, 0.0
