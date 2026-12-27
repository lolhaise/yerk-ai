"""Checks Discord direct messages, the first piece (BUILD 29): the Discord list, a file of its own that a conversation goes on only on
the owner's yes to one naming card, the reply list never written, one conversation read by the plug-in's dm.mjs into a DRY card in
the [texting] report room and nowhere else, the texting tool's `discord` op on the owner's own words, and nothing sent. dm.mjs is a
made-up script here, run in node's place; every person, name and id is made up, and each id is built, never written out."""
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

from helpers import wrote
from test_gates import Rec
from test_texting_people import daemon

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


def again(y, chans: dict):
    """The daemon made again on the same private and state folders (a restart), set up as on() sets one up, its rooms' channels
    the same Cards, so its posts keep counting."""
    from yerk_ai.daemon import Yerkd
    z = Yerkd(y.private, y.state)
    z.room_confs["owner-room"] = dict(z.room_confs["example-room"])
    z.room_confs["person-room"] = {**z.room_confs["example-room"], "privacy": "family", "people": [31]}
    for n in chans:
        z.add_room(n, Rec())
    z.texting_to = z.texting_room(dict(z.conf.get("texting") or {}))
    z.channels.update(chans)
    z.discord_start()
    if z.discord_reader is not None:
        z.discord_reader.node = sys.executable
    return z


def reply(f: Path) -> tuple[bytes, int]:
    """The reply list as it is on disk: its bytes and its mtime, which nothing of Discord's ever changes."""
    return f.read_bytes(), f.stat().st_mtime_ns


def card_of(got: dict, tz) -> str:
    def t(s: str) -> str:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(tz).strftime("%a %H:%M")
    ms = got["messages"]
    return "\n".join([f"DRY Discord · {got['name']} · {t(ms[-1]['at'])} · read",
                      *(f"> {m['side']} {t(m['at'])} {m['text']}" + (" [attached, not read]" if m["attached"] else "") for m in ms)])


# ---- F1 (the fix round): the Discord list, a file of its own; the reply list is never written --------------------------------

def dlist(tmp_path: Path, text: str, mode: int = 0o600) -> Path:
    (d := tmp_path / "texting").mkdir(parents=True, exist_ok=True)
    (f := d / "discord.toml").write_text(text)
    f.chmod(mode)
    return f


ONE = f'[conversations.dana]\nfirst = "Dana"\nids = ["{C1}"]\n# kept as written\n'


def test_the_discord_list_absent_is_empty_and_loads_by_key_with_the_whole_id(tmp_path):
    assert tdiscord.load(tmp_path / "texting" / "discord.toml") == {}
    assert tdiscord.list_path(tmp_path, {}) == tmp_path / "texting" / "discord.toml"
    assert tdiscord.list_path(tmp_path, {"discord": {"list": "elsewhere/d.toml"}}) == tmp_path / "elsewhere" / "d.toml"
    got = tdiscord.load(dlist(tmp_path, ONE + f'\n[conversations.erin-2]\nfirst = "  Erin   B "\nids = ["{C2}", "{C3}"]\n'))
    assert got == {"dana": tdiscord.Conversations("dana", "Dana", (C1,)), "erin-2": tdiscord.Conversations("erin-2", "Erin B", (C2, C3))}
    assert tdiscord.by_id(got, C1) is got["dana"] and tdiscord.by_id(got, C3) is got["erin-2"]
    for no in ("", C1[:-1], C1 + "4", "x" + C1, None):
        assert tdiscord.by_id(got, no) is None, no


def test_a_discord_list_others_can_read_is_refused(tmp_path):
    with pytest.raises(ValueError, match="discord.toml must be 0600"):
        tdiscord.load(dlist(tmp_path, ONE, 0o644))


@pytest.mark.parametrize("bad, key", [(f'[conversations.Dana]\nfirst = "D"\nids = ["{C1}"]\n', "Dana"),
                                      (f'[conversations."a b"]\nfirst = "D"\nids = ["{C1}"]\n', "a b"),
                                      ('[conversations.dana]\nfirst = "D"\nids = ["12345"]\n', "dana"),
                                      (f'[conversations.dana]\nfirst = "D"\nids = ["{C3}1"]\n', "dana"),
                                      (f'[conversations.dana]\nfirst = "D"\nids = "{C1}"\n', "dana"),
                                      ('[conversations.dana]\nfirst = "D"\nids = []\n', "dana"),
                                      (f'[conversations.dana]\nids = ["{C1}"]\n', "dana"),
                                      (f'[conversations.dana]\nfirst = "D"\nids = ["{C1}"]\n\n[conversations.erin]\nfirst = "E"\nids = ["{C2}", "{C1}"]\n', "erin")])
def test_a_bad_key_a_bad_id_or_an_id_under_two_keys_fails_the_load_naming_the_key_never_the_id(tmp_path, bad, key):
    with pytest.raises(ValueError, match=re.escape(f"conversations.{key}")) as e:
        tdiscord.load(dlist(tmp_path, bad))
    assert not re.search(r"\d{5}", str(e.value))


def test_add_writes_0600_reads_back_and_logs_one_line_with_no_id_and_no_name(tmp_path):
    f = tmp_path / "texting" / "discord.toml"
    log = f.parent / tdiscord.LOG
    assert tdiscord.add(f, "dana", "  Dana ", C1, "owner-room card:card-1 2026-12-06") == (True, words.DISCORD_ADDED.format(first="Dana"))
    assert stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(log.stat().st_mode) == 0o600
    assert f.read_text() == f'[conversations.dana]\nfirst = "Dana"\nids = ["{C1}"]\n'
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(rows) == 1 and set(rows[0]) == {"at", "key", "what", "source", "before", "after"}
    assert (rows[0]["key"], rows[0]["what"], rows[0]["source"]) == ("dana", "a conversation added", "owner-room card:card-1 2026-12-06")
    assert C1 not in log.read_text() and "Dana" not in log.read_text()
    assert tdiscord.add(f, "dana", "ignored", C2, "s") == (True, words.DISCORD_ADDED.format(first="Dana"))   # beside the first
    assert tdiscord.add(f, "erin", "Erin", C3, "s")[0] and tdiscord.load(f) == {
        "dana": tdiscord.Conversations("dana", "Dana", (C1, C2)), "erin": tdiscord.Conversations("erin", "Erin", (C3,))}
    kept, mtime, n = f.read_bytes(), f.stat().st_mtime_ns, len(log.read_text().splitlines())
    for key, first, conv, want in (("dana", "Dana", C1, words.DISCORD_SAME.format(first="Dana")),
                                   ("beta", "Beta", C1, words.DISCORD_TAKEN.format(key="dana")),
                                   ("Dana", "Dana", "9" * 18, words.DISCORD_BAD_ADD), ("dana", "", "9" * 18, words.DISCORD_BAD_ADD),
                                   ("dana", "Dana", "9" * 16, words.DISCORD_BAD_ADD), ("dana", "Dana", f"https://x/{C1}", words.DISCORD_BAD_ADD),
                                   ("dana", "x" * 41, "9" * 18, words.DISCORD_BAD_ADD)):
        assert tdiscord.add(f, key, first, conv, "s") == (False, want), (key, first)
    assert (f.read_bytes(), f.stat().st_mtime_ns, len(log.read_text().splitlines())) == (kept, mtime, n)
    g = dlist(tmp_path / "keep", ONE, 0o600)
    assert tdiscord.add(g, "erin", "Erin", C2, "s")[0] and g.read_text().startswith(ONE + "\n[conversations.erin]\n")


@pytest.mark.parametrize("text", [ONE.replace("[conversations.dana]", "[conversations.dana]   # a made-up note"),
                                  ONE.replace("[conversations.dana]", '[conversations."dana"]'),
                                  ONE.replace(f'ids = ["{C1}"]', f'ids = [\n  "{C1}",\n]'),
                                  f'[conversations]\ndana = {{ first = "Dana", ids = ["{C1}"] }}\n'])
def test_the_candidate_is_proven_before_the_write_so_a_header_not_to_the_letter_is_refused_with_nothing_written(tmp_path, text):
    f = dlist(tmp_path, text)
    kept, mtime = f.read_bytes(), f.stat().st_mtime_ns
    assert tdiscord.add(f, "dana", "Dana", C2, "s") == (False, words.DISCORD_UNWRITTEN.format(file="discord.toml", key="dana"))
    assert (f.read_bytes(), f.stat().st_mtime_ns) == (kept, mtime) and not (f.parent / tdiscord.LOG).exists()
    assert tdiscord.load(f)["dana"].ids == (C1,)


def test_a_candidate_that_does_not_load_is_never_written(tmp_path):
    f = dlist(tmp_path, f'conversations = {{ dana = {{ first = "Dana", ids = ["{C1}"] }} }}\n')   # a new key's table cannot follow
    kept, mtime = f.read_bytes(), f.stat().st_mtime_ns
    assert tdiscord.add(f, "erin", "Erin", C2, "s") == (False, words.DISCORD_UNWRITTEN.format(file="discord.toml", key="erin"))
    assert (f.read_bytes(), f.stat().st_mtime_ns) == (kept, mtime) and tdiscord.load(f)["dana"].ids == (C1,)
    assert not (f.parent / tdiscord.LOG).exists()


def test_a_candidate_that_loads_but_is_not_what_was_wanted_is_never_written(tmp_path, monkeypatch):
    f = dlist(tmp_path, ONE)
    kept, mtime = f.read_bytes(), f.stat().st_mtime_ns
    monkeypatch.setattr(tdiscord, "added", lambda text, key, first, conv, there:      # loads, but holds another id than the one asked
                        f'{text}\n[conversations.{key}]\nfirst = "{first}"\nids = ["{C3}"]\n')
    assert tdiscord.add(f, "erin", "Erin", C2, "s") == (False, words.DISCORD_UNWRITTEN.format(file="discord.toml", key="erin"))
    assert (f.read_bytes(), f.stat().st_mtime_ns) == (kept, mtime) and not (f.parent / tdiscord.LOG).exists()


def test_two_adds_at_once_are_one_after_the_other_and_both_land(tmp_path, monkeypatch):
    import threading
    import time
    real = tdiscord.write_private

    def slow(path, data, mode=0o600):
        time.sleep(0.3)
        return real(path, data, mode)
    monkeypatch.setattr(tdiscord, "write_private", slow)
    f = tmp_path / "texting" / "discord.toml"
    got: list[tuple[bool, str]] = []
    ts = [threading.Thread(target=lambda k=k, c=c: got.append(tdiscord.add(f, k, k.title(), c, "s"))) for k, c in (("dana", C1), ("erin", C2))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert [ok for ok, _ in got] == [True, True] and set(tdiscord.load(f)) == {"dana", "erin"}
    assert len((f.parent / tdiscord.LOG).read_text().splitlines()) == 2


def test_a_write_that_lands_wrong_is_put_back_byte_for_byte(tmp_path, monkeypatch):
    real = tdiscord.write_private
    for text in (ONE, None):
        f = dlist(tmp_path / str(text is None), text) if text else tmp_path / "new" / "texting" / "discord.toml"
        kept = f.read_bytes() if text else None
        landed = []

        def wrong(path, data, mode=0o600):
            landed.append(data)
            return real(path, (data.replace(C2, C3) if isinstance(data, str) and not landed[1:] else data), mode)
        monkeypatch.setattr(tdiscord, "write_private", wrong)
        assert tdiscord.add(f, "dana", "Dana", C2, "s") == (False, words.TEXTING_UNREAD.format(file="discord.toml"))
        assert (f.read_bytes() if text else f.exists()) == (kept if text else False)
        assert not (f.parent / tdiscord.LOG).exists()
        monkeypatch.setattr(tdiscord, "write_private", real)


def test_a_list_that_does_not_load_writes_nothing_and_says_why(tmp_path):
    f = dlist(tmp_path, ONE + f'\n[conversations.erin]\nfirst = "E"\nids = ["{C1}"]\n')
    kept = f.read_bytes()
    ok, line = tdiscord.add(f, "zoe", "Zoe", C3, "s")
    assert not ok and line.startswith(words.DISCORD_LIST_BAD.format(why="")) and "conversations.erin" in line
    assert f.read_bytes() == kept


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
    kept = reply(f)
    got = asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))
    assert got == {"ok": True, "line": words.DISCORD_ASKED.format(room="owner-room")}
    assert chans["owner-room"].posts == ["DRY Discord · Sam Example · read this conversation as Dana's? reply: yes · no"]
    assert runs(dm) == [["read", C1, "--name-only"]] and reply(f) == kept and not y.discord_list.exists()
    mid = "card-1"
    # not taken: another card's reply, no reply, a person's, another room's, a word that is no answer
    for room, sender, text, ref in (("owner-room", "owner", "yes", "card-9"), ("owner-room", "owner", "yes", None),
                                    ("owner-room", "alex", "yes", mid), ("example-room", "owner", "yes", mid),
                                    ("owner-room", "owner", "maybe later", mid)):
        assert asyncio.run(y.texting_word(room, sender, text, ref)) is False, (room, sender, text, ref)
    assert reply(f) == kept and not y.discord_list.exists() and runs(dm) == [["read", C1, "--name-only"]] and len(chans["owner-room"].posts) == 1
    assert asyncio.run(y.texting_word("owner-room", "owner", "Yes.", mid)) is True
    assert tdiscord.load(y.discord_list) == {"dana": tdiscord.Conversations("dana", "Dana", (C1,))} and reply(f) == kept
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
    assert tdiscord.load(y.discord_list)["dana"].ids == (C1,)
    for word in ("no", "Skip"):
        kept, n = y.discord_list.read_bytes(), len(chans["owner-room"].posts)
        out = asyncio.run(y.control({"discord": {"key": "erin", "first": "Erin", "id": C2}}))
        assert out["ok"], out
        mid = f"card-{n + 1}"
        assert asyncio.run(y.texting_word("owner-room", "owner", word, mid)) is True
        assert y.discord_list.read_bytes() == kept and "erin" not in tdiscord.load(y.discord_list)
        assert chans["owner-room"].posts[-1] == f"edit {mid}: DRY Discord · Sam Example · not added, nothing written"
        assert runs(dm)[-1] == ["read", C2, "--name-only"]


def test_the_control_refuses_a_bad_ask_a_taken_id_and_an_id_on_file_with_nothing_run(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    for req in ({"key": "Dana", "first": "Dana", "id": C1}, {"key": "dana", "first": "", "id": C1}, {"key": "dana", "first": "Dana", "id": "12"},
                {"key": "dana", "first": "Dana", "id": f"/channels/@me/{C1}"}):
        assert asyncio.run(y.control({"discord": req})) == {"ok": False, "line": words.DISCORD_BAD_ADD}
    tdiscord.add(y.discord_list, "beta", "Beta", C1, "s")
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
    tdiscord.add(y.discord_list, "dana", "Dana", C1, "s")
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
    tdiscord.add(y.discord_list, "dana", "Dana", C1, "s")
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
    tdiscord.add(off.discord_list, "dana", "Dana", C1, "s")
    offrooms["owner-room"].inflight = [Inbound("m4", "owner", order)]
    assert offtool("owner-room", "discord", "dana", said=order) == {"ok": False, "line": words.DISCORD_TOOL["none"]}
    assert runs(offdm) == []


def test_a_refused_read_says_why_in_report_alone_and_the_tool_line_stays_fixed(tmp_path):
    from yerk_ai.room import Inbound
    y, rooms, f, tool, dm, chans = on(tmp_path, full={"refused": "not-two"})
    tdiscord.add(y.discord_list, "dana", "Dana", C1, "s")
    rooms["owner-room"].inflight = [Inbound("m1", "owner", "read my Discord with Dana")]
    assert tool("owner-room", "discord", "dana", said="read my Discord with Dana") == {"ok": False, "line": words.DISCORD_TOOL["refused"]}
    assert chans["owner-room"].posts == [words.DISCORD_NOT_READ.format(why=words.DISCORD_WHY["not-two"])]


def test_help_and_ops_name_the_op(tmp_path):
    assert "`discord`" in words.TEXTING_HELP and "discord" in words.TEXTING_OPS
    y, rooms, f, tool, dm, chans = on(tmp_path)
    assert tool("owner-room", "help") == {"ok": True, "line": words.TEXTING_HELP}


# ---- F1: the reply list is never written; a Discord list that does not load turns Discord off alone ---------------------------

def test_the_reply_list_is_never_written_by_discord_add_a_yes_a_no_the_op_or_a_refused_add(tmp_path):
    from yerk_ai.room import Inbound
    y, rooms, f, tool, dm, chans = on(tmp_path)
    kept = reply(f)
    every = sorted(x.relative_to(f.parent) for x in f.parent.rglob("*"))
    asyncio.run(y.control({"discord": {"key": "alex", "first": "Alex", "id": C1}}))      # a key on the reply list too
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1")) is True
    asyncio.run(y.control({"discord": {"key": "erin", "first": "Erin", "id": C2}}))
    assert asyncio.run(y.texting_word("owner-room", "owner", "no", "card-4")) is True
    assert asyncio.run(y.control({"discord": {"key": "beta", "first": "Beta", "id": C1}}))["ok"] is False
    assert tdiscord.add(y.discord_list, "beta", "Beta", C1, "s")[0] is False
    rooms["owner-room"].inflight = [Inbound("m1", "owner", "read my Discord with Alex")]
    assert tool("owner-room", "discord", "alex", said="read my Discord with Alex") == {"ok": True, "line": words.DISCORD_TOOL["read"]}
    assert reply(f) == kept and tdiscord.load(y.discord_list) == {"alex": tdiscord.Conversations("alex", "Alex", (C1,))}
    assert sorted(x.relative_to(f.parent) for x in f.parent.rglob("*")) == sorted([*every, Path("discord.toml"), Path("discord.log")])
    assert not (f.parent / people.LOG).exists()


@pytest.mark.parametrize("bad, mode", [(ONE, 0o644), (f'[conversations.dana]\nfirst = "D"\nids = ["{C1}x"]\n', 0o600)])
def test_a_discord_list_that_does_not_load_turns_discord_off_with_one_line_and_texting_starts_as_before(tmp_path, caplog, bad, mode):
    y0, *_ = on(tmp_path / "good")
    t = y0.texting()
    want = (y0.texting_to, [type(c).__name__ for c in t])
    for c in t:
        c.close()
    (tmp_path / "bad").mkdir()
    priv = tmp_path / "bad" / "private" / "texting"
    priv.mkdir(parents=True)
    (priv / "discord.toml").write_text(bad)
    (priv / "discord.toml").chmod(mode)
    caplog.clear()
    y, rooms, f, tool, dm, chans = on(tmp_path / "bad")
    assert y.discord_reader is None and y.discord_to == ""
    said = [r.getMessage() for r in caplog.records if "Discord" in r.getMessage()]
    assert len(said) == 1 and said[0].startswith("texting: " + words.DISCORD_LIST_BAD.format(why=""))
    t = y.texting()
    assert (y.texting_to, [type(c).__name__ for c in t]) == want
    for c in t:
        c.close()
    assert asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C2}})) == {"ok": False, "line": words.DISCORD_OFF}
    assert runs(dm) == []


# ---- F2: the reader's stop lets dm.mjs clean up ----------------------------------------------------------------------------------

STUBBORN = """import pathlib, signal, sys, time
here = pathlib.Path(__file__).parent
def stop(*_):
    (here / "marker").write_text("term")
    if {ignore}:
        return
    time.sleep(0.5)
    (here / "marker").write_text("term, cleaned up")
    sys.exit(1)
signal.signal(signal.SIGTERM, stop)
(here / "started").write_text("yes")
for _ in range(600):
    time.sleep(0.1)
"""


def stub(tmp_path: Path, ignore: bool) -> Path:
    (d := tmp_path / f"stub-{ignore}").mkdir()
    (d / "dm.mjs").write_text(STUBBORN.format(ignore=ignore))
    return d / "dm.mjs"


@pytest.fixture
def once_it_listens(monkeypatch):
    """A read's time runs from the moment its stand-in would hear SIGTERM (`started`, beside it): one killed as it came up wrote nothing."""
    real = asyncio.create_subprocess_exec

    async def start(*argv, **k):
        run = await real(*argv, **k)
        async with asyncio.timeout(60):
            while not wrote(Path(argv[1]).parent / "started"):
                await asyncio.sleep(0.01)
        return run
    monkeypatch.setattr(tdiscord.asyncio, "create_subprocess_exec", start)


def test_the_timeout_sends_sigterm_first_and_waits_for_the_stand_in_to_clean_up(tmp_path, once_it_listens):
    dm = stub(tmp_path, ignore=False)
    r = tdiscord.Reader(dm, node=sys.executable, timeout=1.0)
    assert r.stop == 5.0 and tdiscord.TIMEOUT == 90.0
    assert asyncio.run(r.read(C1)) == {"refused": "timeout"}
    assert (dm.parent / "started").exists() and (dm.parent / "marker").read_text() == "term, cleaned up"


def test_a_stand_in_that_ignores_sigterm_is_killed_inside_7_s(tmp_path, once_it_listens):
    import time
    dm = stub(tmp_path, ignore=True)
    r = tdiscord.Reader(dm, node=sys.executable, timeout=1.0, stop=1.0)          # 5 s as shipped (the test above)
    t0 = time.monotonic()
    assert asyncio.run(r.read(C1)) == {"refused": "timeout"}
    took = time.monotonic() - t0
    assert (dm.parent / "marker").read_text() == "term" and 1.0 + 1.0 <= took < 1.0 + 7.0, took


def test_stopped_is_one_of_dm_mjs_own_words_with_its_line():
    assert "stopped" in tdiscord.CODES and words.DISCORD_WHY["stopped"] == "the read was stopped"
    assert tdiscord.shape(json.dumps({"refused": "stopped"}), False) == {"refused": "stopped"}


# ---- F4: an empty approval word is never a yes --------------------------------------------------------------------------------

def test_an_empty_or_punctuation_reply_is_no_yes_even_where_the_approval_word_is_empty(tmp_path):
    import dataclasses
    y, rooms, f, tool, dm, chans = on(tmp_path)
    y.gates = dataclasses.replace(y.gates, word="")
    asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))
    for text in ("", "   ", "...", "!", ".,!:;"):
        assert asyncio.run(y.texting_word("owner-room", "owner", text, "card-1")) is False, repr(text)
    assert not y.discord_list.exists() and "card-1" in y.discord_asked and runs(dm) == [["read", C1, "--name-only"]]
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1")) is True
    assert tdiscord.load(y.discord_list)["dana"].ids == (C1,)


# ---- F5: the judge's six, moved to the Discord list ---------------------------------------------------------------------------

def test_a_key_on_the_list_under_a_header_with_a_trailing_comment_is_refused_and_the_list_still_loads(tmp_path):
    f = dlist(tmp_path, ONE.replace("[conversations.dana]", "[conversations.dana]   # a made-up note"))
    held, mtime = f.read_bytes(), f.stat().st_mtime_ns
    assert tdiscord.add(f, "dana", "Dana", C2, "s") == (False, words.DISCORD_UNWRITTEN.format(file="discord.toml", key="dana"))
    assert (f.read_bytes(), f.stat().st_mtime_ns) == (held, mtime) and tdiscord.load(f)["dana"].ids == (C1,)
    assert not (f.parent / tdiscord.LOG).exists()


def test_the_timeout_answers_at_once_on_a_long_stand_in(tmp_path):
    import time
    slow = tdiscord.Reader(fake_dm(tmp_path, sleep=30), node=sys.executable, timeout=0.5)
    t0 = time.monotonic()
    assert asyncio.run(slow.read(C1)) == {"refused": "timeout"}
    assert time.monotonic() - t0 < 10


def test_a_no_ends_the_card_so_a_later_yes_to_it_writes_nothing(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))
    kept = reply(f)
    assert asyncio.run(y.texting_word("owner-room", "owner", "no", "card-1")) is True
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1")) is False
    assert reply(f) == kept and not y.discord_list.exists() and runs(dm) == [["read", C1, "--name-only"]]


def test_a_look_up_takes_the_whole_id_never_a_prefix(tmp_path):
    longer = "4" * 19
    convs = tdiscord.load(dlist(tmp_path, f'[conversations.dana]\nfirst = "Dana"\nids = ["{longer}"]\n'))
    assert tdiscord.by_id(convs, C1) is None and tdiscord.by_id(convs, longer) is convs["dana"]
    assert tdiscord.add(tmp_path / "texting" / "discord.toml", "erin", "Erin", C1, "s")[0]


COUNTED = """import pathlib, sys, time
here = pathlib.Path(__file__).parent
with open(here / "order", "a") as f:
    f.write("start ")
time.sleep(0.3)
with open(here / "order", "a") as f:
    f.write("end ")
print('{"name": "Sam Example"}')
"""


def test_two_reads_at_once_run_one_after_the_other(tmp_path):
    (d := tmp_path / "counted").mkdir()
    (d / "dm.mjs").write_text(COUNTED)
    r = tdiscord.Reader(d / "dm.mjs", node=sys.executable)

    async def both():
        return await asyncio.gather(r.read(C1, name_only=True), r.read(C2, name_only=True))
    assert asyncio.run(both()) == [{"name": NAME}, {"name": NAME}]
    assert (d / "order").read_text() == "start end start end "


def test_the_naming_card_names_a_person_on_the_reply_list_as_the_list_has_them(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    kept = reply(f)
    asyncio.run(y.control({"discord": {"key": "alex", "first": "Someone", "id": C1}}))
    assert chans["owner-room"].posts == [f"DRY Discord · {NAME} · read this conversation as Alex's? reply: yes · no"]
    assert reply(f) == kept


# ---- F3: a naming card no longer open says so --------------------------------------------------------------------------------

GONE = "Discord · that card is no longer open (over 7 days old, or asked before cards were kept); ask again and reply to the new one"


def test_a_reply_to_a_naming_card_not_open_here_gets_one_fixed_line_and_starts_no_turn(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))
    card = chans["owner-room"].posts[0]
    for room, sender, quoted in (("owner-room", "alex", card), ("example-room", "owner", card), ("owner-room", "owner", ""),
                                 ("owner-room", "owner", f"DRY Discord · {NAME} · not added, nothing written"),
                                 ("owner-room", "owner", "a card of another kind; reply: yes · no")):
        assert asyncio.run(y.texting_word(room, sender, "yes", "card-9", quoted)) is False, (room, sender, quoted)
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", None, card)) is False
    assert len(chans["owner-room"].posts) == 1
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-9", card)) is True      # never asked here: no row, not in memory
    assert chans["owner-room"].posts[1:] == [GONE]
    assert not y.discord_list.exists() and runs(dm) == [["read", C1, "--name-only"]]
    assert "card-1" in y.discord_asked and [r["card"] for r in y.ledger.naming_open()] == ["card-1"]


def test_the_channel_hands_over_the_words_of_its_own_card_alone(tmp_path):
    from types import SimpleNamespace as NS

    import discord

    from test_discord import BOT, OWNER, ROOM_CH, Client, Msg, Room
    from yerk_ai.channels.discord import DiscordChannel
    from yerk_ai.ledger import Ledger
    heard = []

    async def word(room, sender, text, ref, **kw):
        heard.append((text, ref, kw))
        return True
    client = Client()
    d = DiscordChannel("token", OWNER, [], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path, word=word)
    d.add_room(ROOM_CH, Room(tmp_path))
    ch = client.chans[ROOM_CH]
    card = f"DRY Discord · {NAME} · read this conversation as Dana's? reply: yes · no"

    def reply(mid, author, resolved=True):
        m = Msg(ch, mid, "yes")
        m.type, m.reference = discord.MessageType.reply, NS(message_id=500, resolved=Msg(ch, 500, card, author=author) if resolved else None)
        return m
    for m in (reply(1, BOT), reply(2, OWNER), reply(3, BOT, resolved=False), Msg(ch, 4, "yes")):
        asyncio.run(d.on_message(m))
    assert heard == [("yes", "500", {"quoted": card}), ("yes", "500", {}), ("yes", "500", {}), ("yes", None, {})]


# ---- BUILD 45: a naming card kept in the ledger across a restart ----------------------------------------------------------------

def kept_rows(y) -> list[tuple]:
    """Every naming card's row as the ledger holds it, in the order asked: card, key, id, how, and whether it ended."""
    return [(r[0], r[1], r[2], r[3], r[4] is not None) for r in
            y.ledger.db.execute("SELECT card, key, conv, how, ended FROM naming_cards ORDER BY asked, rowid")]


def test_a_naming_card_is_kept_across_four_restarts_and_the_owners_yes_to_it_writes_reads_and_shows_once(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    kept = reply(f)
    assert asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))["ok"]
    for _ in range(4):
        y = again(y, chans)
        assert y.discord_asked == {"card-1": ("dana", "Dana", C1, NAME)} and kept_rows(y) == [("card-1", "dana", C1, None, False)]
    assert not y.discord_list.exists() and len(chans["owner-room"].posts) == 1
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1", chans["owner-room"].posts[0])) is True
    assert tdiscord.load(y.discord_list) == {"dana": tdiscord.Conversations("dana", "Dana", (C1,))} and reply(f) == kept
    assert chans["owner-room"].posts[1:] == ["edit card-1: DRY Discord · Sam Example · Dana's now", card_of(READ, y.memory.tz)]
    assert runs(dm) == [["read", C1, "--name-only"], ["read", C1]]
    assert kept_rows(y) == [("card-1", "dana", C1, "yes", True)] and y.discord_asked == {}


def test_two_kept_cards_each_take_only_the_owners_answer_to_that_card_and_neither_is_open_after_it(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    kept = reply(f)
    for key, first, conv in (("dana", "Dana", C1), ("erin", "Erin", C2)):
        assert asyncio.run(y.control({"discord": {"key": key, "first": first, "id": conv}}))["ok"]
    y = again(y, chans)
    # not taken: a word that is no answer, a person's yes, another room's yes, a reply to no card and no reply
    for room, sender, text, ref in (("owner-room", "owner", "maybe later", "card-2"), ("owner-room", "alex", "yes", "card-2"),
                                    ("example-room", "owner", "yes", "card-2"), ("owner-room", "owner", "yes", "card-9"),
                                    ("owner-room", "owner", "yes", None)):
        assert asyncio.run(y.texting_word(room, sender, text, ref)) is False, (room, sender, text, ref)
    assert not y.discord_list.exists() and len(chans["owner-room"].posts) == 2 and set(y.discord_asked) == {"card-1", "card-2"}
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-2")) is True
    assert tdiscord.load(y.discord_list) == {"erin": tdiscord.Conversations("erin", "Erin", (C2,))}
    listed = y.discord_list.read_bytes()
    assert asyncio.run(y.texting_word("owner-room", "owner", "no", "card-1")) is True
    assert y.discord_list.read_bytes() == listed and reply(f) == kept
    assert chans["owner-room"].posts[2:] == ["edit card-2: DRY Discord · Sam Example · Erin's now", card_of(READ, y.memory.tz),
                                             "edit card-1: DRY Discord · Sam Example · not added, nothing written"]
    assert runs(dm) == [["read", C1, "--name-only"], ["read", C2, "--name-only"], ["read", C2]]
    y = again(y, chans)
    assert y.discord_asked == {} and y.ledger.naming_open() == []
    assert kept_rows(y) == [("card-1", "dana", C1, "no", True), ("card-2", "erin", C2, "yes", True)]
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1")) is False and y.discord_list.read_bytes() == listed


def test_a_card_past_card_days_is_ended_at_the_start_and_a_yes_to_it_gets_the_gone_line_and_writes_nothing(tmp_path, caplog):
    import time
    y, rooms, f, tool, dm, chans = on(tmp_path)
    kept = reply(f)
    for key, first, conv in (("dana", "Dana", C1), ("erin", "Erin", C2)):
        assert asyncio.run(y.control({"discord": {"key": key, "first": first, "id": conv}}))["ok"]
    card = chans["owner-room"].posts[0]
    for mid, age in (("card-1", tdiscord.CARD_DAYS * 86400 + 60), ("card-2", tdiscord.CARD_DAYS * 86400 - 60)):
        y.ledger.db.execute("UPDATE naming_cards SET asked = ? WHERE card = ?", (time.time() - age, mid))
    caplog.set_level(logging.INFO)
    caplog.clear()
    y = again(y, chans)
    assert y.discord_asked == {"card-2": ("erin", "Erin", C2, NAME)}
    assert kept_rows(y) == [("card-1", "dana", C1, "expired", True), ("card-2", "erin", C2, None, False)]
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("texting discord:")]
    assert said == ["texting discord: 1 naming card(s) kept from before this start, 1 ended past 7 days"]
    assert not any(re.search(r"\d{5}|Sam|Example|Dana|Erin|dana|erin", x) for x in said)
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1", card)) is True
    assert chans["owner-room"].posts[2:] == [GONE]
    assert not y.discord_list.exists() and reply(f) == kept and runs(dm) == [["read", C1, "--name-only"], ["read", C2, "--name-only"]]
    assert kept_rows(y)[0] == ("card-1", "dana", C1, "expired", True) and "card-2" in y.discord_asked


def test_a_second_ask_for_the_same_id_is_a_second_card_and_after_a_restart_the_first_yes_writes_and_the_other_is_refused(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    for _ in range(2):
        assert asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))["ok"]
    assert len(chans["owner-room"].posts) == 2 and [r["card"] for r in y.ledger.naming_open()] == ["card-1", "card-2"]
    y = again(y, chans)
    assert set(y.discord_asked) == {"card-1", "card-2"}
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-2")) is True
    assert tdiscord.load(y.discord_list) == {"dana": tdiscord.Conversations("dana", "Dana", (C1,))}
    listed = y.discord_list.read_bytes()
    assert asyncio.run(y.texting_word("owner-room", "owner", "yes", "card-1")) is True
    assert chans["owner-room"].posts[2:] == ["edit card-2: DRY Discord · Sam Example · Dana's now", card_of(READ, y.memory.tz),
                                             "not changed: Dana already has that conversation"]
    assert y.discord_list.read_bytes() == listed and runs(dm) == [["read", C1, "--name-only"], ["read", C1, "--name-only"], ["read", C1]]
    assert kept_rows(y) == [("card-1", "dana", C1, "yes", True), ("card-2", "dana", C1, "yes", True)] and y.discord_asked == {}
