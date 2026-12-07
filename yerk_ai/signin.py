"""Transcripts signed in (need 156): yt-dlp reading a site with the cookies of an account the owner names, for a site that
shuts a logged-out reader out (YouTube's bot check after a burst, Instagram's list of a profile's posts). The account is
the owner's pick, a spare one best, since a site may ban an account read this way (yt-dlp's own wiki says so): its
cookies, a Netscape cookies.txt exported from a browser signed in to it, kept as secrets/<site>.cookies in the private
folder (youtube.cookies, instagram.cookies), a folder no room reads. Each yt-dlp call on that site gets a copy of its own
in a 0700 folder beside it, gone when the call ends, so yt-dlp's write-back never touches the owner's file and no room's
work folder ever holds one. An account's reads are paced across every room's run: one at a time a site, each started
APART seconds after the one before ended, yt-dlp's own WAITS between its requests in each call. An Instagram profile,
whose list yt-dlp cannot read (its instagram:user reader is marked broken), is listed by Instagram's own web API with the
account's cookies, a page of reels at a time, PAGES seconds apart.
"""
from __future__ import annotations

import contextlib
import json
import random
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import watch, words

SUFFIX = ".cookies"          # secrets/<site>.cookies: a site's account, by watch.site's label
SITES = {"youtu": "youtube", "instagr": "instagram"}    # a short host's label to its site's (youtu.be, instagr.am)
APART = (10.0, 20.0)         # seconds from one signed-in read's end to the next one's start, at random: yt-dlp's `-t sleep`
WAITS = ("--sleep-requests", "0.75")    # and its wait between two requests inside one call, the same preset's
TICK = 1.0                   # seconds a read waiting its turn goes before it looks again for a stop or the site's wall
PAGES = (3.0, 7.0)           # seconds between two pages of an Instagram profile's reels, at random
PAGE = 12                    # reels a page, as Instagram's own web app asks
API = "https://www.instagram.com/api/v1"
APP = "936619743392459"      # Instagram's web app's id, the one yt-dlp's Instagram reader sends
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
USER = re.compile(r"/([A-Za-z0-9._]{1,30})(?:/(?:reels|videos)?/?)?")    # a profile's path: its name, its reels tab or none
NOT_USER = {"p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct", "about", "legal", "developer"}
# a site's sign-in check, bot check or rate limit, as yt-dlp and Instagram say it (transcripts.WALL's and more): met signed in, the run stops
WALL = re.compile(r"not a bot|captcha|rate.?limit|HTTP Error 429|Too Many Requests|login required|checkpoint|challenge_required|"
                  r"wait a few minutes|try again later|cookies are no longer valid", re.I)
_LOCK = threading.Lock()
_TURNS: dict[str, threading.Lock] = {}     # one read at a time a signed-in site, in every room's run
_LAST: dict[str, float] = {}               # when that site's last read ended, by time.monotonic


def site(url: str) -> str:
    """A link's site as its account is kept: watch.site's label, youtu.be's as youtube's."""
    s = watch.site(watch.urlsplit(url)).lower()
    return SITES.get(s, s)


def accounts(private: Path) -> dict[str, Path]:
    """The saved accounts, a site to its cookies file: each plain, non-empty secrets/<site>.cookies; a link is none."""
    found = sorted((private / "secrets").glob(f"*{SUFFIX}"))
    return {p.stem: p for p in found if re.fullmatch(r"[a-z0-9-]{1,40}", p.stem) and not p.is_symlink() and p.is_file() and p.stat().st_size}


@contextlib.contextmanager
def signed(cookies: Path | None) -> Iterator[tuple[list[str], Path | None]]:
    """yt-dlp's words to read signed in with `cookies`, --cookies on a 0600 copy and WAITS, and the 0700 folder beside the
    file that holds the copy, made for this call and removed after it; ([], None) with none. The call's own files go in
    that folder too, never a room's: a -J answer carries the account's cookies for a file on the site's own host."""
    if cookies is None:
        yield [], None
        return
    with tempfile.TemporaryDirectory(prefix=".cookies-", dir=cookies.parent) as here:
        copy = Path(here) / "cookies.txt"
        shutil.copyfile(cookies, copy)
        copy.chmod(0o600)
        yield ["--cookies", str(copy), *WAITS], Path(here)


def take(name: str, off: Callable[[], bool]) -> bool:
    """A signed-in read's turn on site `name`, in every room's run: once no other read of it is under way and APART has
    passed since the last one ended. False, no turn taken, as soon as off() is (the run stopped, or the site's wall met)."""
    with _LOCK:
        turn = _TURNS.setdefault(name, threading.Lock())
    while not turn.acquire(timeout=TICK):
        if off():
            return False
    gap = random.uniform(*APART)
    while not off():
        if (wait := _LAST.get(name, float("-inf")) + gap - time.monotonic()) <= 0:
            return True
        time.sleep(min(wait, TICK))
    turn.release()
    return False


def give(name: str) -> None:
    """The end of a read take let start: the site's next read waits APART from now."""
    _LAST[name] = time.monotonic()
    _TURNS[name].release()


def jar(cookies: Path, domain: str) -> dict[str, str]:
    """A cookies.txt's cookies for `domain` and its subdomains, a name to its value (a #HttpOnly_ line is one too)."""
    out: dict[str, str] = {}
    for line in cookies.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.removeprefix("#HttpOnly_").split("\t")
        if len(parts) == 7 and not line.startswith("# ") and f".{parts[0].lstrip('.')}".endswith(f".{domain}"):
            out[parts[5]] = parts[6].strip()
    return out


def fetch(url: str, form: dict[str, str] | None, head: dict[str, str]) -> dict[str, Any]:
    """One call to Instagram's web API, its JSON; Failed in words for a refusal, a missing profile or a wall."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=head), timeout=30) as r:
            got = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        said = ""
        with contextlib.suppress(OSError, ValueError, AttributeError):
            said = str(json.loads(e.read().decode("utf-8", errors="replace")).get("message") or "")
        raise watch.Failed(words.SIGNIN_NO_PROFILE if e.code == 404 else words.SIGNIN_SAID.format(said=said[:160]) if said
                           else words.SIGNIN_REFUSED.format(code=e.code)) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise watch.Failed(words.no_paths(str(e))[:160] or words.WATCH_NO_WHY) from None
    if not isinstance(got, dict) or got.get("status") == "fail":
        raise watch.Failed(words.SIGNIN_SAID.format(said=str(got.get("message") if isinstance(got, dict) else "")[:160] or words.WATCH_NO_WHY))
    return got


def instagram(url: str, cookies: Path, most: int, until: float = 600.0) -> dict[str, Any]:
    """An Instagram profile's reels, newest first, by Instagram's web API with the saved account's cookies, as
    transcripts.listing answers: its id by web_profile_info, then its reels a PAGE at a time, PAGES apart, until `most`, the
    last page or `until` seconds have passed (what was listed kept), each reel's id instagram-<code> as from_file names its
    link, so the browser's file of the profile and this list share each reel's file. {"ok": False, "error"} in words when it cannot."""
    if not (m := USER.fullmatch(watch.urlsplit(url).path or "/")) or m.group(1).lower() in NOT_USER:
        return {"ok": False, "error": words.SIGNIN_NO_PROFILE}     # a link to no profile's page (explore, a post's own)
    name, have = m.group(1), jar(cookies, "instagram.com")
    if not have.get("sessionid"):
        return {"ok": False, "error": words.SIGNIN_NO_SESSION}
    head = {"User-Agent": AGENT, "Accept": "*/*", "X-IG-App-ID": APP, "X-IG-WWW-Claim": "0", "X-Requested-With": "XMLHttpRequest",
            "X-CSRFToken": have.get("csrftoken", ""), "Origin": "https://www.instagram.com", "Referer": f"https://www.instagram.com/{name}/reels/",
            "Cookie": "; ".join(f"{k}={v}" for k, v in have.items())}
    videos: list[dict[str, Any]] = []
    start, cursor = time.monotonic(), ""
    try:
        user = fetch(f"{API}/users/web_profile_info/?username={urllib.parse.quote(name)}", None, head)
        uid = str(((user.get("data") or {}).get("user") or {}).get("id") or "")
        if not uid.isdigit():
            return {"ok": False, "error": words.SIGNIN_NO_PROFILE}
        while len(videos) < most and time.monotonic() - start < until:
            time.sleep(random.uniform(*PAGES))
            form = {"target_user_id": uid, "page_size": str(PAGE), "include_feed_video": "true", **({"max_id": cursor} if cursor else {})}
            page = fetch(f"{API}/clips/user/", form, head)
            for item in page.get("items") or []:
                media = item.get("media") if isinstance(item, dict) else None
                code = str(media.get("code") or "") if isinstance(media, dict) else ""
                link = f"https://www.instagram.com/reel/{code}/"     # its id as from_file's for the link (watch.slug): one file a reel either way
                if not isinstance(media, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{5,80}", code) or any(v["url"] == link for v in videos):
                    continue
                d, said = media.get("video_duration"), media["caption"].get("text") if isinstance(media.get("caption"), dict) else ""
                videos.append({"id": watch.slug(link), "url": link, "title": " ".join(str(said or "").split())[:200],
                               "seconds": float(d) if isinstance(d, (int, float)) and d > 0 else None})
            more = page.get("paging_info") or {}
            if not more.get("more_available") or not (cursor := str(more.get("max_id") or "")):
                break
    except watch.Failed as e:
        if not videos:
            return {"ok": False, "error": words.TRANSCRIPTS_NOT_LISTED.format(why=str(e))}
    if not videos:
        return {"ok": False, "error": words.TRANSCRIPTS_NONE}
    return {"ok": True, "name": f"instagram-{re.sub(r'[^A-Za-z0-9_-]', '', name)[:watch.SLUG] or 'profile'}", "title": name, "videos": videos[:most]}
