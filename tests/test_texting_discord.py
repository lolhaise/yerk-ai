"""Checks Discord direct messages, the first piece (BUILD 29): a Discord-only person on the reply list, the id put on it only on the
owner's yes to one naming card, one conversation read by the plug-in's dm.mjs into a DRY card in the [texting] report room and
nowhere else, the texting tool's `discord` op on the owner's own words, and nothing sent. dm.mjs is a made-up script here, run in
node's place; every person, name and id is made up, and each id is built, never written out."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import stat
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from yerk_ai import words
from yerk_ai.texting import discord as tdiscord, people

from test_gates import Rec
from test_texting_people import LIST, REPLY, daemon, write

C1, C2, C3 = "4" * 18, "5" * 19, "6" * 20          # conversation ids, built
M = ["7" * 17 + str(n) for n in range(1, 4)]        # message ids, built
NAME = "Sam Example"
READ = {"name": NAME, "messages": [
    {"id": M[0], "side": "them", "at": "2026-12-01T10:01:00.000Z", "text": "made-up words one", "attached": False},
    {"id": M[1], "side": "you", "at": "2026-12-01T10:02:00.000Z", "text": "made-up words two", "attached": True},
    {"id": M[2], "side": "them", "at": "2026-12-01T10:05:00.000Z", "text": "made-up words three", "attached": False}]}
FAKE_DM = """import json, sys, time
from pathlib import Path
here = Path(__file__).parent
with open(here / "argv.jsonl", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
a = json.loads((here / "answer.json").read_text())
time.sleep(a.get("sleep", 0))
print(json.dumps(a["name"] if "--name-only" in sys.argv else a["full"]))
"""


def fake_dm(tmp_path: Path, full: dict | None = None, sleep: float = 0) -> Path:
    (d := tmp_path / "plugin").mkdir(parents=True, exist_ok=True)
    (d / "dm.mjs").write_text(FAKE_DM)
    (d / "answer.json").write_text(json.dumps({"full": full or READ, "name": {"name": NAME}, "sleep": sleep}))
    return d / "dm.mjs"


def runs(dm: Path) -> list[list[str]]:
    f = dm.parent / "argv.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.is_file() else []


class Cards(Rec):
    """A room's channel that keeps each post and each edit."""

    def __init__(self) -> None:
        super().__init__()
        self.posts: list[str] = []

    async def send_text(self, room: str, text: str, key: str | None = None, inbound: str = "") -> list[str]:
        self.posts.append(text)
        return [f"card-{len(self.posts)}"]

    async def edit_post(self, room: str, mid: str, text: str) -> None:
        self.posts.append(f"edit {mid}: {text}")


TABLE = '[texting]\nmode = "dry"\nreport = "owner-room"\n'


def on(tmp_path: Path, table: str = TABLE, discord: str = 'mode = "dry"', full: dict | None = None):
    """The texting daemon with [texting.discord] (dm the made-up script), started as yerkd starts it, a card channel on each room."""
    dm = fake_dm(tmp_path, full)
    y, rooms, f, tool = daemon(tmp_path, table=table + (f'\n[texting.discord]\n{discord}\ndm = "{dm}"\n' if discord else ""))
    y.texting_to = y.texting_room(dict(y.conf.get("texting") or {}))
    chans = {n: Cards() for n in rooms}
    y.channels.update(chans)
    y.discord_start()
    if y.discord_reader is not None:
        y.discord_reader.node = sys.executable
    return y, rooms, f, tool, dm, chans


def card_of(got: dict, tz) -> str:
    def t(s: str) -> str:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(tz).strftime("%a %H:%M")
    ms = got["messages"]
    return "\n".join([f"DRY Discord · {got['name']} · {t(ms[-1]['at'])} · read",
                      *(f"> {m['side']} {t(m['at'])} {m['text']}" + (" [attached, not read]" if m["attached"] else "") for m in ms)])


# ---- D4: the reply list ------------------------------------------------------------------------------------------------------

def test_a_discord_only_person_loads_and_a_file_with_none_loads_as_before(tmp_path):
    before = people.load(write(tmp_path, LIST))
    assert all(p.discord == () for p in before.people.values())
    who = people.load(write(tmp_path, LIST + f'\n[people.dana]\nfirst = "Dana"\ndiscord = ["{C1}", "{C2}"]\n'))
    dana = who.people["dana"]
    assert dana.handles == () and dana.discord == (C1, C2) and dana.first == "Dana" and not dana.release
    assert who.by_discord(C1) is dana and who.by_discord(C2) is dana and who.by_discord(C3) is None and who.by_discord("") is None
    assert {k: p for k, p in who.people.items() if k != "dana"} == before.people
    assert who.by_handle("") is None and all(who.by_handle(h) is not dana for h in ("", C1, "+15550000101"))
    both = people.load(write(tmp_path, LIST.replace('handles = ["+15550000102"]', f'handles = ["+15550000102"]\ndiscord = ["{C3}"]')))
    assert both.people["beta"].handles == ("+15550000102",) and both.by_discord(C3) is both.people["beta"]


@pytest.mark.parametrize("bad", ['discord = ["12345"]', f'discord = ["{C3}1"]', f'discord = "{C1}"', 'discord = [12345]',
                                 f'discord = [" {C1}"]', 'discord = []', f'handles = []\ndiscord = ["{C2}x"]',
                                 f'discord = ["{C1}"]\nhandles = "+15550000103"'])
def test_a_bad_discord_id_fails_the_load_naming_the_key(tmp_path, bad):
    with pytest.raises(ValueError, match="people.casey"):
        people.load(write(tmp_path, LIST + f'\n[people.casey]\n{bad}\n'))


def test_an_id_under_two_people_fails_the_load_naming_the_second(tmp_path):
    with pytest.raises(ValueError, match=r"people\.casey: discord"):
        people.load(write(tmp_path, LIST + f'\n[people.dana]\ndiscord = ["{C1}"]\n\n[people.casey]\ndiscord = ["{C2}", "{C1}"]\n'))


def test_add_discord_writes_as_change_writes_and_a_refusal_keeps_every_byte(tmp_path):
    f = write(tmp_path, REPLY)
    log = f.parent / people.LOG
    ok, line = people.add_discord(f, "dana", "  Dana ", C1, "owner-room card:card-1 2026-12-06")
    assert (ok, line) == (True, words.DISCORD_ADDED.format(first="Dana"))
    assert stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(log.stat().st_mode) == 0o600
    who = people.load(f, sheets=False)
    assert who.people["dana"] == people.Person("dana", "Dana", (), "", False, (C1,))
    assert f.read_text().startswith(REPLY) and "# kept as written" in f.read_text()
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["person"] == "dana" and rows[0]["op"] == "discord" and rows[0]["source"].startswith("owner-room card:")
    assert C1 not in log.read_text() and "Dana" not in log.read_text()
    ok, _ = people.add_discord(f, "alex", "ignored", C2, "s")                 # a person with handles: the id beside them
    alex = people.load(f, sheets=False).people["alex"]
    assert ok and alex.discord == (C2,) and alex.handles == ("+15550000101",) and alex.first == "Alex"
    ok, _ = people.add_discord(f, "alex", "Alex", C3, "s")
    assert ok and people.load(f, sheets=False).people["alex"].discord == (C2, C3)
    kept, n = f.read_bytes(), len(log.read_text().splitlines())
    for key, first, conv, want in (("dana", "Dana", C1, words.DISCORD_SAME.format(first="Dana")),
                                   ("beta", "Beta", C1, words.DISCORD_TAKEN.format(key="dana")),
                                   ("Dana", "Dana", "9" * 18, words.DISCORD_BAD_ADD), ("dana", "", "9" * 18, words.DISCORD_BAD_ADD),
                                   ("dana", "Dana", "9" * 16, words.DISCORD_BAD_ADD), ("dana", "Dana", f"https://x/{C1}", words.DISCORD_BAD_ADD),
                                   ("dana", "x" * 41, "9" * 18, words.DISCORD_BAD_ADD)):
        assert people.add_discord(f, key, first, conv, "s") == (False, want), (key, first)
    assert f.read_bytes() == kept and len(log.read_text().splitlines()) == n
    (tmp_path / "two").mkdir()
    g = write(tmp_path / "two", REPLY.replace('release = false\n', f'release = false\ndiscord = [\n  "{C1}",\n]\n'))   # over two lines
    held = g.read_bytes()
    assert people.add_discord(g, "beta", "Beta", C2, "s") == (False, words.TEXTING_UNREAD.format(file="people.toml"))
    assert g.read_bytes() == held and not (g.parent / people.LOG).exists()


def test_a_discord_only_person_is_never_taken_off_an_imessage_row(tmp_path):
    from yerk_ai.texting import intake
    who = people.load(write(tmp_path, REPLY + f'\n[people.dana]\nfirst = "Dana"\ndiscord = ["{C1}"]\n'), sheets=False)

    class Rows:
        def inbound_open(self, room):
            return [{"channel": "imessage:dana", "sender": "dana", "message_id": "g1", "created": 1.0}]
    took = intake.Intake.__new__(intake.Intake)
    took.people, took.ledger, took.clock, took.bursts = who, Rows(), lambda: 5.0, {}
    took.recover()
    assert took.bursts == {}


# ---- D5, D6: the settings, the reader, the card -------------------------------------------------------------------------------

def test_the_settings_run_dry_with_a_dm_alone_and_refuse_live(tmp_path):
    dm = tmp_path / "dm.mjs"
    assert tdiscord.settings({}) == tdiscord.settings({"discord": {"mode": "off", "dm": str(dm)}}) == (None, "")
    assert tdiscord.settings({"discord": {"mode": "dry"}}) == (None, "")
    assert tdiscord.settings({"mode": "live", "discord": {"mode": "dry", "dm": str(dm)}}) == (dm, "")
    assert tdiscord.settings({"discord": {"mode": "live", "dm": str(dm)}}) == (None, words.DISCORD_LIVE)
    assert tdiscord.settings({"discord": {"mode": "on", "dm": str(dm)}}) == (None, words.DISCORD_MODE.format(mode="on"))


def test_the_reader_runs_dm_with_the_id_alone_and_takes_its_answer_in_its_own_shape(tmp_path):
    dm = fake_dm(tmp_path)
    r = tdiscord.Reader(dm, node=sys.executable)
    got = asyncio.run(r.read(C1))
    assert got["name"] == NAME and [m["id"] for m in got["messages"]] == M and got["messages"][1]["attached"] is True
    assert asyncio.run(r.read(C1, name_only=True)) == {"name": NAME}
    for bad in ("12", C1 + "x", f"https://discord.com/channels/@me/{C1}", "9" * 21, "--name-only"):
        assert asyncio.run(r.read(bad)) == {"refused": "args"}
    assert runs(dm) == [["read", C1], ["read", C1, "--name-only"]]
    for out, want in (({"refused": "held"}, {"refused": "held"}), ({"refused": "page said hi"}, {"refused": "answer"}),
                      ({"name": NAME, "messages": []}, {"refused": "answer"}), ([1], {"refused": "answer"}),
                      ({"name": NAME, "messages": [{**READ["messages"][0], "side": "me"}]}, {"refused": "answer"}),
                      ({"name": NAME, "messages": [{**READ["messages"][0], "at": "2026-12-01T10:01:00"}]}, {"refused": "answer"})):
        assert tdiscord.shape(json.dumps(out), False) == want, out
    slow = tdiscord.Reader(fake_dm(tmp_path / "slow", sleep=5), node=sys.executable, timeout=0.5)
    assert asyncio.run(slow.read(C1)) == {"refused": "timeout"}


def test_the_card_is_pinned_whole(tmp_path):
    got = tdiscord.shape(json.dumps(READ), False)
    assert tdiscord.card(got, ZoneInfo("UTC")) == (
        "DRY Discord · Sam Example · Tue 10:05 · read\n"
        "> them Tue 10:01 made-up words one\n"
        "> you Tue 10:02 made-up words two [attached, not read]\n"
        "> them Tue 10:05 made-up words three")


def test_the_module_names_nothing_that_sends():
    src = Path(tdiscord.__file__).read_text()
    assert not re.search(r"sender|hands|queued", src, re.I)


# ---- D7: the naming card and the owner's word on it ---------------------------------------------------------------------------

def test_the_naming_card_asks_once_and_only_the_owners_yes_to_that_card_writes_reads_and_shows(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    y, rooms, f, tool, dm, chans = on(tmp_path)
    kept = f.read_bytes()
    got = asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))
    assert got == {"ok": True, "line": words.DISCORD_ASKED.format(room="owner-room")}
    assert chans["owner-room"].posts == ["DRY Discord · Sam Example · read this conversation as Dana's? reply: yes · no"]
    assert runs(dm) == [["read", C1, "--name-only"]] and f.read_bytes() == kept and not (f.parent / people.LOG).exists()
    mid = "card-1"
    # not taken: another card's reply, no reply, a person's, another room's, a word that is no answer
    for room, sender, text, ref in (("owner-room", "owner", "yes", "card-9"), ("owner-room", "owner", "yes", None),
                                    ("owner-room", "alex", "yes", mid), ("example-room", "owner", "yes", mid),
                                    ("owner-room", "owner", "maybe later", mid)):
        assert asyncio.run(y.texting_word(room, sender, text, ref)) is False, (room, sender, text, ref)
    assert f.read_bytes() == kept and runs(dm) == [["read", C1, "--name-only"]] and len(chans["owner-room"].posts) == 1
    assert asyncio.run(y.texting_word("owner-room", "owner", "Yes.", mid)) is True
    assert people.load(f, sheets=False).people["dana"].discord == (C1,)
    assert runs(dm) == [["read", C1, "--name-only"], ["read", C1]]
    assert chans["owner-room"].posts[1:] == [f"edit {mid}: DRY Discord · Sam Example · Dana's now", card_of(READ, y.memory.tz)]
    assert all(not c.posts for n, c in chans.items() if n != "owner-room")
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", mid)) is False            # answered once: gone from memory
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("texting discord:")]
    assert said == ["texting discord: dana, naming, read", "texting discord: dana, 3 message(s), read"]
    assert not any(re.search(r"\d{5}|Sam|Example|made-up", x) for x in said)


def test_the_approval_word_is_a_yes_and_no_or_skip_writes_nothing(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))
    assert asyncio.run(y.texting_word("owner-room", "owner", f"{y.gates.word} it", "card-1")) is True
    assert people.load(f, sheets=False).people["dana"].discord == (C1,)
    for word in ("no", "Skip"):
        kept, n = f.read_bytes(), len(chans["owner-room"].posts)
        out = asyncio.run(y.control({"discord": {"key": "erin", "first": "Erin", "id": C2}}))
        assert out["ok"], out
        mid = f"card-{n + 1}"
        assert asyncio.run(y.texting_word("owner-room", "owner", word, mid)) is True
        assert f.read_bytes() == kept and "erin" not in people.load(f, sheets=False).people
        assert chans["owner-room"].posts[-1] == f"edit {mid}: DRY Discord · Sam Example · not added, nothing written"
        assert runs(dm)[-1] == ["read", C2, "--name-only"]


def test_the_control_refuses_a_bad_ask_a_taken_id_and_an_id_on_file_with_nothing_run(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    for req in ({"key": "Dana", "first": "Dana", "id": C1}, {"key": "dana", "first": "", "id": C1}, {"key": "dana", "first": "Dana", "id": "12"},
                {"key": "dana", "first": "Dana", "id": f"/channels/@me/{C1}"}):
        assert asyncio.run(y.control({"discord": req})) == {"ok": False, "line": words.DISCORD_BAD_ADD}
    people.add_discord(f, "beta", "Beta", C1, "s")
    assert asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}})) == {
        "ok": False, "line": words.DISCORD_TAKEN.format(key="beta")}
    assert asyncio.run(y.control({"discord": {"key": "beta", "first": "Beta", "id": C1}})) == {
        "ok": False, "line": words.DISCORD_SAME.format(first="Beta")}
    assert runs(dm) == [] and not chans["owner-room"].posts
    off, *_ = on(tmp_path / "off", discord="")
    assert asyncio.run(off.control({"discord": {"key": "dana", "first": "Dana", "id": C1}})) == {"ok": False, "line": words.DISCORD_OFF}


def test_the_cli_reads_the_id_from_stdin_alone_and_never_prints_it(tmp_path, monkeypatch, capsys):
    import io

    from yerk_ai import cli
    sent = []
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60: sent.append(payload) or {"ok": True, "line": "asked"})
    monkeypatch.setattr(sys, "stdin", io.StringIO(C1 + "\n"))
    assert cli.main(["texting", "discord-add", "dana", "--first", "Dana", "--state", str(tmp_path)]) == 0
    assert sent == [{"discord": {"key": "dana", "first": "Dana", "id": C1}}] and C1 not in capsys.readouterr().out
    for argv, stdin in ((["texting", "discord-add", "dana", "--first", "Dana"], "12\n"), (["texting", "discord-add", "dana"], C1),
                        (["texting", "discord-add", "--first", "Dana"], C1)):
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        assert cli.main([*argv, "--state", str(tmp_path)]) == 2
    with pytest.raises(SystemExit):
        cli.main(["texting", "discord-add", "dana", C1, "--first", "Dana"])                   # never an argument
    assert len(sent) == 1


# ---- D5, D6: only report, only dry --------------------------------------------------------------------------------------------

def test_live_is_refused_at_the_start_and_texting_mode_is_untouched(tmp_path, caplog):
    y, rooms, f, tool, dm, chans = on(tmp_path, discord='mode = "live"')
    assert y.discord_reader is None and y.discord_to == ""
    assert [r.getMessage() for r in caplog.records if "texting.discord" in r.getMessage()] == [f"texting: {words.DISCORD_LIVE}"]
    assert y.conf["texting"]["mode"] == "dry"
    assert asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}})) == {"ok": False, "line": words.DISCORD_OFF}
    assert runs(dm) == []


def test_cards_go_to_report_alone_even_while_texting_shows_its_own_elsewhere(tmp_path):
    table = '[texting]\nmode = "dry"\nreport = "owner-room"\ndry_report = "example-room"\n'
    y, rooms, f, tool, dm, chans = on(tmp_path, table=table)
    assert (y.texting_to, y.discord_to) == ("example-room", "owner-room")
    people.add_discord(f, "dana", "Dana", C1, "s")
    assert asyncio.run(y.discord_read("dana", C1)) == "read"
    assert chans["owner-room"].posts == [card_of(READ, y.memory.tz)] and not chans["example-room"].posts and not chans["person-room"].posts
    assert asyncio.run(y.texting_show("person-room", "x")) == ""
    person = '[texting]\nmode = "dry"\nreport = "person-room"\n'
    p, *_ = on(tmp_path / "p", table=person)
    assert p.discord_reader is None and p.discord_to == ""


# ---- D8: the texting tool's discord op ----------------------------------------------------------------------------------------

def test_the_op_reads_only_on_the_owners_words_and_answers_one_fixed_line(tmp_path):
    from yerk_ai.room import Inbound
    y, rooms, f, tool, dm, chans = on(tmp_path)
    people.add_discord(f, "dana", "Dana", C1, "s")
    order = "read my Discord with Dana"
    rooms["owner-room"].inflight = [Inbound("m1", "owner", order)]
    assert tool("owner-room", "discord", "dana") == {"ok": False, "line": words.TEXTING_NOT_SAID}
    rooms["owner-room"].inflight = [Inbound("m1", "alex", order)]
    assert tool("owner-room", "discord", "dana", said=order) == {"ok": False, "line": words.TEXTING_NOT_SAID}
    assert runs(dm) == [] and not chans["owner-room"].posts
    rooms["owner-room"].inflight = [Inbound("m2", "owner", order)]
    got = tool("owner-room", "discord", "dana", said=order)
    assert got == {"ok": True, "line": words.DISCORD_TOOL["read"]}
    assert not re.search(r"\d{5}|Sam|Example|made-up|Dana", json.dumps(got))
    assert runs(dm) == [["read", C1]] and chans["owner-room"].posts == [card_of(READ, y.memory.tz)]
    for person in ("zed", "alex"):                                                  # unlisted; listed with no conversation
        assert tool("owner-room", "discord", person, said=order) == {"ok": False, "line": words.DISCORD_TOOL["none"]}
    assert runs(dm) == [["read", C1]]
    rooms["example-room"].inflight = [Inbound("m3", "owner", order)]
    assert tool("example-room", "discord", "dana", said=order) == {"ok": False, "line": words.TEXTING_WHERE.format(room="owner-room")}
    assert tool("person-room", "discord", "dana", said=order) == {"ok": False, "line": words.TEXTING_ONLY}
    assert runs(dm) == [["read", C1]] and len(chans["owner-room"].posts) == 1
    off, offrooms, offf, offtool, offdm, _ = on(tmp_path / "off", discord="")
    people.add_discord(offf, "dana", "Dana", C1, "s")
    offrooms["owner-room"].inflight = [Inbound("m4", "owner", order)]
    assert offtool("owner-room", "discord", "dana", said=order) == {"ok": False, "line": words.DISCORD_TOOL["none"]}
    assert runs(offdm) == []


def test_a_refused_read_says_why_in_report_alone_and_the_tool_line_stays_fixed(tmp_path):
    from yerk_ai.room import Inbound
    y, rooms, f, tool, dm, chans = on(tmp_path, full={"refused": "not-two"})
    people.add_discord(f, "dana", "Dana", C1, "s")
    rooms["owner-room"].inflight = [Inbound("m1", "owner", "read my Discord with Dana")]
    assert tool("owner-room", "discord", "dana", said="read my Discord with Dana") == {"ok": False, "line": words.DISCORD_TOOL["refused"]}
    assert chans["owner-room"].posts == [words.DISCORD_NOT_READ.format(why=words.DISCORD_WHY["not-two"])]


def test_help_and_ops_name_the_op(tmp_path):
    assert "`discord`" in words.TEXTING_HELP and "discord" in words.TEXTING_OPS
    y, rooms, f, tool, dm, chans = on(tmp_path)
    assert tool("owner-room", "help") == {"ok": True, "line": words.TEXTING_HELP}
