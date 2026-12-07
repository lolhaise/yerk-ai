"""Checks transcripts signed in (signin.py): a site's account is the cookies file the owner saved for it in the private
folder's secrets, each yt-dlp call on that site is handed a copy of its own outside the room's folder, gone after the call,
the account's reads go one at a time across every room's run, the first video its site walls stops the account for the run,
and an Instagram profile, which yt-dlp cannot list, is listed page by page by Instagram's web API with the account's cookies.
Offline: a fake yt-dlp first on PATH answers by its argv and notes each run's start and end, and a fake stands in for
Instagram's web API (nothing is sent). Every name, cookie and link here is a placeholder."""
from __future__ import annotations

import asyncio
import io
import json
import os
import stat
import sys
import threading
import time
import urllib.error

import pytest

from yerk_ai import signin, transcripts, watch, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel

PROFILE = "https://www.tiktok.com/@placeholder.maker"
VIDEO = "https://www.tiktok.com/@placeholder.maker/video/{n}"
REELS = "https://www.instagram.com/placeholder.maker/reels/"
COOKIES = ("# Netscape HTTP Cookie File\n"
           ".instagram.com\tTRUE\t/\tTRUE\t0\tcsrftoken\tplaceholder-csrf\n"
           "#HttpOnly_.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tplaceholder-session\n"
           ".example.com\tTRUE\t/\tFALSE\t0\tother\tnot-for-instagram\n"
           ".notinstagram.com\tTRUE\t/\tFALSE\t0\tlookalike\tnot-for-instagram\n")
FAKE = '''
import json, os, sys, time
from pathlib import Path

here = Path(__file__).parent
knobs = json.loads((here / "knobs.json").read_text())
args = sys.argv[1:]
cookies = args[args.index("--cookies") + 1] if "--cookies" in args else ""
note = {"cwd": os.getcwd(), "args": args, "start": time.time(), "cookies": Path(cookies).read_text() if cookies else "",
        "mode": oct(os.stat(cookies).st_mode & 0o777) if cookies else "", "folder": oct(os.stat(Path(cookies).parent).st_mode & 0o777) if cookies else ""}
time.sleep(0.05)
if "--flat-playlist" in args:
    out = json.dumps(knobs["listing"])
elif "-J" in args:
    if knobs.get("wall"):
        print("ERROR: [tiktok] " + args[-1].rsplit("/", 1)[-1] + ": " + knobs["wall"] + " Use --cookies for the authentication.", file=sys.stderr)
        out = None
    else:
        vid = args[-1].rsplit("/", 1)[-1]
        out = json.dumps({"id": vid, "title": "clip " + vid, "duration": 1,
                          "subtitles": {"eng-US": [{"ext": "vtt", "url": "https://captions.example.com/x.vtt"}]}})
else:
    out = args[args.index("-o") + 1]
    lang, ext = args[args.index("--sub-langs") + 1], args[args.index("--sub-format") + 1]
    Path(f"{out}.{lang}.{ext}").write_text("WEBVTT\\n\\n00:00:00.500 --> 00:00:01.500\\na placeholder caption line\\n")
    out = ""
with (here / "runs.jsonl").open("a") as f:
    f.write(json.dumps({**note, "end": time.time()}) + "\\n")
if out is None:
    sys.exit(1)
print(out)
'''


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """No real waits: a turn's pause and its look for a stop, and the pause between two pages, all but none."""
    monkeypatch.setattr(signin, "APART", (0.0, 0.0))
    monkeypatch.setattr(signin, "TICK", 0.02)
    monkeypatch.setattr(signin, "PAGES", (0.0, 0.0))
    monkeypatch.setattr(signin, "_TURNS", {})
    monkeypatch.setattr(signin, "_LAST", {})


def fake_ytdlp(tmp_path, monkeypatch, n=3, **knobs):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    exe = bin_ / "yt-dlp"
    exe.write_text(f"#!{sys.executable}\n{FAKE}")
    exe.chmod(0o755)
    entries = [{"_type": "url", "id": str(i), "url": VIDEO.format(n=i), "title": f"clip {i}", "duration": 1} for i in range(1, n + 1)]
    (bin_ / "knobs.json").write_text(json.dumps({"listing": {"_type": "playlist", "id": "placeholder.maker", "uploader_id": "placeholder.maker",
                                                             "entries": entries}, **knobs}))
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    return bin_


def runs(bin_):
    return [json.loads(x) for x in (bin_ / "runs.jsonl").read_text().splitlines()] if (bin_ / "runs.jsonl").exists() else []


def saved(tmp_path, site="tiktok", text=COOKIES):
    """A private folder whose secrets hold one site's account, as the owner saves it."""
    secrets = tmp_path / "private" / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (cookies := secrets / f"{site}{signin.SUFFIX}").write_text(text)
    cookies.chmod(0o600)
    return tmp_path / "private", cookies


def test_an_account_is_its_sites_cookies_file_and_a_link_an_empty_file_or_another_name_is_none(tmp_path):
    private, cookies = saved(tmp_path, "youtube")
    (private / "secrets" / "instagram.cookies").symlink_to(cookies)
    (private / "secrets" / "tiktok.cookies").write_text("")
    (private / "secrets" / "Not A Site.cookies").write_text(COOKIES)
    (private / "secrets" / "placeholder.key").write_text("placeholder-key\n")
    assert signin.accounts(private) == {"youtube": cookies} and signin.accounts(tmp_path / "nowhere") == {}
    assert [signin.site(x) for x in ("https://youtu.be/placeholder1", "https://m.youtube.com/@placeholder", "https://instagr.am/p/placeholder1",
                                     REELS, PROFILE)] == ["youtube", "youtube", "instagram", "instagram", "tiktok"]


def test_yt_dlp_gets_a_private_copy_beside_the_saved_file_gone_after_the_call(tmp_path):
    _, cookies = saved(tmp_path)
    with signin.signed(None) as none:
        assert none == ([], None)
    with signin.signed(cookies) as (words_, private):
        copy = transcripts.Path(words_[1])
        assert words_[0] == "--cookies" and words_[2:] == list(signin.WAITS) and copy.read_text() == COOKIES and copy.parent == private
        assert copy.parent.parent == cookies.parent and stat.S_IMODE(copy.stat().st_mode) == 0o600
        assert stat.S_IMODE(copy.parent.stat().st_mode) == 0o700
        copy.write_text("what yt-dlp writes back at its end")
    assert not copy.exists() and cookies.read_text() == COOKIES and sorted(p.name for p in cookies.parent.iterdir()) == ["tiktok.cookies"]


def test_a_signed_in_run_hands_every_call_the_cookies_from_outside_the_room_one_video_at_a_time(tmp_path, monkeypatch):
    bin_ = fake_ytdlp(tmp_path, monkeypatch, n=4)
    private, cookies = saved(tmp_path)
    folder = transcripts.folder_for(tmp_path / "work" / transcripts.FOLDER, "tiktok-placeholdermaker")
    listed = transcripts.listing(PROFILE, accounts={"tiktok": cookies})
    assert listed["ok"] and len(listed["videos"]) == 4
    r = transcripts.run(PROFILE, listed["videos"], folder, tmp_path / "none.key", tmp_path / "none.key", lambda *a: None,
                        accounts={"tiktok": cookies})
    assert r["ok"] and (r["captions"], r["failed"]) == (4, [])
    every = runs(bin_)
    assert len(every) == 1 + 4 * 2 and all(x["cookies"] == COOKIES and (x["mode"], x["folder"]) == ("0o600", "0o700") for x in every)
    assert all(str(private / "secrets") in x["args"][x["args"].index("--cookies") + 1] for x in every)
    assert all(str(tmp_path / "work") not in x["args"][x["args"].index("--cookies") + 1] for x in every)
    assert all(x["cwd"].startswith(str(private / "secrets")) for x in every[1:])     # a page's answer can hold cookies: never in the room
    reads = sorted((x["start"], x["end"]) for x in every[1:])      # each video's page and captions, never two under way at once
    assert all(a[1] <= b[0] for a, b in zip(reads, reads[1:]))
    assert sorted(p.name for p in cookies.parent.iterdir()) == ["tiktok.cookies"] and cookies.read_text() == COOKIES
    assert sorted(p.name for p in folder.iterdir()) == ["1.txt", "2.txt", "3.txt", "4.txt", transcripts.ALL]


def test_a_run_with_no_account_for_its_site_reads_logged_out_as_before(tmp_path, monkeypatch):
    bin_ = fake_ytdlp(tmp_path, monkeypatch, n=2)
    _, cookies = saved(tmp_path, "youtube")
    folder = transcripts.folder_for(tmp_path / "work" / transcripts.FOLDER, "tiktok-placeholdermaker")
    listed = transcripts.listing(PROFILE, accounts={"youtube": cookies})
    r = transcripts.run(PROFILE, listed["videos"], folder, tmp_path / "none.key", tmp_path / "none.key", lambda *a: None,
                        accounts={"youtube": cookies})
    assert r["captions"] == 2 and not any("--cookies" in x["args"] or "--sleep-requests" in x["args"] for x in runs(bin_))


def test_the_first_video_a_signed_in_site_walls_stops_the_run_and_the_rest_are_left_for_a_later_call(tmp_path, monkeypatch):
    bin_ = fake_ytdlp(tmp_path, monkeypatch, n=3, wall="Sign in to confirm you're not a bot.")
    _, cookies = saved(tmp_path)
    folder = transcripts.folder_for(tmp_path / "work" / transcripts.FOLDER, "tiktok-placeholdermaker")
    videos = transcripts.listing(PROFILE, accounts={"tiktok": cookies})["videos"]
    r = transcripts.run(PROFILE, videos, folder, tmp_path / "none.key", tmp_path / "none.key", lambda *a: None, accounts={"tiktok": cookies})
    pages = [x for x in runs(bin_) if "-J" in x["args"] and "--flat-playlist" not in x["args"]]
    assert len(pages) == 1 and (r["failed"], r["left"]) == ([], 3)     # one video met the wall, the other two never pulled
    assert r["wall"].startswith("Sign in to confirm you're not a bot") and "--cookies" not in r["wall"]     # its words, no video's id
    assert r["wall"].endswith(words.TRANSCRIPTS_WALLED)                # met signed in: the cookies may need saving again
    assert not any(p.suffix == ".txt" and p.name != transcripts.ALL for p in folder.iterdir())     # no file: a later call takes them up


def test_a_site_read_signed_in_takes_its_accounts_turn_in_the_place_of_youtubes_pace_and_its_sign_in_check_stops_the_run(tmp_path, monkeypatch):
    """Where the paced run (need 155) meets the signed-in one: a YouTube video read signed in waits the account's turn, never
    PACED's; and a sign-in check (signin.WALL, past transcripts.WALL) stops a run read signed in, where logged out it fails
    its video alone."""
    tube = [{"id": f"t{i}", "url": f"https://www.youtube.com/watch?v=placeholder{i}", "title": "", "seconds": 1.0} for i in range(3)]
    fake_ytdlp(tmp_path, monkeypatch)
    _, cookies = saved(tmp_path, "youtube")
    turns: list = []
    monkeypatch.setattr(transcripts.YOUTUBE, "turn", lambda off: pytest.fail("YouTube's signed-out pace taken signed in"))
    monkeypatch.setattr(signin, "take", lambda name, off, real=signin.take: turns.append(name) or real(name, off))
    r = transcripts.run("https://www.youtube.com/@placeholder", tube, transcripts.folder_for(tmp_path / "tube" / transcripts.FOLDER, "youtube-a"),
                        tmp_path / "none.key", tmp_path / "none.key", lambda *a: None, accounts={"youtube": cookies})
    assert (r["captions"], r["failed"], r["left"]) == (3, [], 0) and turns == ["youtube"] * 3
    (tmp_path / "walled").mkdir()
    fake_ytdlp(tmp_path / "walled", monkeypatch, n=3, wall="Login required to see this.")
    assert not transcripts.WALL.search("Login required to see this.") and signin.WALL.search("Login required to see this.")
    videos = transcripts.listing(PROFILE)["videos"]
    out = transcripts.run(PROFILE, videos, transcripts.folder_for(tmp_path / "out" / transcripts.FOLDER, "tiktok-a"), tmp_path / "none.key",
                          tmp_path / "none.key", lambda *a: None)
    assert (len(out["failed"]), out["left"], out["wall"]) == (3, 0, "")        # logged out: each fails alone, as before
    _, tik = saved(tmp_path, "tiktok")
    r = transcripts.run(PROFILE, videos, transcripts.folder_for(tmp_path / "in" / transcripts.FOLDER, "tiktok-b"), tmp_path / "none.key",
                        tmp_path / "none.key", lambda *a: None, accounts={"tiktok": tik})
    assert (r["failed"], r["left"]) == ([], 3) and r["wall"] == "Login required to see this." + words.TRANSCRIPTS_WALLED


def test_a_turn_waits_for_the_one_under_way_and_the_pause_after_it_and_gives_way_to_a_stop(monkeypatch):
    monkeypatch.setattr(signin, "APART", (0.2, 0.2))
    assert signin.take("example", lambda: False)
    stop = threading.Event()
    got = []
    t = threading.Thread(target=lambda: got.append(signin.take("example", stop.is_set)))
    t.start()
    time.sleep(0.1)
    stop.set()
    t.join(2)
    assert got == [False]                                            # still the first one's turn: a stop ends the wait, no turn
    signin.give("example")
    began = time.monotonic()
    assert signin.take("example", lambda: False) and time.monotonic() - began >= 0.15     # the pause after the last one ended
    signin.give("example")


def answers(pages, calls, user=True):
    """A stand-in for Instagram's web API: the profile's id, then each page of reels in turn; each call noted."""
    def fetch(url, form, head):
        calls.append((url, form, head))
        if "web_profile_info" in url:
            return {"data": {"user": {"id": "12345"}}} if user else {"data": {"user": None}, "status": "ok"}
        page = pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page
    return fetch


def reel(code, seconds=12.5, caption="a placeholder caption"):
    return {"media": {"code": code, "media_type": 2, "video_duration": seconds, "caption": {"text": caption}}}


def test_an_instagram_profile_lists_its_reels_by_the_saved_account_page_by_page_never_by_yt_dlp(tmp_path, monkeypatch):
    bin_ = fake_ytdlp(tmp_path, monkeypatch)
    _, cookies = saved(tmp_path, "instagram")
    calls: list = []
    monkeypatch.setattr(signin, "fetch", answers([{"items": [reel("PlaceA1"), reel("PlaceB2", caption=None)],
                                                   "paging_info": {"more_available": True, "max_id": "cursor-1"}},
                                                  {"items": [reel("PlaceC3", seconds=None), reel("PlaceA1"), {"media": {"code": "x"}}],
                                                   "paging_info": {"more_available": False}}], calls))
    got = transcripts.listing(REELS, accounts={"instagram": cookies})
    assert got["ok"] and got["name"] == "instagram-placeholdermaker" and not runs(bin_)
    assert [(v["id"], v["url"], v["seconds"], v["title"]) for v in got["videos"]] == [
        ("instagram-PlaceA1", "https://www.instagram.com/reel/PlaceA1/", 12.5, "a placeholder caption"),
        ("instagram-PlaceB2", "https://www.instagram.com/reel/PlaceB2/", 12.5, ""),
        ("instagram-PlaceC3", "https://www.instagram.com/reel/PlaceC3/", None, "a placeholder caption")]
    assert calls[0][0].endswith("/users/web_profile_info/?username=placeholder.maker") and calls[0][1] is None
    assert [c[1] for c in calls[1:]] == [{"target_user_id": "12345", "page_size": "12", "include_feed_video": "true"},
                                         {"target_user_id": "12345", "page_size": "12", "include_feed_video": "true", "max_id": "cursor-1"}]
    head = calls[1][2]
    assert head["X-IG-App-ID"] == signin.APP and head["X-CSRFToken"] == "placeholder-csrf"
    assert head["Cookie"] == "csrftoken=placeholder-csrf; sessionid=placeholder-session"      # never another site's cookie
    calls.clear()
    monkeypatch.setattr(signin, "fetch", answers([{"items": [reel("PlaceA1"), reel("PlaceB2")], "paging_info": {"more_available": True, "max_id": "c"}}], calls))
    assert [v["id"] for v in transcripts.listing(REELS, most=1, accounts={"instagram": cookies})["videos"]] == ["instagram-PlaceA1"] and len(calls) == 2


def test_a_profile_read_by_the_browsers_file_and_by_the_saved_account_shares_each_reels_file_so_none_is_pulled_twice(tmp_path, monkeypatch):
    """The hands plug-in's reels file of a profile (from_file) and its list by the saved account name the run's folder and
    each reel's file alike, so a profile read one way and then the other pulls only the reels it has not read."""
    bin_ = fake_ytdlp(tmp_path, monkeypatch)
    _, cookies = saved(tmp_path, "instagram")
    (links := tmp_path / "instagram-placeholder.maker.txt").write_text("https://www.instagram.com/reel/PlaceA1/\nhttps://www.instagram.com/reel/PlaceB2/\n")
    monkeypatch.setattr(signin, "fetch", answers([{"items": [reel("PlaceA1"), reel("PlaceB2"), reel("PlaceC3")], "paging_info": {}}], []))
    by_file, by_account = transcripts.from_file(links), transcripts.listing(REELS, accounts={"instagram": cookies})
    assert by_account["name"] == by_file["name"] and [v["id"] for v in by_account["videos"][:2]] == [v["id"] for v in by_file["videos"]]
    folder = transcripts.folder_for(tmp_path / "work" / transcripts.FOLDER, by_file["name"])

    def read(videos, **signed):
        return transcripts.run(REELS, videos, folder, tmp_path / "none.key", tmp_path / "none.key", lambda *a: None, **signed)
    got = [read(by_file["videos"]), read(by_account["videos"], accounts={"instagram": cookies}), read(by_file["videos"])]
    assert [(r["before"], r["captions"]) for r in got] == [(0, 2), (2, 1), (2, 0)]
    assert len([r for r in runs(bin_) if "-J" in r["args"]]) == 3          # each reel pulled once, whichever way it was listed
    assert sorted(f.name for f in folder.glob("*.txt") if f.name != transcripts.ALL) == [
        "instagram-PlaceA1.txt", "instagram-PlaceB2.txt", "instagram-PlaceC3.txt"]


def test_an_instagram_listing_says_each_way_it_cannot_list_in_words(tmp_path, monkeypatch):
    fake_ytdlp(tmp_path, monkeypatch)
    _, cookies = saved(tmp_path, "instagram")
    calls: list = []
    assert transcripts.listing(REELS) == {"ok": False, "error": words.TRANSCRIPTS_INSTAGRAM.format(way=words.TRANSCRIPTS_INSTAGRAM_NO_BROWSER),
                                          "shut": True}      # no account: the ways are said, the browser's by the daemon
    assert all("transcripts-signed-in" in w for w in (words.TRANSCRIPTS_INSTAGRAM_BROWSER, words.TRANSCRIPTS_INSTAGRAM_NO_BROWSER))
    assert "`links`" in words.TRANSCRIPTS_INSTAGRAM_NO_BROWSER and "`path`" in words.TRANSCRIPTS_INSTAGRAM_BROWSER
    _, bare = saved(tmp_path / "bare", "instagram", COOKIES.replace("sessionid", "not-a-session"))
    assert transcripts.listing(REELS, accounts={"instagram": bare}) == {"ok": False, "error": words.SIGNIN_NO_SESSION}
    monkeypatch.setattr(signin, "fetch", answers([], calls, user=False))
    assert transcripts.listing(REELS, accounts={"instagram": cookies}) == {"ok": False, "error": words.SIGNIN_NO_PROFILE}
    refused = watch.Failed(words.SIGNIN_REFUSED.format(code=401))
    monkeypatch.setattr(signin, "fetch", answers([refused], calls))
    assert transcripts.listing(REELS, accounts={"instagram": cookies}) == {"ok": False, "error": words.TRANSCRIPTS_NOT_LISTED.format(why=str(refused))}
    monkeypatch.setattr(signin, "fetch", answers([{"items": [reel("PlaceA1")], "paging_info": {"more_available": True, "max_id": "c"}},
                                                  watch.Failed(words.SIGNIN_SAID.format(said="Please wait a few minutes before you try again."))], calls))
    assert [v["id"] for v in transcripts.listing(REELS, accounts={"instagram": cookies})["videos"]] == ["instagram-PlaceA1"]   # what was listed is kept
    assert transcripts.listing("https://www.instagram.com/explore/", accounts={"instagram": cookies})["error"] == words.SIGNIN_NO_PROFILE


@pytest.mark.parametrize("code, body, said", [
    (404, b"", words.SIGNIN_NO_PROFILE),
    (401, b"not json", words.SIGNIN_REFUSED.format(code=401)),
    (400, b'{"message": "checkpoint_required", "status": "fail"}', words.SIGNIN_SAID.format(said="checkpoint_required")),
])
def test_instagrams_refusals_reach_the_room_as_words(monkeypatch, code, body, said):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "placeholder", {}, io.BytesIO(body))   # type: ignore[arg-type]
    monkeypatch.setattr(signin.urllib.request, "urlopen", refuse)
    with pytest.raises(watch.Failed) as e:
        signin.fetch(f"{signin.API}/users/web_profile_info/?username=placeholder.maker", None, {})
    assert str(e.value) == said and (code == 404 or signin.WALL.search(said) or "signed out" in said)


@pytest.mark.parametrize("privacy", ["owner", "family"])
def test_the_started_line_says_a_signed_in_run_is_paced_and_an_owners_room_alone_is_handed_the_accounts(tmp_path, monkeypatch, privacy):
    """The owner's saved accounts list and read in an owner's room only, as logins do: a person's room reads logged out."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    y.room_confs["example-room"]["privacy"] = privacy
    few = [{"id": str(i), "url": VIDEO.format(n=i), "title": "", "seconds": 1.0} for i in range(5)]
    _, cookies = saved(tmp_path)
    monkeypatch.setattr(signin, "APART", (10.0, 20.0))
    monkeypatch.setattr(signin, "accounts", lambda private: {"tiktok": cookies})
    listed, handed = [], []
    monkeypatch.setattr(transcripts, "listing", lambda url, most, accounts: listed.append(accounts) or {"ok": True, "name": "tiktok-placeholder", "videos": few})
    monkeypatch.setattr(transcripts, "engine", lambda *keys: ("groq", "placeholder"))
    monkeypatch.setattr(transcripts, "run", lambda *a, **k: handed.append(a[-1]) or {
        "ok": True, "folder": "f", "all": "a", "videos": 5, "before": 0, "captions": 5, "heard": 0, "failed": [], "speed": 1.0, "check": "",
        "usd": 0.0, "engine": "groq", "left": 0, "wall": ""})
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: None)

    async def go():
        started = await y.tool_transcripts("example-room", PROFILE, [], False, 0)
        while y.later:
            await asyncio.gather(*list(y.later))
        return started
    started = asyncio.run(go())
    signed = words.TRANSCRIPTS_SIGNED.format(sites="tiktok", low=10.0, high=20.0, took="40 s")
    if privacy == "owner":
        assert started["ok"] and signed in started["line"] and listed == [{"tiktok": cookies}] and handed == [{"tiktok": cookies}]
    else:
        assert started["ok"] and "signed in" not in started["line"] and listed == [{}] and handed == [{}]
