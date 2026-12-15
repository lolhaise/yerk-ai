"""A person in a room with people is never told what a call cost. The session start's PAID line rides a room that answers
the owner alone (config.owner_alone); a paid tool's answer to a room with people carries no `usd`, no price and no figure,
a gate's refusal among them, and says nothing of money in its place; an owner room's answers are as they were. The ledger
books every call the same either way. Every room, person, script and link here is made up."""
import asyncio
import json
import re
import shutil
import time
from pathlib import Path

from fake_channel import ConsoleChannel
from test_pictures import lent, lent_fake, lent_room, rows
from test_transcripts import PROFILE, VIDEO

from yerk_ai import config, context, memory, transcribe, transcripts, voice_note, watch, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE, OWNER_AUDIENCE, audience, owner_alone
from yerk_ai.daemon import Yerkd

ROOM, PERSON = "example-room", 31                    # PERSON: a made-up id, who the room with people answers besides the owner
WITH_PEOPLE = {"privacy": "family", "people": [PERSON]}
ON = "[limits]\nuncapped = true\n"                    # yerkd.toml's switch: an uncapped install
MONEY = re.compile(r"US\$|\$\s?\d|\busd\b|\bcosts?\b|\bprices?\b|\bpaid\b|\bspen[dt]s?\b|\bfree\b|\bdollars?\b|\bmoney\b", re.I)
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
    relay's length lifted, as every room's), with no PAID line in any part and no word of what a call cost in Yerk's own
    (the persona and rulebook are the layer's own files, sent as they are). The checkout's path, which the mechanics name, is
    where Yerk is and no word it says: here its folder is named for a cost."""
    monkeypatch.setattr(context, "REPO", here := Path("/srv/what-a-call-cost/yerk-ai"))
    parts = start(tmp_path, people=True)
    whole = "\n".join(parts.values())
    assert context.PAID not in whole and parts["mechanics"] == context.mechanics(True, False)
    assert parts["mechanics"] == context.mechanics(True).removesuffix("\n" + context.PAID)
    said = (parts["mechanics"] + parts["rules"]).replace(str(here), "")
    assert str(here) in parts["mechanics"]
    assert not re.search(r"`?usd`?|\bcosts?\b|US\$|US dollars|\bpaid call|\bprices?\b|money gates", said, re.I)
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

    def run_file(video, frames, root, hear, home=None, at=None):         # no frames: the transcript step alone, watch's own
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
