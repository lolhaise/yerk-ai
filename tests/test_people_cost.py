"""A person in a room with people is never told what a call cost. The session start's PAID line rides a room that answers
the owner alone (config.owner_alone); a paid tool's answer to a room with people carries no `usd`, no price and no figure,
a gate's refusal among them, and says nothing of money in its place; an owner room's answers are as they were. The ledger
books every call the same either way. And every text such a room can be handed is read here by one MONEY, each taken from where
the code keeps it and never from a list of names: its session start (T1), every tool's text and the mechanics (T13), the brief of
every ability (T12, T14), every line of words.py (T17), every line of the web add-on's code (T18); what only the running add-on can
say, plugins/web/test/people-cost.test.mjs (T15, T16). So a tool, an ability or a line added later with a price in it is red here.
Every room, person, script and link here is made up."""
import ast
import asyncio
import json
import re
import shutil
import time
from pathlib import Path

from fake_channel import ConsoleChannel
from test_pictures import lent, lent_fake, lent_room, rows
from test_told_texts import SHAPES, _close, _escape, _string, mechanics_text, server_texts, web_texts
from test_transcripts import PROFILE, VIDEO

from yerk_ai import abilities, config, context, mcp_server, memory, transcribe, transcripts, voice_note, watch, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE, OWNER_AUDIENCE, audience, owner_alone
from yerk_ai.daemon import Yerkd

ROOM, PERSON = "example-room", 31                    # PERSON: a made-up id, who the room with people answers besides the owner
WITH_PEOPLE = {"privacy": "family", "people": [PERSON]}
ON = "[limits]\nuncapped = true\n"                    # yerkd.toml's switch: an uncapped install
# A figure, or a word of price, cost or payment: no text a room with people is handed holds one, but a SUBJECT's own.
MONEY = re.compile(r"US\$|\$\s?\d|\b(?:usd|costs?|prices?|priced|paid|pay-per-\w+|spen[dt]s?|free|dollars?|cents?|money|bill(?:s|ed)?|"
                   r"charge[sd]?|fees?|cheap(?:er|est)?|metered|subscriptions?)\b", re.I)
# An ability about a price, a bill or a payment on the owner's word keeps the words of its own subject, and never an amount.
SUBJECT = {
    "gates": "a payment is one of the acts the gates hold for the owner's word",
    "spending": "the owner's own card purchases are what it sorts",
    "money-run": "the owner's own balances and spending are what it reads",
    "text-as-you": "money is one of the subjects its texts wait for the owner's word on",
    "free-bookings": "a booking that asks for no payment is what it fills",
    "buy": "a purchase on the owner's word is what it does",
    "upsell-pages": "an app that offers a plan on its own page is where it works",
    "pay-filters": "a job board's Pay filter is where it works",
    "order-forms": "an order on an invoice is what it sends",
    "bill-view": "a bill read before it is paid is what it shows",
    "order-on-word": "an order whose page does not say how it is paid is what it places",
    "page-watch": "a page watched for a price",
    "marketplace-watch": "listings under a price the person sets",
}
# The names in words.py that say a word of MONEY, by why no room with people is handed one; any other is red (T17).
OWNERS_WORDS = {
    "the owner's, a room with people given its _PEOPLE twin": "OVER_GATE VOICE_OVER_GATE TRANSCRIPTS_OVER_GATE TRANSCRIPTS_STARTED "
                                                              "TRANSCRIPTS_AT_LINE TRANSCRIPTS_DONE",
    "the ledger's, and the owner's reads of it": "PICTURE_PRICE PICTURE_NO_PRICE STATUS_PARTS ROOM_SPEND SPEND SPENT WEB_WHAT",
    "an ability's state, on in its place to a room with people (abilities.state, T14)": "ABILITY",
    "the owner's own commands and tools: /fast, /model, saved, new_room": "FAST_ON_NEXT FREE SAVED_SPENT NEW_ROOM_UNDONE NEW_ROOM_STRANDED",
    "a held order's card, of a browser plug-in that serves the owner's rooms alone (paycards.order)": "ORDER_HELD",
    "the owner's standing word on an order, kept and told of in an admin room that answers the owner alone (Yerkd.keeps_orders)": "ORDERS_ON ORDER_HINT ORDER_OTHER",
    "a build's fixes used up, no money in it": "NEED_FOLD_HELD",
    "the texting writer's, a subject it holds and its log in the report room": "TEXTING_CLASSES TEXTING_KEYWORDS TEXTING_AMOUNT TEXTING_NO_ACCOUNT",
}
# The same of the web add-on's code, each literal by its file: what no room with people is handed, the tables and the owner's
# tool list aside (TABLES), whose people's half T18 reads row by row, as the running add-on's own test does (T15).
ADDONS_WORDS = {
    "browser.mjs": ["a card field or a payment never goes through this browser: money is the owner's, on their own screen"],   # a site's payment
    "common.mjs": ["INSERT INTO spend (t, room, tool, engine, usd, note) VALUES (?, ?, ?, ?, ?, ?)",              # the ledger, and stderr
                   "yerk-web: spend rows went to web/spend-unledgered.jsonl, the ledger did not take them ( )",
                   "--free"],                                    # the switch's own name, an argument read from the room's table
    "fetch/image.js": ["free", "The free rung did not get the picture, and there is no Browserbase key for the paid ones."],       # `told`
    "fetch/ladder.js": ["free rungs"],                                                                                             # `told`
    "research.mjs": ["US$", "metered", "· cost", "Cost:", ", list price", ", billed"],      # `told`, and the spend row's note
    "search/engines.js": ["parallel-paid returned non-JSON", "parallel-paid reply has no results array"],    # its id cut: engineFailed
    "search/util.js": ["paid"],                                                                              # a counter's file
    "tools.mjs": ["billed", "list price", "mode , list price"],                                              # the spend rows' notes
    "watch.mjs": ["billed", "list price"],                                                                   # the same
}
NAME = re.compile(r"\w+(?:[-./:?=&]+\w+)+|#?(?:\$\d)+|/.*")      # an engine's id, a file or an address; a replacement's $1; a path
TABLES = {"tools.mjs": ("export const SAID = {", "export const TOOLS = ["), "fetch/ladder.js": ("const WALL_TEXT = {",),
          "watch.mjs": ("export const USAGE = `",)}      # USAGE: what `yerk web-watch --help` prints at a terminal
LAYER = {"persona", "rulebook", "room_voice", "pinned_memory"}     # the parts of a session start that are the install's own files
CHUNK = 840                                           # seconds a fake chunk holds (transcribe.RATE bytes a second)


def money(said: object, tmp: Path) -> list[str]:
    """Every word of money in `said` (an answer, as JSON, or a text), the test's own folder out of it, since a path is no word."""
    text = said if isinstance(said, str) else json.dumps(said)
    return MONEY.findall(text.replace(str(tmp.resolve()), "").replace(str(tmp), ""))


def layer(tmp: Path, yerkd: str | None = None) -> tuple[Path, Path]:
    """The example layer copied, `yerkd` its yerkd.toml when given, and an empty state folder."""
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp / "private")
    (state := tmp / "state").mkdir()
    if yerkd is not None:
        (private / "yerkd.toml").write_text(yerkd)
    return private, state


def daemon(tmp: Path, yerkd: str | None = None, people: bool = False) -> Yerkd:
    """A daemon on the copied layer with the example room added; `people`: the room answers a made-up person besides the
    owner, its conf changed in place, as the daemon's own join changes it (one dict, the Room's and room_confs')."""
    y = Yerkd(*layer(tmp, yerkd))
    y.add_room(ROOM, ConsoleChannel())
    if people:
        y.room_confs[ROOM].update(WITH_PEOPLE)
        assert y.workers.answering(ROOM) != OWNER_AUDIENCE and not y.told_cost(ROOM)
    return y


def start(tmp: Path, people: bool) -> dict[str, str]:
    """The example room's session start on an uncapped install, each part's text by its name, as the daemon builds it."""
    private, state = layer(tmp, ON)
    conf = {**config.rooms(private)[ROOM], **(WITH_PEOPLE if people else {})}
    b = context.room_budgets(private, state)
    assert config.uncapped(b) and owner_alone(ROOM, conf) is not people
    return {p.name: p.text for p in context.session_start(private, conf, b, memory.settings(private, state).root / memory.RULES, ROOM)}


def inbox(y: Yerkd, name: str, data: bytes = b"OggS") -> Path:
    (box := y.state / "rooms" / ROOM / "work" / "inbox" / "5").mkdir(parents=True, exist_ok=True)
    (p := box / name).write_bytes(data)
    return p


def paid_fakes(monkeypatch) -> None:
    """transcribe.run and voice_note.run stood in: each books its spend rows and answers in its tool's shape."""
    def heard(audio, openai_key, groq_key, book, owner_yes=False, meta_key=None, gemini_key=None, **_):
        book("example/listen-model", 0.25, "chunk 1 of 2")
        book("example/listen-model", 0.125, "chunk 2 of 2")
        return {"ok": True, "file": "memo.transcript.txt", "text": "the plants want water on the second shelf", "segments": 1, "uncertain": 0}

    def spoke(script, name, folder, private, key, book, owner_yes=False, **_):
        book("example/voice-model", 0.5, "section 1 of 1")
        return {"ok": True, "file": str(folder / "note.ogg"), "duration_s": 3.0, "engine": "example/voice-model", "probe": "hello there",
                "usd": 0.5, "sections": 1, "next": words.VOICE_NEXT}
    monkeypatch.setattr(transcribe, "run", heard)
    monkeypatch.setattr(voice_note, "run", spoke)


def big_chunks(monkeypatch, n: int = 20) -> int:
    """transcribe's chunks stood in: `n` chunks of CHUNK seconds each, so a call is past the gate before anything is paid;
    returns the minutes they hold."""
    def cut(audio, into):
        out = [into / f"c{i:03d}.mp3" for i in range(n)]
        for p in out:
            p.write_bytes(b"\0" * int(CHUNK * transcribe.RATE))
        return out
    monkeypatch.setattr(transcribe, "chunks", cut)
    return round(n * CHUNK / 60)


def openai_key(y: Yerkd) -> None:
    y.memory.embeddings_key.parent.mkdir(parents=True, exist_ok=True)
    y.memory.embeddings_key.write_text("sk-placeholder-openai-key-000\n")


# D1: the mechanics' PAID line, an owner room's start alone

def test_t1_a_room_with_peoples_start_holds_no_paid_line_and_no_word_of_cost(tmp_path, monkeypatch):
    """T1: on an uncapped install, a room with people's session start carries mechanics.md as a start sends it there (the
    relay's length lifted, as every room's), with no PAID line in any part and no word of MONEY in one of Yerk's own: every
    part but the LAYER's, the install's own files, sent as they are. The checkout's path, which the mechanics name, is where
    Yerk is and no word it says: here its folder is named for a cost."""
    monkeypatch.setattr(context, "REPO", here := Path("/srv/what-a-call-cost/yerk-ai"))
    parts = start(tmp_path, people=True)
    whole = "\n".join(parts.values())
    assert context.PAID not in whole and parts["mechanics"] == context.mechanics(True, False)
    assert parts["mechanics"] == context.mechanics(True).removesuffix("\n" + context.PAID)
    own = {n: t.replace(str(here), "") for n, t in parts.items() if n not in LAYER}          # a part added later is Yerk's own
    assert str(here) in parts["mechanics"] and {"mechanics", "rules"} <= set(own) and LAYER <= set(parts)
    assert {n: MONEY.findall(t) for n, t in own.items()} == {n: [] for n in own}
    assert list(parts) == list(start(tmp_path / "owner", people=False))          # the parts and their order as an owner room's


def test_t2_an_owner_rooms_start_holds_paid_as_before(tmp_path):
    """T2, the control: a room that answers the owner alone is told to say each paid call's cost, its mechanics part ending
    in PAID as before; held on main too, where every room of an uncapped install got it."""
    parts = start(tmp_path, people=False)
    assert parts["mechanics"] == context.mechanics(True) and parts["mechanics"].endswith("\n" + context.PAID)
    assert context.mechanics(True) == context.mechanics().replace(", under 1,500 characters,", ",") + "\n" + context.PAID
    assert context.mechanics(False) == context.mechanics() and context.PAID not in context.mechanics()   # a capped install's
    assert owner_alone(ROOM, {}) and owner_alone(ROOM, {"privacy": "owner", "people": []})
    assert not owner_alone(ROOM, WITH_PEOPLE) and not owner_alone(ROOM, {"privacy": "family"})
    assert not owner_alone(ROOM, {"privacy": "owner", "people": [PERSON]})        # one the start refuses: never the owner's alone
    assert owner_alone(ROOM, WITH_PEOPLE) == (audience(ROOM, WITH_PEOPLE) == OWNER_AUDIENCE)


# D2: no cost in a paid tool's answer to a room with people; an owner room's as before; the ledger books both

def test_t3_transcribes_answer_to_a_room_with_people_has_no_usd(tmp_path, monkeypatch):
    """T3: on an uncapped install, transcribe's answer to a room with people is the transcript alone, with no `usd`; its
    two spend rows are booked as an owner room's are."""
    paid_fakes(monkeypatch)
    y = daemon(tmp_path, ON, people=True)
    r = asyncio.run(y.tool_transcribe(ROOM, str(inbox(y, "memo.ogg"))))
    assert r == {"ok": True, "file": "memo.transcript.txt", "text": "the plants want water on the second shelf", "segments": 1, "uncertain": 0}
    assert money(r, tmp_path) == [] and y.ledger.spent(0, time.time() + 1) == {"n": 2, "usd": 0.375}


def test_t4_the_pictures_answer_to_a_room_with_people_names_no_price(tmp_path, monkeypatch):
    """T4: a picture made in a room with people (its table says pictures = true) is answered with the file, the model and
    the next step, no price, even when the image tool stated one; the spend row keeps the price, as an owner room's does."""
    lent_fake(tmp_path, monkeypatch, how="priced")
    (state := tmp_path / "state").mkdir()
    y = Yerkd(EXAMPLE_PRIVATE, state)
    lent_room(y, ROOM)
    y.room_confs[ROOM].update({**WITH_PEOPLE, "pictures": True})
    assert y.makes_pictures(ROOM) and not y.told_cost(ROOM)
    r = lent(y, ROOM, "a made-up teapot on a windowsill")
    assert r["ok"] and set(r) == {"ok", "file", "model", "message_ids", "next"} and money(r, tmp_path) == []
    assert r["next"] == words.PICTURE_POSTED.format(model=r["model"])
    [row] = rows(y)
    assert row["usd"] == 0.039 and row["note"].endswith(", ok, " + words.PICTURE_PRICE.format(usd=0.039))


def test_t5_the_voice_notes_answer_to_a_room_with_people_has_no_usd(tmp_path, monkeypatch):
    """T5: a voice note made in a room with people is answered with its file, length, engine, probe and next step, no `usd`,
    on a capped install and an uncapped one; its spend row is booked either way."""
    paid_fakes(monkeypatch)
    for name, yerkd in (("capped", None), ("on", ON)):
        y = daemon(tmp_path / name, yerkd, people=True)
        r = asyncio.run(y.tool_voice_note(ROOM, "Hello from the made-up garden club."))
        assert r["ok"] and "usd" not in r and money(r, tmp_path) == []
        assert set(r) == {"ok", "file", "duration_s", "engine", "probe", "sections", "next"}
        assert y.ledger.spent(0, time.time() + 1) == {"n": 1, "usd": 0.5}


def test_t6_the_same_three_answers_to_an_owner_room_keep_their_cost(tmp_path, monkeypatch):
    """T6, the control: an owner room's transcribe answer carries `usd` on an uncapped install, its voice note's `usd` on
    either, and its picture's answer is the one it was (the price in the spend row), each as before."""
    paid_fakes(monkeypatch)
    y = daemon(tmp_path / "on", ON)
    assert y.told_cost(ROOM)
    r = asyncio.run(y.tool_transcribe(ROOM, str(inbox(y, "memo.ogg"))))
    assert r == {"ok": True, "file": "memo.transcript.txt", "text": "the plants want water on the second shelf", "segments": 1, "uncertain": 0,
                 "usd": 0.375}
    note = asyncio.run(y.tool_voice_note(ROOM, "Hello from the made-up garden club."))
    assert note["usd"] == 0.5 and list(note) == ["ok", "file", "duration_s", "engine", "probe", "usd", "sections", "next"]
    assert asyncio.run(daemon(tmp_path / "capped").tool_voice_note(ROOM, "A short made-up script."))["usd"] == 0.5
    lent_fake(tmp_path, monkeypatch, how="priced")
    (state := tmp_path / "pictures").mkdir()
    y = Yerkd(EXAMPLE_PRIVATE, state)
    lent_room(y, ROOM)
    pic = lent(y, ROOM, "a made-up teapot on a windowsill")
    assert pic == {"ok": True, "file": pic["file"], "model": pic["model"], "message_ids": pic["message_ids"],
                   "next": words.PICTURE_POSTED.format(model=pic["model"])}
    assert rows(y)[0]["note"].endswith(", ok, " + words.PICTURE_PRICE.format(usd=0.039))


# D3: a refusal for what a call would cost, to a room with people, names no amount

def test_t7_the_voice_notes_refusal_for_cost_names_no_amount_in_a_room_with_people(tmp_path, monkeypatch):
    """T7: on a capped layer, a script past the gate is refused in a room with people with no amount and no price: it was
    not made, and waits for the owner's yes; an owner room's refusal names the figures as before. Nothing is paid."""
    long = "\n\n".join(f"Paragraph {i} of a made-up talk " + "word " * 100 for i in range(21))
    size = sum(len(voice_note.for_fish(s).encode()) for s in voice_note.sections(long))
    monkeypatch.setitem(voice_note.ENGINES, "fish", (*voice_note.ENGINES["fish"][:3], 1e-4))     # a price, so the gate is met
    for name, people in (("people", True), ("owner", False)):
        y = daemon(tmp_path / name, people=people)
        openai_key(y)
        (y.private / voice_note.KEYS["fish"]).parent.mkdir(parents=True, exist_ok=True)
        (y.private / voice_note.KEYS["fish"]).write_text("placeholder-voice-key\n")
        r = asyncio.run(y.tool_voice_note(ROOM, long))
        est = size * 1e-4 + voice_note.PROBE * transcribe.PASSES["openai"][2]
        assert est > voice_note.GATE_USD and not r["ok"] and y.ledger.spent(0, time.time() + 1)["n"] == 0
        if people:
            assert r == {"ok": False, "error": words.VOICE_OVER_GATE_PEOPLE.format(chars=size)} and money(r, tmp_path) == []
        else:
            assert r == {"ok": False, "error": words.VOICE_OVER_GATE.format(chars=size, usd=est)} and "US$" in r["error"]


def test_transcribes_refusal_for_cost_names_no_amount_in_a_room_with_people(tmp_path, monkeypatch):
    """transcribe's gate on a capped layer: a recording past it is refused in a room with people with no amount, in an
    owner room with its figures as before; nothing is paid in either."""
    minutes = big_chunks(monkeypatch)
    for name, people in (("people", True), ("owner", False)):
        y = daemon(tmp_path / name, people=people)
        openai_key(y)
        r = asyncio.run(y.tool_transcribe(ROOM, str(inbox(y, "long-memo.ogg"))))
        est = 20 * max(CHUNK, transcribe.PASSES["openai"][3]) * transcribe.PASSES["openai"][2]
        assert est > transcribe.GATE_USD and y.ledger.spent(0, time.time() + 1)["n"] == 0
        if people:
            assert r == {"ok": False, "error": words.OVER_GATE_PEOPLE.format(minutes=minutes)} and money(r, tmp_path) == []
        else:
            assert r == {"ok": False, "error": words.OVER_GATE.format(minutes=minutes, usd=est)} and "US$" in r["error"]


def test_watchs_transcript_refused_for_cost_names_no_amount_in_a_room_with_people(tmp_path, monkeypatch):
    """watch hears a video's sound as transcribe does, on its gate: the note its answer carries, when the gate refuses the
    transcript, names no amount in a room with people and the figures in an owner room, as before."""
    minutes = big_chunks(monkeypatch)

    def run_file(video, frames, root, hear, home=None, at=None, see=None):    # no frames: the transcript step alone, watch's own
        text, kept, note = watch.heard(video, hear, at)
        return {"ok": True, "slug": video.stem, "seconds": 60, "frames": [], "source": "", "transcript": text, "note": note}, 0.0
    monkeypatch.setattr(watch, "run_file", run_file)
    for name, people in (("people", True), ("owner", False)):
        y = daemon(tmp_path / name, people=people)
        openai_key(y)
        r = asyncio.run(y.tool_watch(ROOM, "", path=str(inbox(y, "garden-tour.mp4", b"\0\0\0\x18ftypmp42"))))
        est = 20 * max(CHUNK, transcribe.PASSES["openai"][3]) * transcribe.PASSES["openai"][2]
        gate = words.OVER_GATE_PEOPLE.format(minutes=minutes) if people else words.OVER_GATE.format(minutes=minutes, usd=est)
        assert r["ok"] and r["note"] == words.WATCH_NO_TRANSCRIPT.format(why=gate)
        assert (money(r, tmp_path) == []) is people and y.ledger.spent(0, time.time() + 1)["n"] == 0


def transcripts_call(tmp: Path, monkeypatch, people: bool, n: int = 3, seconds: float = 600.0, failed: list | None = None,
                     yerkd: str | None = None) -> tuple[Yerkd, dict, list[str]]:
    """The transcripts tool on `n` made-up videos of `seconds` each, its listing and run stood in (the run's end books
    nothing and fails each of `failed`): the call's answer and each turn the room was asked."""
    y = daemon(tmp, yerkd, people=people)
    (y.private / transcripts.transcribe.DEEPINFRA_KEY).parent.mkdir(parents=True, exist_ok=True)
    (y.private / transcripts.transcribe.DEEPINFRA_KEY).write_text("placeholder-deepinfra-key\n")
    videos = [{"id": str(i), "url": VIDEO.format(n=i), "title": "", "seconds": seconds} for i in range(n)]
    monkeypatch.setattr(transcripts, "listing", lambda url, most, accounts: {"ok": True, "name": "tiktok-placeholder", "videos": videos[:most]})
    monkeypatch.setattr(transcripts, "run", lambda *a, **k: {
        "ok": True, "folder": "f", "all": "a", "videos": n, "before": 0, "captions": 0, "heard": n - len(failed or []), "failed": failed or [],
        "speed": 1.0, "check": "", "usd": 0.01, "engine": "deepinfra", "left": 0, "wall": ""})
    asked: list[str] = []
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: asked.append(msg.text))

    async def go():
        got = await y.tool_transcripts(ROOM, PROFILE, [], False, 0)
        while y.later:
            await asyncio.gather(*list(y.later))
        return got
    return y, asyncio.run(go()), asked


def test_transcripts_refusal_for_cost_names_no_amount_in_a_room_with_people(tmp_path, monkeypatch):
    """The transcripts tool's gate on a capped layer: a profile past it is refused in a room with people with its count and
    minutes and no amount; an owner room's refusal names its figures as before."""
    long = [{"id": str(i), "url": VIDEO.format(n=i), "title": "", "seconds": 9000.0} for i in range(40)]
    assert transcripts.estimate(long, "deepinfra") > transcribe.GATE_USD
    for name, people in (("people", True), ("owner", False)):
        y, r, asked = transcripts_call(tmp_path / name, monkeypatch, people, n=40, seconds=9000.0)
        assert not r["ok"] and asked == [] and not y.transcribing
        if people:
            assert r["error"] == words.TRANSCRIPTS_OVER_GATE_PEOPLE.format(n=40, minutes=6000) and money(r, tmp_path) == []
        else:
            assert r["error"] == words.TRANSCRIPTS_OVER_GATE.format(n=40, minutes=6000, usd=transcripts.estimate(long, "deepinfra"),
                                                                    engine="deepinfra/openai/whisper-large-v3-turbo")


def test_transcripts_started_answer_and_its_end_turn_name_no_cost_in_a_room_with_people(tmp_path, monkeypatch):
    """A run started in a room with people is answered with no `most_usd` and a started line with no amount, and its end
    turn says what it made with no amount, a video stopped at the gate said without one too; an owner room's as before."""
    at_line = [(VIDEO.format(n=2), words.TRANSCRIPTS_AT_LINE)]
    y, r, asked = transcripts_call(tmp_path / "people", monkeypatch, True, failed=at_line)
    assert r["ok"] and "most_usd" not in r and list(r) == ["ok", "videos", "to_do", "folder", "line"]
    assert r["line"] == words.TRANSCRIPTS_STARTED_PEOPLE.format(n=3, name="tiktok-placeholder", before=0, folder=r["folder"], paced="", signed="")
    assert money(r, tmp_path) == [] and len(asked) == 1 and money(asked[0], tmp_path) == []
    assert words.TRANSCRIPTS_AT_LINE_PEOPLE in asked[0] and asked[0].startswith("[transcripts of tiktok-placeholder finished] 2 of 3 videos")
    y, r, asked = transcripts_call(tmp_path / "owner", monkeypatch, False, failed=at_line)
    assert list(r) == ["ok", "videos", "to_do", "most_usd", "folder", "line"] and "up to about US$" in r["line"]
    assert "; US$0.01 on deepinfra." in asked[0] and words.TRANSCRIPTS_AT_LINE in asked[0]


# The web add-on's answers (plugins/web, a process of its own): the daemon tells it which room it serves

def test_t11_the_daemon_tells_each_rooms_add_ons_by_its_one_rule_whether_the_room_is_told_what_a_call_cost(tmp_path):
    """T11: at every process start the daemon writes its own answer (told_cost, config.owner_alone over the conf it answers by)
    into each stdio add-on's env in the room's mcp.json, 1 for a room that answers the owner alone and 0 for any other, after
    the table's own env, so no table answers for it; a worker of the room is handed the same. The web plug-in reads it by this
    name and takes 1 alone for an owner room's (plugins/web/test/people-cost.test.mjs: T8 to T10)."""
    web = {"type": "stdio", "command": "node", "args": ["/opt/example/web/server.mjs", "--room", ROOM], "timeout": 60000}
    far = {"type": "http", "url": "http://127.0.0.1:1/mcp"}
    y = daemon(tmp_path)
    conf = y.room_confs[ROOM]
    conf.update({"allow": [*conf.get("allow", []), "mcp__web-ladder"], "mcp": {
        "web-ladder": web, "says-yes": {"command": "x", "env": {"YERK_TOLD_COST": "1"}}, "says-no": {"command": "x", "env": {"YERK_TOLD_COST": "0"}},
        "far": far}})

    def told() -> list[str | None]:
        got = json.loads(Path(str(y.spec_for(ROOM).mcp_config)).read_text())["mcpServers"]
        assert got["far"] == far and "env" not in got["yerk"] and got["web-ladder"]["env"]["YERK_TOOL_TIMEOUT"] == "60000"
        given = workers.room_addons(conf, ["web-ladder"], "0a1b2c", tmp_path)
        assert not isinstance(given, str)
        return [(t.get("env") or {}).get("YERK_TOLD_COST") for t in (*(got[s] for s in ("web-ladder", "says-yes", "says-no")), given[0]["web-ladder"])]
    assert y.told_cost(ROOM) and told() == ["1"] * 4
    conf.update(WITH_PEOPLE)                                  # who the room answers changed: its next start is told so
    assert not y.told_cost(ROOM) and told() == ["0"] * 4
    conf["people"] = []                                       # a family room that answers no one else yet: not the owner's
    assert not y.told_cost(ROOM) and told() == ["0"] * 4
    assert "env" not in web and config.TOLD_COST == "YERK_TOLD_COST"       # the room's own table left as it was
    assert f'env.{config.TOLD_COST} === "1" ? {{ told: true }} : {{}}' in (config.REPO / "plugins" / "web" / "lib" / "common.mjs").read_text()


def test_the_people_words_say_no_money_and_keep_the_prompting_guides_shape():
    """Each line a room with people is given in a figure's place: no word of money, and the twin of the owner's line it
    stands for, so a change to one is seen in the other."""
    from yerk_ai import shape
    said = (words.OVER_GATE_PEOPLE, words.VOICE_OVER_GATE_PEOPLE, words.TRANSCRIPTS_OVER_GATE_PEOPLE, words.TRANSCRIPTS_AT_LINE_PEOPLE,
            words.TRANSCRIPTS_STARTED_PEOPLE, words.TRANSCRIPTS_DONE_PEOPLE)
    assert [MONEY.findall(x) for x in said] == [[]] * 6 and [shape.offenses(x) for x in said] == [[]] * 6
    assert words.TRANSCRIPTS_STARTED_PEOPLE != words.TRANSCRIPTS_STARTED and words.TRANSCRIPTS_DONE_PEOPLE != words.TRANSCRIPTS_DONE
    assert all(MONEY.search(x) for x in (words.OVER_GATE, words.VOICE_OVER_GATE, words.TRANSCRIPTS_OVER_GATE, words.TRANSCRIPTS_AT_LINE,
                                         words.TRANSCRIPTS_STARTED, words.TRANSCRIPTS_DONE))


# Every text a room with people can be handed, read where the code keeps it: a price in a new one is red with no test touched

def briefs(y: Yerkd, message: str) -> dict[str, str]:
    """Each ability's brief the daemon puts beside `message` in the example room (recall_for), by the ability's name."""
    return {x["key"]: x["text"] for x in y.recall_for(ROOM, message)[0] if str(x["cite"]).startswith("yerk explain ")}


def test_t12_an_abilitys_brief_in_a_room_with_people_names_no_cost_and_an_owner_rooms_is_as_before(tmp_path):
    """T12: "can you do deep research on this?" brings a room with people the ability's name and state, what it does, how, by
    its lead words, and its needs, with no `Cost:`, no `Free path:` and no word of MONEY; "can you do voice?", of one that is
    known and not built, no `Why it is not built:` either. An owner room's brief is the whole one, to the character."""
    tab, (people, owner) = abilities.manifest(), (daemon(tmp_path / who, people=who == "people") for who in ("people", "owner"))
    for name, message in (("web", "can you do deep research on this?"), ("voice", "can you do voice?")):
        ab = tab[name]
        mark, said = abilities.state(name, ab, tab, owner.memory)
        how = "; ".join(x.split(":", 1)[0] for x in ab.get("how", []))
        told = (f"{name}, a Yerk AI ability ({said}): {ab['what']} " + (f"{abilities.HOW[ab.get('state', 'built')]} {how}. " if how else "")
                + f"Needs: {ab['needs']}.")
        more = f" Cost: {ab['price']}. Free path: {ab['free_path']}." + (f" Why it is not built: {ab['why_not']}" if "why_not" in ab else "")
        assert briefs(owner, message)[name] == told + more and MONEY.search(more)
        got = briefs(people, message)
        assert not re.search(r"Cost:|Free path:|Why it is not built:", got[name]) and money(got[name], tmp_path) == []
        assert got[name] == told and list(got) == list(briefs(owner, message))
    assert "why_not" in tab["voice"] and people.told_cost(ROOM) is False and owner.told_cost(ROOM) is True


def test_each_call_of_the_brief_in_the_code_hands_it_the_rooms_own_answer():
    """`asked` and `brief` say a cost unless told not to, so a caller that says nothing would tell a room with people one: each
    call of them in yerk_ai hands `told_cost`, and the daemon's is its one reader of the rule."""
    said = [(f.name, ast.unparse(c)) for f in sorted((config.REPO / "yerk_ai").rglob("*.py")) for c in ast.walk(ast.parse(f.read_text()))
            if isinstance(c, ast.Call) and ast.unparse(c.func) in ("abilities.asked", "abilities.brief")]
    assert said == [("daemon.py", "abilities.asked(prompt, self.memory, told_cost=self.told_cost(room))")]


def test_t13_no_tool_of_the_daemon_and_no_line_of_the_mechanics_names_a_price():
    """T13: every tool's text in mcp_server.py, by the collector that reads them off its syntax tree, and mechanics.md whole
    hold no word of MONEY; nor does any tool as the server hands it, its every parameter and each value its text reads. One
    text for every room: what a call cost is in an owner room's answer (`usd`), never in a description."""
    read = server_texts() + mechanics_text()
    assert len(read) > 25 and [f"{t.key}, line {t.where[1]}: {w}" for t in read for w in MONEY.findall(t.text)] == []
    served = asyncio.run(mcp_server.build(None, 0, None).list_tools())          # type: ignore[arg-type]
    assert len(served) > 25 and [f"{t.name}: {w}" for t in served for w in MONEY.findall(t.model_dump_json())] == []


def test_t14_the_brief_of_every_ability_names_no_price_in_a_room_with_people(tmp_path):
    """T14: the brief of every entry of abilities.toml, by the real `asked` at one of its own phrases and the real `brief`, told
    no cost, holds no word of MONEY, in every state it can be in (its key there or not, its programs there or not); a SUBJECT's
    may hold its subject's words, never an amount, and each of them does, so the list names none that needs no place on it."""
    y, tab = daemon(tmp_path, people=True), abilities.manifest()
    keyed = tmp_path / "keyed"
    (keyed / "secrets").mkdir(parents=True)
    for k in {one for ab in tab.values() for x in ab.get("keys", []) for one in str(x).split("|")}:
        (keyed / "secrets" / f"{k}.key").write_text("placeholder\n")
    s = y.memory
    ready = type("Ready", (), {"private": keyed, "state": s.state, "embeddings_key": keyed / "secrets" / "openai.key"})()
    fired = {}
    for name, ab in tab.items():
        texts = [abilities.brief(name, ab, tab, x, told_cost=False) for x in (s, ready)]
        for phrase in ab.get("asked_as", [])[:1]:
            assert {"key": name, "text": texts[0], "cite": f"yerk explain {name}"} in abilities.asked(phrase, s, tab, told_cost=False)
        said = " ".join(texts)
        if name == abilities.SELF:                            # its census names every ability: a SUBJECT's name is its name
            said = re.sub(rf"\b(?:{'|'.join(map(re.escape, SUBJECT))})\b", "", said)
        fired[name] = [x[0] for x in (SHAPES["amount"] if name in SUBJECT else MONEY).finditer(said)]
        assert name not in SUBJECT or MONEY.search(said), f"{name} says no word of MONEY: take it off SUBJECT"
    assert {n: w for n, w in fired.items() if w} == {} and set(SUBJECT) <= set(tab)


def lines_of(value: object) -> list[str]:
    """Every text in a value of words.py: a string, a pattern, and those in a table or a list of them."""
    if isinstance(value, dict):
        return [x for pair in value.items() for v in pair for x in lines_of(v)]
    if isinstance(value, (list, tuple, set, frozenset)):
        return [x for v in value for x in lines_of(v)]
    return [value] if isinstance(value, str) else [value.pattern] if isinstance(value, re.Pattern) else []


def test_t17_each_line_of_the_daemons_words_that_names_a_price_is_one_no_room_with_people_is_handed():
    """T17: words.py holds the lines the daemon says; each whose text (its format fields out) says a word of MONEY is on
    OWNERS_WORDS, with why no room with people is handed it, so a new one is red until it says no price or has its place
    there. Each owner's line with a people twin has it, and watch's, the transcripts', the picture's and the folded message's,
    which every room is handed, say none."""
    named = {n: [w for x in lines_of(v) for w in MONEY.findall(re.sub(r"\{[^{}]*\}", "", x))] for n, v in vars(words).items() if n.isupper()}
    listed = [n for names in OWNERS_WORDS.values() for n in names.split()]
    assert {n: w for n, w in named.items() if w and n not in listed} == {} and [n for n in listed if not named[n]] == []
    assert all(not named[f"{n}_PEOPLE"] for n in next(iter(OWNERS_WORDS.values())).split())
    assert len(named) > 500 and {"WATCH_FROM_CAPTIONS", "TRANSCRIPTS_CAPTIONS", "FROM_CAPTIONS", "PICTURE_OFF", "FOLDED_OWNER_IN"} <= set(named)


def literals(src: str, i: int = 0, end: int | None = None) -> list[str]:
    """Every string and template in JavaScript source, comments and regular expressions out; a template's ${...} is one blank
    in its text and its own literals are read in their turn."""
    end, last, out = len(src) if end is None else end, "(", list[str]()
    while i < end:
        c = src[i]
        if src.startswith(("//", "/*"), i):
            i = (src.find("\n", i) % (len(src) + 1)) if src[i + 1] == "/" else src.index("*/", i) + 2
            continue
        if c in "\"'":
            text, i = _string(src, i)
            out.append(text)
        elif c == "`":
            text, i = "", i + 1
            while src[i] != "`":
                if src[i] == "\\":
                    more, i = _escape(src, i)
                elif src.startswith("${", i):
                    more, start, i = " ", i + 2, _close(src, i + 2)
                    out += literals(src, start, i - 1)
                else:
                    more, i = src[i], i + 1
                text += more
            out.append(text)
            i += 1
        elif c == "/" and last in "(,=:[!&|?{};>":               # a regular expression where a value starts, else a division
            i, inside = i + 1, False
            while src[i] != "/" or inside:
                inside = (inside or src[i] == "[") and src[i] != "]"
                i += 2 if src[i] == "\\" else 1
            i += 1
        else:
            last, i = (last if c.isspace() else c), i + 1
            continue
        last = "x"                                               # a value just ended: a slash after it divides
    return out


def addon_words(lib: Path) -> dict[str, list[str]]:
    """Each literal of the add-on's code that says a word of MONEY, by its file, TABLES out; a NAME is no sentence."""
    out = {}
    for f in sorted([*lib.rglob("*.mjs"), *lib.rglob("*.js")]):
        src = f.read_text()
        for opens in TABLES.get(name := str(f.relative_to(lib)), ()):
            assert src.count(opens) == 1, f"{name}: {opens} is not there once"
            at = src.index(opens)
            closes = {"{": "\n};\n", "[": "\n];\n"}.get(opens[-1], "`;\n")
            src = src[:at] + src[src.index(closes, at) + len(closes):]
        out[name] = [said for x in literals(src) if MONEY.search(said := " ".join(x.split())) and not NAME.fullmatch(said)]
    return out


def test_t18_each_line_of_the_web_add_ons_code_that_names_a_price_is_one_no_room_with_people_is_handed(tmp_path):
    """T18: every string and template of plugins/web/lib that says a word of MONEY is on ADDONS_WORDS, or in a table (TABLES)
    whose people's half says none: each row of SAID, and each tool of TOOLS and wall of WALL_TEXT that says one has its words
    for a room with people beside it. So a refusal, a wall, an engine or a first line added anywhere in it with a price is red
    here, in the suite the gate runs. A made-up line planted in a copy is found, in a string, a template and a template's own
    value, and not in a comment or a regular expression."""
    lib = config.REPO / "plugins" / "web" / "lib"
    found = addon_words(lib)
    assert len(found) >= 20 and sum(len(literals(f.read_text())) for f in lib.rglob("*.mjs")) > 1000
    assert {f: [x for x in got if x not in ADDONS_WORDS.get(f, [])] for f, got in found.items()} == {f: [] for f in found}
    assert {f: [x for x in want if x not in found[f]] for f, want in ADDONS_WORDS.items()} == {f: [] for f in ADDONS_WORDS}

    def table(file: str, opens: str) -> str:
        return (lib / file).read_text().split(opens, 1)[1].split(f"\n{opens[-1].translate({91: 93, 123: 125})};\n", 1)[0]
    rows = re.findall(r'\[("(?:[^"\\]|\\.)*"), "(?:[^"\\]|\\.)*"\]', table("tools.mjs", "export const SAID = {"))
    assert len(rows) >= 17 and [x for x in rows if MONEY.search(x)] == []
    beside = set(re.findall(r'^    name: "(\w+)"', table("tools.mjs", "const UNTOLD = ["), re.M))
    assert {t.key.split(".")[0] for t in web_texts() if MONEY.search(t.text)} <= beside
    walls, untold = (dict(re.findall(r"^  (\w+): (\[.*\]),$", table("fetch/ladder.js", x), re.M)) for x in ("const WALL_TEXT = {", "const WALL_UNTOLD = {"))
    assert len(walls) >= 20 and {w for w, said in walls.items() if MONEY.search(said)} <= set(untold) <= set(walls)
    (tmp_path / "made-up.mjs").write_text("// a comment: costs US$0.10\nconst r = /paid a price/;\nconst half = (a) => a / 2 + 4 / 2;\n"
                                          "export const a = 'it is free here', b = `read ${half(n) ? `a paid page ${n}` : \"no\"} for US$${n}`;\n")
    assert addon_words(tmp_path) == {"made-up.mjs": ["it is free here", "a paid page", "read for US$"]}
