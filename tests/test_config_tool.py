"""Checks that the owner's own rooms change Yerk's own settings and restart it on the owner's word (the `config` tool): a test
sender (a webhook whose posts this install takes as the owner's tests) added to yerkd.toml's [discord] test_senders and to
the running channel at once, or taken out, or made on a room's channel first; a key a script caught put in the secrets
folder; a restart whose outcome is said in the room that asked once yerkd is back. The case behind it: those three
jobs went back to a person at a terminal, since the restart gate refuses each inside the owner's turn and a restart by
hand ends the turn that asked. Every room, person, id, token and key here is made up (decision 22)."""
from __future__ import annotations

import asyncio
import errno
import json
import logging
import os
import signal
import stat
import threading
import tomllib
from pathlib import Path
from types import SimpleNamespace as NS

import discord
import pytest
from test_discord import ROOM_CH
from test_people import install, start
from test_setup import Quiet
from test_slash import run_discord

from yerk_ai import card, daemon, setup, words
from yerk_ai.config import write_private
from yerk_ai.daemon import OWNER_TOOLS, YERK_TOOLS
from yerk_ai.room import Inbound

TOOL = "mcp__yerk__config"
ASK = "please make that webhook a test sender here"
TOKEN = "made-up-canary-token-of-this-test"             # in no answer, no log record and no ledger row
HOOK_ID = "22"
ADDRESS = "/".join(["https:", "", "discord.com", "api", "webhooks", HOOK_ID, TOKEN])
SENDERS = "test_senders = [55]   # an older hook\n"
YERKD = ("# this install's settings, by hand\n[discord]\ntoken_file = \"secrets/discord.token\"   # the bot\nowner = 7\n" + SENDERS
         + "webhook_burst = 100\n\n[watch]\nassistants = [51]   # another array\n\n[deploy]\nquiet_seconds = 240\n")
KEY = b"made-up-key-bytes-0123\n"


def no_make():
    """Discord's own no to a make: an answer in the 400s (discord.HTTPException carries its status), so nothing was made."""
    return discord.HTTPException(NS(status=400, reason="Bad Request"), {"code": 50035, "message": "Invalid Form Body"})


class Discord:
    """Discord's answer on a webhook's own address (the daemon's webhook_get, and webhook_drop taking one back), and the bot's
    REST client making one: no test reaches Discord."""

    def __init__(self):
        self.channel, self.asked, self.made, self.refuse, self.dropped, self.unmade = ROOM_CH, [], [], None, [], []

    async def get(self, address):
        self.asked.append(address)
        return {"id": HOOK_ID, "type": 1, "channel_id": str(self.channel), "name": "a-hook", "token": TOKEN}

    async def drop(self, address):                   # the daemon's webhook_drop: a webhook taken back on its own address
        self.dropped.append(address)

    async def unmake(self, wid):                     # the daemon's webhook_unmake: one taken back by its id, the bot's own delete
        self.unmade.append(wid)

    async def create_webhook(self, cid, *, name):
        self.made.append((cid, name))
        if self.refuse is not None:
            raise self.refuse
        return {"id": HOOK_ID, "type": 1, "channel_id": str(cid), "name": name, "token": TOKEN if len(self.made) == 1 else TOKEN + "-again"}


@pytest.fixture
def box(tmp_path, monkeypatch):
    """The daemon on the example layer: her-room, a person's room on the fake channel ROOM_CH, and example-room, an owner room
    whose running turn holds the owner's ASK; yerkd.toml as written by hand, 0600; Discord a stand-in; setup's waiting run
    recorded, never started."""
    priv, state = install(tmp_path)
    (priv / "secrets").mkdir(exist_ok=True)
    (priv / "secrets" / "discord.token").write_text("bot-token-of-a-test\n")
    (priv / "yerkd.toml").write_text(YERKD)
    (priv / "yerkd.toml").chmod(0o600)
    y, dc, ch, her, taken = start(tmp_path)
    home = y.add_room("example-room", dc)
    y.link, fake, begun = dc, Discord(), []
    dc.client.http = fake
    monkeypatch.setattr(y, "webhook_get", fake.get, raising=False)
    monkeypatch.setattr(y, "webhook_drop", fake.drop, raising=False)
    monkeypatch.setattr(y, "webhook_unmake", fake.unmake, raising=False)
    monkeypatch.setattr(y, "webhook_make", lambda cid, *, name: fake.create_webhook(cid, name=name), raising=False)   # read at the call
    monkeypatch.setattr(setup, "begin", lambda argv: begun.append(argv))
    home.busy, home.inflight = True, [Inbound("m-9", "owner", ASK)]
    (work := state / "rooms" / "example-room" / "work").mkdir(parents=True, exist_ok=True)
    return NS(y=y, dc=dc, home=home, her=her, priv=priv, state=state, work=work, fake=fake, begun=begun, tmp=tmp_path)


def config(b, kind, room="example-room", to="", name="", file="", hook="", said=ASK):
    return asyncio.run(b.y.tool_config(room, kind, to, name, file, hook, said))


def rows(y):
    return [tuple(r) for r in y.ledger.db.execute("SELECT room, gate, decision, tool, rule, detail FROM gates WHERE gate = 'config' ORDER BY id")]


def same(b):
    """Nothing moved: yerkd.toml byte for byte, the running set, no backup, no restart, no key."""
    return ((b.priv / "yerkd.toml").read_bytes() == YERKD.encode() and b.dc.test_senders == {55} and not (b.priv / "backups").exists()
            and b.begun == [] and sorted(p.name for p in (b.priv / "secrets").iterdir()) == ["discord.token"])


def added(room="her-room, a person's room"):
    return f"added: test sender {HOOK_ID}, a webhook on the channel of {room}; in yerkd.toml's test_senders and live now, with no restart"


def test_t1_a_test_sender_from_a_file_is_written_backed_up_and_live_with_no_restart_and_its_token_said_nowhere(box, caplog):
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    caplog.set_level(logging.INFO)
    got = config(box, "test-sender-add", file="hook.url")
    assert got == {"ok": True, "line": added()}
    assert tomllib.loads((box.priv / "yerkd.toml").read_text())["discord"]["test_senders"] == [55, 22]
    assert stat.S_IMODE((box.priv / "yerkd.toml").stat().st_mode) == 0o600
    kept = list((box.priv / "backups").glob("yerkd.toml.pre-config-*"))
    assert [k.read_text() for k in kept] == [YERKD] and stat.S_IMODE(kept[0].stat().st_mode) == 0o600
    assert box.dc.test_senders == {55, 22} and box.begun == [] and box.fake.asked == [ADDRESS]
    assert rows(box.y) == [("example-room", "config", "done", TOOL, "test-sender-add", "test-sender-add, room example-room, id 22, her-room's channel")]
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "config: done test-sender-add, room example-room, id 22, her-room's channel" in logged
    for said in (json.dumps(got), logged, repr(rows(box.y))):
        assert TOKEN not in said and "webhooks/" not in said


def test_t2_a_webhook_whose_channel_is_no_room_s_is_refused_and_nothing_moves(box):
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    box.fake.channel = 99
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_NO_ROOM}
    assert words.CONFIG_NO_ROOM == "not changed: that webhook posts in a channel no room of rooms.toml has"
    assert same(box) and box.fake.asked == [ADDRESS]
    assert rows(box.y) == [("example-room", "config", "refused", TOOL, "test-sender-add", "test-sender-add, room example-room, id 22")]


def test_t3_a_file_outside_the_work_folder_or_through_a_link_that_leads_out_is_refused(box):
    (outside := box.tmp / "elsewhere.url").write_text(ADDRESS + "\n")
    (box.work / "out.url").symlink_to(outside)
    (box.work / "deep").symlink_to(box.tmp, target_is_directory=True)
    for kind, file, line in (("test-sender-add", str(outside), words.CONFIG_FILE_WHERE), ("test-sender-add", "../../../../elsewhere.url", words.CONFIG_FILE_WHERE),
                             ("test-sender-add", "out.url", words.CONFIG_FILE_NONE), ("test-sender-add", "deep/elsewhere.url", words.CONFIG_FILE_NONE),
                             ("key-put", "out.url", words.CONFIG_FILE_NONE), ("key-put", str(outside), words.CONFIG_FILE_WHERE)):
        assert config(box, kind, name="caught", file=file) == {"ok": False, "line": line}, (kind, file)
    assert words.CONFIG_FILE_WHERE == "not changed: file is a path inside this room's own work folder, with no `..` in it"
    assert words.CONFIG_FILE_NONE == "not changed: no plain file of bytes there, reached with no link on the way"
    assert same(box) and box.fake.asked == [] and outside.read_text() == ADDRESS + "\n"


def test_t4_a_room_that_is_not_the_owner_s_is_refused_with_nothing_written_and_has_no_such_tool(box):
    (work := box.state / "rooms" / "her-room" / "work").mkdir(parents=True, exist_ok=True)
    (work / "hook.url").write_text(ADDRESS + "\n")
    (work / "caught.txt").write_bytes(KEY)
    box.her.busy, box.her.inflight = True, [Inbound("m-8", "owner", ASK)]       # the owner's own words, in a person's room
    for kind in ("test-sender-add", "test-sender-remove", "test-sender-make", "key-put", "restart"):
        got = config(box, kind, room="her-room", to="her-room", name="caught", file="hook.url" if kind == "test-sender-add" else "caught.txt", hook="55")
        assert got == {"ok": False, "line": words.CONFIG_OWNER_ONLY}, kind
    assert config(box, "restart", room="no-such-room") == {"ok": False, "line": words.CONFIG_OWNER_ONLY}
    assert words.CONFIG_OWNER_ONLY == "not changed: config answers in the owner's own rooms only"
    assert same(box) and box.fake.asked == [] and box.fake.made == [] and (work / "caught.txt").read_bytes() == KEY
    assert [r[2] for r in rows(box.y)] == ["refused"] * 6
    assert TOOL in YERK_TOOLS and TOOL in OWNER_TOOLS
    assert TOOL in box.y.spec_for("example-room").settings["permissions"]["allow"]
    assert TOOL not in box.y.spec_for("her-room").settings["permissions"]["allow"]


def test_t5_only_the_owner_s_own_words_of_this_turn_change_anything(box):
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    for said in ("", "test sender", "nothing of the kind was asked"):                # missing, a scrap, words no message holds
        assert config(box, "test-sender-add", file="hook.url", said=said) == {"ok": False, "line": words.PEOPLE_NOT_SAID}, said
    box.home.inflight = [Inbound("m-9", "person", ASK)]                              # a person's message
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.PEOPLE_NOT_SAID}
    box.home.inflight = [Inbound("m-10", "owner", "and now the weather please")]     # ASK was an earlier turn's
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.PEOPLE_NOT_SAID}
    assert config(box, "restart", said="") == {"ok": False, "line": words.PEOPLE_NOT_SAID}
    assert same(box) and box.fake.asked == []


def test_t6_a_test_sender_taken_out_leaves_the_file_and_the_running_set_and_one_not_there_is_refused(box):
    assert config(box, "test-sender-remove", hook="55") == {"ok": True, "line": words.CONFIG_REMOVED.format(id="55")}
    assert words.CONFIG_REMOVED.format(id="55") == "removed: test sender 55, from yerkd.toml's test_senders and live now, with no restart"
    after = (box.priv / "yerkd.toml").read_text()
    assert after == YERKD.replace(SENDERS, "test_senders = []   # an older hook\n") and box.dc.test_senders == set()
    assert config(box, "test-sender-remove", hook="31") == {"ok": False, "line": words.CONFIG_NOT_SENDER.format(id="31")}
    assert words.CONFIG_NOT_SENDER.format(id="31") == "not changed: 31 is not in yerkd.toml's test_senders"
    assert config(box, "test-sender-remove", hook="5x") == {"ok": False, "line": words.CONFIG_ID}
    assert (box.priv / "yerkd.toml").read_text() == after and box.dc.test_senders == set() and box.begun == []
    assert [r[2] for r in rows(box.y)] == ["done", "refused", "refused"]


def test_t7_a_test_sender_made_on_a_room_s_channel_is_kept_0600_then_added_and_never_over_another(box, caplog):
    caplog.set_level(logging.INFO)
    got = config(box, "test-sender-make", to="her-room", name="tryout")
    kept = box.priv / "secrets" / "tryout.webhook"
    assert kept.read_text() == ADDRESS + "\n" and stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert got == {"ok": True, "line": words.CONFIG_MADE.format(name="tryout", room="her-room") + "\n" + added()}
    assert words.CONFIG_MADE.format(name="tryout", room="her-room") == ("made: webhook tryout on her-room's channel, its address kept in "
                                                                       "the secrets folder as tryout.webhook")
    assert box.fake.made == [(ROOM_CH, "tryout")] and box.fake.asked == [ADDRESS] and box.dc.test_senders == {55, 22}
    assert tomllib.loads((box.priv / "yerkd.toml").read_text())["discord"]["test_senders"] == [55, 22]
    for said in (json.dumps(got), "\n".join(r.getMessage() for r in caplog.records), repr(rows(box.y))):
        assert TOKEN not in said and "webhooks/" not in said
    assert config(box, "test-sender-make", to="her-room", name="tryout") == {"ok": False, "line": words.CONFIG_HOOK_THERE.format(name="tryout")}
    assert box.fake.made == [(ROOM_CH, "tryout")] and kept.read_text() == ADDRESS + "\n"        # nothing made, nothing written over
    box.fake.refuse = discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50013, "message": "Missing Permissions"})
    got = config(box, "test-sender-make", to="her-room", name="second")
    assert got == {"ok": False, "line": words.CONFIG_NO_WEBHOOKS.format(room="her-room")}
    assert got["line"] == "not made: Discord would not let Yerk's bot make a webhook on her-room's channel; it needs Manage Webhooks there"
    assert not (box.priv / "secrets" / "second.webhook").exists()
    assert config(box, "test-sender-make", to="example-room", name="third") == {"ok": False, "line": words.CONFIG_NO_CHANNEL}   # no Discord id


def test_t8_a_key_is_moved_into_the_secrets_folder_0600_and_only_its_name_and_length_are_said(box, caplog):
    caplog.set_level(logging.INFO)
    (src := box.work / "caught.txt").write_bytes(KEY)
    got = config(box, "key-put", name="caught", file="caught.txt")
    assert got == {"ok": True, "line": words.CONFIG_KEY_PUT.format(name="caught", n=len(KEY))}
    assert got["line"] == ("put: key caught, 23 bytes, in the secrets folder, read at its next call; "
                           "its file in the work folder removed")
    key = box.priv / "secrets" / "caught"
    assert key.read_bytes() == KEY and stat.S_IMODE(key.stat().st_mode) == 0o600 and not src.exists()
    assert rows(box.y) == [("example-room", "config", "done", TOOL, "key-put", "key-put, room example-room, key caught, 23 bytes")]
    for said in (json.dumps(got), "\n".join(r.getMessage() for r in caplog.records), repr(rows(box.y))):
        assert "made-up-key-bytes" not in said
    (again := box.work / "again.txt").write_bytes(b"other-made-up-bytes\n")
    for name in ("discord-token", "discordtoken"):                                  # secrets/discord.token, the bot's own key
        assert config(box, "key-put", name=name, file="again.txt") == {"ok": False, "line": words.CONFIG_KEY_OWN.format(name=name)}, name
    assert config(box, "key-put", name="caught", file="again.txt") == {"ok": False, "line": words.CONFIG_KEY_THERE.format(name="caught")}
    assert config(box, "key-put", name="No.Name", file="again.txt") == {"ok": False, "line": words.CONFIG_NAME}
    (box.work / "big.txt").write_bytes(b"x" * (64 * 1024 + 1))
    assert config(box, "key-put", name="big", file="big.txt") == {"ok": False, "line": words.CONFIG_FILE_SIZE.format(most=64 * 1024)}
    assert again.read_bytes() == b"other-made-up-bytes\n" and key.read_bytes() == KEY
    assert sorted(p.name for p in (box.priv / "secrets").iterdir()) == ["caught", "discord.token"]


def test_t9_a_restart_is_setup_s_restart_with_the_asking_room_on_its_change(box, monkeypatch):
    quiet = Quiet(monkeypatch)
    got = config(box, "restart")
    assert got == {"ok": True, "line": f"{words.DONE} yerkd restarts once this room's reply has ended, 1 min at most, after a memory index "
                                       "rebuild if one runs; a reply it cuts in any room is picked up again after it, and the rooms then have "
                                       "config restart restart"}
    assert len(quiet.started) == 1 and quiet.started[0][:6] == ["systemd-run", "--user", "--collect", "--unit", "yerk-setup-restart", "--"]
    assert setup.waits(box.state)["changes"] == [{"name": "config restart", "op": "restart", "texts": setup.texts(box.priv), "journal": None,
                                                  "written": [], "moved": [], "room": "example-room"}]
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode()


def test_t9_the_restart_keeps_each_line_it_says_for_the_room_that_asked_a_put_back_s_too(box, monkeypatch):
    Quiet(monkeypatch)
    monkeypatch.setattr(setup.deploy, "quiet", lambda *a, **k: (True, ""))
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: {"rooms": []})
    said: list[str] = []
    assert config(box, "restart")["ok"]
    assert setup.restart(box.priv, box.state, say=said.append, sleep=lambda s: None) == 0
    told, line = box.state / "config-told.json", f"{words.DONE} restarted yerkd-standin: yerkd answers its status"
    assert said == [line] and json.loads(told.read_text()) == [{"room": "example-room", "line": line}]
    assert stat.S_IMODE(told.stat().st_mode) == 0o600
    told.unlink()
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: None)              # yerkd gives no status after it
    assert config(box, "restart")["ok"]
    assert setup.restart(box.priv, box.state, say=said.append, sleep=lambda s: None, proof=0) == 1
    back = (f"{words.NOT_DONE} restarted yerkd-standin and yerkd gave no status in 0 s: put back what restart config restart wrote, "
            "and restarted yerkd-standin again")
    assert said[-1] == back and json.loads(told.read_text()) == [{"room": "example-room", "line": back}]
    told.unlink()
    setup.keep_waits(box.state, {"unit": "yerkd-standin", "changes": [{"name": "research", "op": "on", "texts": {}, "written": [], "moved": []}]})
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: {"rooms": []})
    assert setup.restart(box.priv, box.state, say=said.append, sleep=lambda s: None) == 0 and not told.exists()   # setup's own: no room


def test_t9_the_next_start_says_each_kept_line_in_its_room_and_then_removes_the_file(tmp_path, monkeypatch):
    (state := tmp_path / "state").mkdir()
    line = f"{words.DONE} restarted yerkd-standin: yerkd answers its status"
    write_private(state / setup.TOLD, json.dumps([{"room": "example-room", "line": line}]) + "\n")
    d, dc = run_discord(tmp_path, monkeypatch, "owner = 7\n")
    d.room_confs["example-room"]["privacy"] = "owner"                   # the owner's at this start (run_discord's lists a person)
    assert d.told_soon in dc.after_recover
    posted: list[tuple[str, str]] = []

    async def notify(room, text):
        posted.append((room, text))
        return ["1"]
    dc.notify = notify

    async def go():
        await d.told_soon()
        await asyncio.gather(*d.later)
    asyncio.run(go())
    assert posted == [("example-room", line)] and not (state / setup.TOLD).exists()


def test_t9_a_line_kept_while_this_start_waits_is_said_and_an_unknown_room_s_goes_to_the_machine_room(box):
    box.y.add_room("example-quiet", box.dc)
    box.y.room_confs["example-quiet"]["role"] = "machine"
    posted: list[tuple[str, str]] = []

    async def notify(room, text):
        posted.append((room, text))
        return ["1"]
    box.dc.notify = notify
    setup.keep_waits(box.state, {"unit": "yerkd-standin", "changes": [{"name": "config restart", "op": "restart", "room": "example-room"}]})
    line = f"{words.DONE} restarted yerkd-standin: yerkd answers its status"

    async def restart_ends():
        await asyncio.sleep(0.05)
        setup.told(box.state, [{"room": "example-room"}, {"room": "gone-room"}], line)
        setup.keep_waits(box.state, {})

    async def go():
        await asyncio.gather(box.y.say_told(wait=5.0, every=0.01), restart_ends())
    asyncio.run(go())
    assert posted == [("example-room", line), ("example-quiet", line)] and not (box.state / setup.TOLD).exists()


def test_t9_a_line_kept_while_another_is_posted_is_said_too_and_one_said_before_a_stop_is_not_said_again(box):
    """The file was read once and removed after the last post, and a line kept there meanwhile went with it, said by nobody."""
    posted: list[str] = []
    lines = [f"{words.DONE} line {i}" for i in range(4)]
    room = [{"room": "example-room"}]

    async def notify(to, text):
        posted.append(text)
        if text == lines[0]:
            setup.told(box.state, room, lines[1])                          # kept by the waiting restart while this post is out
        if text == lines[2]:
            raise asyncio.CancelledError                                    # yerkd stops while this one is posted
        return ["1"]
    box.dc.notify = notify
    setup.told(box.state, room, lines[0])
    asyncio.run(box.y.say_told(wait=0.0, every=0.01))
    assert posted == lines[:2] and not (box.state / setup.TOLD).exists()
    for line in lines[1:]:
        setup.told(box.state, room, line)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(box.y.say_told(wait=0.0, every=0.01))
    assert [t["line"] for t in setup.told_lines(box.state)] == lines[2:]    # the one said is out, the one cut and the one after it wait
    (box.state / setup.TOLD).write_text('["no line"]')                      # nothing in it to say: gone too, as before
    asyncio.run(box.y.say_told(wait=0.0, every=0.01))
    assert not (box.state / setup.TOLD).exists()


def test_t9_lines_kept_and_taken_out_at_once_by_two_processes_lose_none(tmp_path):
    def keep(name: str) -> None:
        for i in range(30):
            setup.told(tmp_path, [{"room": name}], str(i))
            if i % 2:
                setup.untold(tmp_path, {"room": name, "line": str(i)})
    threads = [threading.Thread(target=keep, args=(n,)) for n in "abc"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted((t["room"], int(t["line"])) for t in setup.told_lines(tmp_path)) == [(n, i) for n in "abc" for i in range(0, 30, 2)]


def test_t10_an_add_changes_one_line_of_a_hand_written_yerkd_toml_and_keeps_every_other_byte(box):
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    assert config(box, "test-sender-add", file="hook.url")["ok"]
    before, after = YERKD.splitlines(keepends=True), (box.priv / "yerkd.toml").read_text().splitlines(keepends=True)
    assert len(before) == len(after) and [(a, b) for a, b in zip(before, after) if a != b] == [(SENDERS, "test_senders = [55, 22]   # an older hook\n")]
    bare = YERKD.replace(SENDERS, "")                                                # no test_senders yet: one line under [discord]
    (box.priv / "yerkd.toml").write_text(bare)
    assert config(box, "test-sender-remove", hook="22")["line"] == words.CONFIG_NOT_SENDER.format(id="22")
    box.dc.test_senders.discard(22)
    assert config(box, "test-sender-add", file="hook.url")["ok"]
    assert (box.priv / "yerkd.toml").read_text() == bare.replace("[discord]\n", "[discord]\ntest_senders = [22]\n")


def test_t11_a_write_that_would_not_read_or_moves_another_key_is_put_back_and_refused(box, monkeypatch):
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    for wrong in (lambda text, ids: text + "test_senders = [\n",                     # it would not read
                  lambda text, ids: text.replace("[55]", "[55, 22]").replace("quiet_seconds = 240", "quiet_seconds = 1")):   # another key moved
        monkeypatch.setattr(setup, "senders", wrong)
        assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_PUT_BACK}
        assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and box.dc.test_senders == {55}
    assert words.CONFIG_PUT_BACK == "not changed: yerkd.toml did not read back as it was with only test_senders changed, so it is put back as it was"


def test_t9_the_restart_keeps_its_line_before_its_change_leaves_the_list_and_before_it_restarts_again(box, monkeypatch):
    """say_told waits only while a change is listed, so a line must be on file before its change leaves the list; a put back's
    line before the restart after it, whose start reads the file."""
    quiet = Quiet(monkeypatch)
    monkeypatch.setattr(setup.deploy, "quiet", lambda *a, **k: (True, ""))
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: {"rooms": []})
    keep, seen = setup.keep_waits, []

    def watched(folder, d):
        if not d.get("changes"):
            seen.append([t["line"] for t in setup.told_lines(folder)])
        keep(folder, d)
    assert config(box, "restart")["ok"]
    monkeypatch.setattr(setup, "keep_waits", watched)
    assert setup.restart(box.priv, box.state, say=lambda line: None, sleep=lambda s: None) == 0
    assert seen == [[f"{words.DONE} restarted yerkd-standin: yerkd answers its status"]]
    (box.state / setup.TOLD).unlink()
    restarts, at = setup.deploy.Systemd.restart, []

    def restart(sd):
        at.append([t["line"] for t in setup.told_lines(box.state)])
        return restarts(sd)
    monkeypatch.setattr(setup.deploy.Systemd, "restart", restart)
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: None)
    monkeypatch.setattr(setup, "keep_waits", keep)
    assert config(box, "restart")["ok"]
    assert setup.restart(box.priv, box.state, say=lambda line: None, sleep=lambda s: None, proof=0) == 1
    assert at[0] == [] and len(at[1]) == 1 and at[1][0].startswith(f"{words.NOT_DONE} restarted yerkd-standin and yerkd gave no status")
    assert quiet.restarts == ["yerkd-standin", "yerkd-standin", "yerkd-standin"]


# fix 1: a refused call leaves nothing, a told line stays in the owner's rooms, and a card never shows a call's arguments

THEIRS = b"another-made-up-key-there-first\n"


def secrets(b):
    return sorted(p.name for p in (b.priv / "secrets").iterdir())


def said_nowhere(got, caplog, b, *more):
    for said in (json.dumps(got), "\n".join(r.getMessage() for r in caplog.records), repr(rows(b.y)), *more):
        assert TOKEN not in said and "webhooks/" not in said


def test_t12_a_make_whose_add_is_refused_is_made_with_its_webhook_and_key_kept_and_said_and_added_later_by_name(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    class Down(Exception):
        status = 503

    async def down(address):
        box.fake.asked.append(address)
        raise Down(f"503 on {address}")                                      # an error whose text holds the address
    monkeypatch.setattr(box.y, "webhook_get", down)
    got = config(box, "test-sender-make", to="her-room", name="tryout")
    later = words.CONFIG_ADD_LATER.format(name="tryout")
    assert later == "the webhook and its key stay: test-sender-add with name tryout adds it later"
    assert got == {"ok": True, "line": "\n".join([words.CONFIG_MADE.format(name="tryout", room="her-room"), words.CONFIG_HOOK_DOWN, later])}
    kept = box.priv / "secrets" / "tryout.webhook"
    assert kept.read_text() == ADDRESS + "\n" and stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert box.fake.made == [(ROOM_CH, "tryout")] and box.fake.asked == [ADDRESS]
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and box.dc.test_senders == {55} and not (box.priv / "backups").exists()
    box.fake.channel = 99                                                    # Discord back, the channel answered as no room's
    monkeypatch.setattr(box.y, "webhook_get", box.fake.get)
    again = config(box, "test-sender-make", to="her-room", name="second")
    assert again == {"ok": True, "line": "\n".join([words.CONFIG_MADE.format(name="second", room="her-room"), words.CONFIG_NO_ROOM,
                                                    words.CONFIG_ADD_LATER.format(name="second")])}
    assert (box.priv / "secrets" / "second.webhook").read_text() == ADDRESS + "-again\n" and len(box.fake.made) == 2
    assert [r[2] for r in rows(box.y)] == ["made", "made"] and rows(box.y)[0] == (
        "example-room", "config", "made", TOOL, "test-sender-make", "test-sender-make, room example-room, key tryout.webhook, id 22")
    assert "config: made test-sender-make, room example-room, key tryout.webhook, id 22" in "\n".join(r.getMessage() for r in caplog.records)
    said_nowhere(got, caplog, box, json.dumps(again))
    box.fake.channel = ROOM_CH                                               # and later, by its name: added
    assert config(box, "test-sender-add", name="tryout") == {"ok": True, "line": added()}
    assert box.dc.test_senders == {55, 22} and len(box.fake.made) == 2 and secrets(box) == ["discord.token", "second.webhook", "tryout.webhook"]


def test_t13_a_make_reserves_its_key_first_never_writes_over_a_file_and_a_make_that_fails_leaves_nothing(box, monkeypatch):
    (kept := box.priv / "secrets" / "tryout.webhook").write_bytes(THEIRS)
    assert config(box, "test-sender-make", to="her-room", name="tryout") == {"ok": False, "line": words.CONFIG_HOOK_THERE.format(name="tryout")}
    assert kept.read_bytes() == THEIRS and box.fake.made == [] and box.fake.asked == []      # never asked to be made
    (box.priv / "secrets" / "linked.webhook").symlink_to(box.tmp / "elsewhere")
    assert config(box, "test-sender-make", to="her-room", name="linked") == {"ok": False, "line": words.CONFIG_HOOK_THERE.format(name="linked")}
    assert not (box.tmp / "elsewhere").exists() and box.fake.made == []
    box.fake.refuse = no_make()                                               # a make Discord said no to
    assert config(box, "test-sender-make", to="her-room", name="second") == {"ok": False, "line": words.CONFIG_DISCORD_NO}
    assert box.fake.made == [(ROOM_CH, "second")] and secrets(box) == ["discord.token", "linked.webhook", "tryout.webhook"]
    box.fake.refuse, seen, make = None, [], box.fake.create_webhook

    async def looks(cid, *, name):                                           # the reservation, at the moment of the make
        p = box.priv / "secrets" / f"{name}.webhook"
        seen.append((p.is_file() and not p.is_symlink(), p.read_bytes(), stat.S_IMODE(p.stat().st_mode)))
        return await make(cid, name=name)
    box.fake.create_webhook = looks
    assert config(box, "test-sender-make", to="her-room", name="third")["ok"]
    assert seen == [(True, b"", 0o600)] and (box.priv / "secrets" / "third.webhook").read_text() == ADDRESS + "-again\n"
    assert [r[2] for r in rows(box.y)] == ["refused", "refused", "refused", "done"]
    opened, real = [], os.open

    def counting(path, flags, *a, **kw):
        opened.extend([flags] if str(path).endswith("fourth.webhook") else [])
        return real(path, flags, *a, **kw)
    monkeypatch.setattr(os, "open", counting)
    assert config(box, "test-sender-make", to="her-room", name="fourth")["ok"]
    assert len(opened) == 1 and opened[0] & os.O_EXCL and opened[0] & os.O_NOFOLLOW      # the reservation: the one open of that file


def test_t14_a_put_back_leaves_nothing_of_the_call_and_backups_goes_when_the_call_made_it(box, monkeypatch):
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    for wrong in (lambda text, ids: text + "test_senders = [\n",
                  lambda text, ids: text.replace("[55]", "[55, 22]").replace("quiet_seconds = 240", "quiet_seconds = 1")):
        monkeypatch.setattr(setup, "senders", wrong)
        assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_PUT_BACK}
        assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and not (box.priv / "backups").exists()
    (box.priv / "backups").mkdir(mode=0o700)
    (box.priv / "backups" / "yerkd.toml.pre-older").write_text("an older copy\n")
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_PUT_BACK}
    assert [p.name for p in (box.priv / "backups").iterdir()] == ["yerkd.toml.pre-older"]
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and box.dc.test_senders == {55}
    assert rows(box.y) == [("example-room", "config", "refused", TOOL, "test-sender-add", "test-sender-add, room example-room, id 22")] * 3


def test_t15_a_crlf_yerkd_toml_keeps_every_byte_but_its_one_line_on_an_add_a_remove_and_a_put_back(box, monkeypatch):
    crlf = YERKD.replace("\n", "\r\n").encode()
    (box.priv / "yerkd.toml").write_bytes(crlf)
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    assert config(box, "test-sender-add", file="hook.url")["ok"]
    a, b = crlf.splitlines(keepends=True), (box.priv / "yerkd.toml").read_bytes().splitlines(keepends=True)
    assert len(a) == len(b) and [(x, y) for x, y in zip(a, b) if x != y] == [(b"test_senders = [55]   # an older hook\r\n",
                                                                              b"test_senders = [55, 22]   # an older hook\r\n")]
    assert config(box, "test-sender-remove", hook="22")["ok"] and (box.priv / "yerkd.toml").read_bytes() == crlf
    bare = YERKD.replace(SENDERS, "").replace("\n", "\r\n").encode()           # no test_senders yet: its line takes CRLF too
    (box.priv / "yerkd.toml").write_bytes(bare)
    assert config(box, "test-sender-add", file="hook.url")["ok"]
    assert (box.priv / "yerkd.toml").read_bytes() == bare.replace(b"[discord]\r\n", b"[discord]\r\ntest_senders = [22]\r\n")
    (box.priv / "yerkd.toml").write_bytes(crlf)
    box.dc.test_senders.discard(22)
    monkeypatch.setattr(setup, "senders", lambda text, ids: text.replace("quiet_seconds = 240", "quiet_seconds = 1"))
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_PUT_BACK}
    assert (box.priv / "yerkd.toml").read_bytes() == crlf                     # put back: the file's own bytes


def test_t16_a_told_line_is_said_only_in_a_room_of_the_owner_s_else_his_machine_room_else_the_log_alone(box, caplog):
    caplog.set_level(logging.INFO)
    posted: list[tuple[str, str]] = []

    async def notify(room, text):
        posted.append((room, text))
        return ["1"]
    box.dc.notify = notify
    line = f"{words.DONE} restarted yerkd-standin: yerkd answers its status"

    def start_with_two_lines():
        setup.told(box.state, [{"name": "config restart", "op": "restart", "room": "example-room"}], line)
        setup.told(box.state, [{"name": "config restart", "op": "restart", "room": "her-room"}], line)   # a name now a person's room's
        caplog.clear()
        asyncio.run(box.y.say_told(wait=0.0, every=0.01))
        assert not (box.state / setup.TOLD).exists()
        return [r.getMessage() for r in caplog.records if "no room of the owner's" in r.getMessage()]
    box.y.room_confs["example-room"].update(privacy="family", people=[31])     # switched to people before this start
    assert start_with_two_lines() == [f"config: no room of the owner's to say it in: {line}"] * 2 and posted == []   # no machine room
    box.y.add_room("example-quiet", box.dc)
    box.y.room_confs["example-quiet"]["role"] = "machine"
    assert start_with_two_lines() == [] and posted == [("example-quiet", line)] * 2
    posted.clear()
    box.y.room_confs["example-quiet"].update(privacy="shared", people=[31])     # the machine room not the owner's
    assert len(start_with_two_lines()) == 2 and posted == []


def test_t17_a_config_call_s_card_row_comes_from_its_kind_alone_and_holds_no_argument_s_text():
    assert words.CONFIG_STEP == {"test-sender-add": "adding a test sender", "test-sender-remove": "taking out a test sender",
                                 "test-sender-make": "making a test sender's webhook", "key-put": "putting a key in the secrets folder",
                                 "restart": "restarting Yerk"} and words.CONFIG_STEP_ANY == "changing Yerk's settings"
    for kind, row in words.CONFIG_STEP.items():
        assert card.step(TOOL, {"kind": kind, "file": "hook.url", "said": ASK}) == row == card.step(TOOL, {"said": ASK, "kind": f" {kind.upper()} "})
    key = KEY.decode().strip()
    for args in ({"kind": "test-sender-add", "file": ADDRESS}, {"kind": "key-put", "name": key, "file": "caught.txt"},
                 {"said": ASK, "kind": "restart"}, {"said": TOKEN, "file": ADDRESS, "name": key, "id": "31", "room": "her-room", "kind": "x"},
                 {"file": ADDRESS, "hook": "22", "to": "her-room"}, {"kind": ["test-sender-add"], "name": key}, {}):
        row = card.step(TOOL, args)
        assert row in [*words.CONFIG_STEP.values(), words.CONFIG_STEP_ANY], args
        assert not [v for k, v in args.items() if k != "kind" and str(v) in row] and TOKEN not in row and key not in row, args
    c = card.Card()
    c.feed({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": TOOL,
                                                          "input": {"said": ASK, "file": ADDRESS, "kind": "test-sender-add"}}]}})
    for e in ({"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t2", "name": TOOL}},
              {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": json.dumps({"name": key, "file": ADDRESS})}},
              {"type": "content_block_stop", "index": 1}):
        c.feed({"type": "stream_event", "event": e})
    shown = c.render()
    assert TOKEN not in shown and key not in shown and words.CONFIG_STEP["test-sender-add"] in shown and words.CONFIG_STEP_ANY in shown


def test_t18_a_write_that_fails_is_a_refused_call_that_leaves_nothing_and_says_no_path_or_error(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    real, fill, why = daemon.write_private, daemon.fill, "made-up-error-text"
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    (src := box.work / "caught.txt").write_bytes(KEY)
    answers = []

    def failing(on):
        def write(path, text, mode=0o600):
            if on(path):
                raise OSError(5, why, str(path))
            return real(path, text, mode)
        return write

    def broken(fd, data):
        raise OSError(28, why)
    for name, at in (("the backup", lambda p: p.name.startswith("yerkd.toml.pre-config-")), ("yerkd.toml", lambda p: p.name == "yerkd.toml")):
        monkeypatch.setattr(daemon, "write_private", failing(at))
        answers.append(got := config(box, "test-sender-add", file="hook.url"))
        assert got == {"ok": False, "line": words.CONFIG_NOT_WRITTEN}, name
        assert same(box), name                                                # nothing of the call: no backups/, the file byte for byte
    monkeypatch.setattr(daemon, "write_private", real)
    monkeypatch.setattr(daemon, "fill", broken)
    answers.append(got := config(box, "key-put", name="caught", file="caught.txt"))     # a key's write
    assert got == {"ok": False, "line": words.CONFIG_NOT_WRITTEN} and secrets(box) == ["discord.token"] and src.read_bytes() == KEY
    dropped = []

    async def drop(address):
        dropped.append(address)
    monkeypatch.setattr(box.y, "webhook_drop", drop, raising=False)
    answers.append(got := config(box, "test-sender-make", to="her-room", name="tryout"))  # an address's write: the webhook taken back
    assert got == {"ok": False, "line": words.CONFIG_NOT_WRITTEN} and secrets(box) == ["discord.token"] and dropped == [ADDRESS]
    monkeypatch.setattr(daemon, "fill", fill)
    (box.priv / "secrets").chmod(0o500)                                       # a reservation that cannot be made
    try:
        answers.append(got := config(box, "test-sender-make", to="her-room", name="second"))
    finally:
        (box.priv / "secrets").chmod(0o700)
    assert got == {"ok": False, "line": words.CONFIG_NOT_WRITTEN} and secrets(box) == ["discord.token"] and len(box.fake.made) == 1
    quiet = Quiet(monkeypatch)

    def no_record(folder, d):
        raise OSError(28, why, str(folder))
    monkeypatch.setattr(setup, "keep_waits", no_record)
    answers.append(got := config(box, "restart"))                            # a restart whose waiting record is not written
    assert got == {"ok": False, "line": words.CONFIG_NOT_WRITTEN} and quiet.started == [] and setup.waits(box.state) == {}
    assert words.CONFIG_NOT_WRITTEN == "not changed: a file of this change could not be written, so nothing of it is kept; try again in a while"
    assert [r[2] for r in rows(box.y)] == ["refused"] * 6 and same(box)
    logged = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("config: refused ") and m.endswith(words.CONFIG_NOT_WRITTEN) for m in logged) == 6
    for said in ([json.dumps(a) for a in answers] + logged + [repr(rows(box.y))]):
        assert why not in said and str(box.tmp) not in said and TOKEN not in said, said


def test_t18_a_put_back_that_fails_keeps_the_backup_and_says_so_and_a_webhook_not_taken_back_is_said(box, monkeypatch):
    real = daemon.write_private
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    monkeypatch.setattr(setup, "senders", lambda text, ids: text.replace("quiet_seconds = 240", "quiet_seconds = 1"))
    n = []

    def write(path, text, mode=0o600):
        if path.name == "yerkd.toml" and (n.append(1) or len(n) > 1):         # the put back's write
            raise OSError(5, "made-up-error-text")
        return real(path, text, mode)
    monkeypatch.setattr(daemon, "write_private", write)
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_NOT_PUT_BACK}
    assert [k.read_bytes() for k in (box.priv / "backups").iterdir()] == [YERKD.encode()] and box.dc.test_senders == {55}

    async def no(address):
        raise RuntimeError(f"made-up refusal on {address}")

    def broken(fd, data):
        raise OSError(28, "made-up-error-text")
    monkeypatch.setattr(daemon, "fill", broken)
    monkeypatch.setattr(box.y, "webhook_drop", no, raising=False)
    got = config(box, "test-sender-make", to="her-room", name="tryout")
    assert got == {"ok": False, "line": words.CONFIG_HOOK_LEFT.format(name="tryout", room="her-room")} and secrets(box) == ["discord.token"]
    assert TOKEN not in json.dumps(got) and [r[2] for r in rows(box.y)] == ["left", "left"]        # K18: each leaves what it says


# T19: the re-judge's tests of the breaks that lived (B6b, M2, M3, M4, M7) and of the rule (q2i, q2ii, q4, q5), as this file's

def hook_address(host="discord.com", wid=HOOK_ID):
    return "/".join(["https:", "", host, "api", "webhooks", wid, TOKEN])


def test_t19_q3_the_reservation_is_there_empty_and_0600_at_the_make_and_a_file_there_before_is_never_written_over(box, caplog, monkeypatch):
    caplog.set_level(logging.INFO)
    kept, make, seen = box.priv / "secrets" / "tryout.webhook", box.fake.create_webhook, []

    async def racing(cid, *, name):
        seen.append((kept.read_bytes(), stat.S_IMODE(os.lstat(kept).st_mode)))
        with pytest.raises(FileExistsError):                                  # a key that would land now meets the reservation
            os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        return await make(cid, name=name)
    box.fake.create_webhook = racing
    got = config(box, "test-sender-make", to="her-room", name="tryout")
    assert got["ok"] and seen == [(b"", 0o600)] and kept.read_text() == ADDRESS + "\n"
    (other := box.priv / "secrets" / "other.webhook").write_bytes(THEIRS)
    assert config(box, "test-sender-make", to="her-room", name="other") == {"ok": False, "line": words.CONFIG_HOOK_THERE.format(name="other")}
    assert other.read_bytes() == THEIRS and box.fake.made == [(ROOM_CH, "tryout")] and len(seen) == 1   # nothing made, nothing written over
    assert rows(box.y)[1] == ("example-room", "config", "refused", TOOL, "test-sender-make", "test-sender-make, room example-room, key other.webhook")
    dropped = []

    async def drop(address):
        dropped.append(address)

    async def landing(cid, *, name):                                          # another file takes the name while Discord makes it
        (p := box.priv / "secrets" / f"{name}.webhook").unlink()
        p.write_bytes(THEIRS)
        return await make(cid, name=name)
    box.fake.create_webhook = landing
    monkeypatch.setattr(box.y, "webhook_drop", drop, raising=False)
    last = config(box, "test-sender-make", to="her-room", name="landed")
    assert last == {"ok": False, "line": words.CONFIG_HOOK_THERE.format(name="landed")}
    assert (box.priv / "secrets" / "landed.webhook").read_bytes() == THEIRS and dropped == [ADDRESS + "-again"]   # its webhook taken back

    async def written_into(cid, *, name):                                     # the re-judge's road: a key written at the name meanwhile
        (box.priv / "secrets" / f"{name}.webhook").write_bytes(THEIRS)
        return await make(cid, name=name)
    box.fake.create_webhook = written_into
    into = config(box, "test-sender-make", to="her-room", name="into")
    assert into == {"ok": False, "line": words.CONFIG_HOOK_THERE.format(name="into")} and len(dropped) == 2
    assert (box.priv / "secrets" / "into.webhook").read_bytes() == THEIRS                       # never written over, never removed
    assert box.dc.test_senders == {55, 22} and len(box.fake.made) == 3
    said_nowhere(got, caplog, box, json.dumps(last), json.dumps(into))


def test_t19_m2_an_address_on_any_other_host_is_refused_and_never_asked(box):
    for host in ("example.invalid", "discord.com.example.invalid", "\x40".join(["discord.com", "example.invalid"]), "discordxcom"):
        (box.work / "hook.url").write_text(hook_address(host) + "\n")
        assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_NOT_HOOK}, host
    assert box.fake.asked == [] and same(box)


def test_t19_m3_a_record_of_another_webhook_is_never_taken(box, monkeypatch):
    (box.work / "hook.url").write_text(ADDRESS + "\n")

    async def other(address):
        box.fake.asked.append(address)
        return {"id": "31", "type": 1, "channel_id": str(ROOM_CH)}
    monkeypatch.setattr(box.y, "webhook_get", other)
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_NO_ROOM}
    assert same(box) and box.fake.asked == [ADDRESS]


def test_t19_m4_discord_is_asked_and_told_on_the_address_alone_10_s_with_no_redirect_followed(box, monkeypatch):
    import aiohttp
    seen = []

    class Answer:
        def raise_for_status(self):
            return None

        async def json(self):
            return {"id": HOOK_ID, "channel_id": str(ROOM_CH)}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Session:
        def __init__(self, **kw):
            seen.append(("session", kw))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def get(self, url, **kw):
            seen.append(("get", url, kw))
            return Answer()

        def delete(self, url, **kw):
            seen.append(("delete", url, kw))
            return Answer()
    monkeypatch.setattr(aiohttp, "ClientSession", Session)
    assert asyncio.run(daemon.Yerkd.webhook_get(box.y, ADDRESS)) == {"id": HOOK_ID, "channel_id": str(ROOM_CH)}
    assert asyncio.run(daemon.Yerkd.webhook_drop(box.y, ADDRESS)) is None
    assert [s[:2] for s in seen] == [("session", {"timeout": seen[0][1]["timeout"]}), ("get", ADDRESS), ("session", {"timeout": seen[2][1]["timeout"]}),
                                     ("delete", ADDRESS)]
    assert seen[1][2] == seen[3][2] == {"allow_redirects": False} and seen[0][1]["timeout"].total == seen[2][1]["timeout"].total == 10


def test_t19_m7_the_start_step_never_waits_on_a_restart_in_flight(box):
    setup.keep_waits(box.state, {"unit": "yerkd-standin", "changes": [{"name": "config restart", "op": "restart", "room": "example-room"}]})
    before = set(box.y.later)

    async def go():
        await asyncio.wait_for(box.y.told_soon(), 30)                         # returns at once: say_told on its own task
        mine = set(box.y.later) - before
        assert len(mine) == 1 and not next(iter(mine)).done()
        for t in mine:
            t.cancel()
        await asyncio.gather(*mine, return_exceptions=True)
    asyncio.run(go())


def test_t19_q2i_a_put_back_writes_nothing(box):
    multi = YERKD.replace(SENDERS, "test_senders = [\n  55,\n]\n")             # a multi-line array: the add is put back
    (box.priv / "yerkd.toml").write_text(multi)
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_PUT_BACK}
    assert not (box.priv / "backups").exists() and (box.priv / "yerkd.toml").read_text() == multi


def test_t19_q2ii_no_make_answered_refused_leaves_a_key_or_a_webhook(box, monkeypatch):
    make, live, dropped = box.fake.create_webhook, [], []

    async def counted(cid, *, name):
        got = await make(cid, name=name)
        live.append(name)
        return got

    async def drop(address):
        dropped.append(address)

    def broken(fd, data):
        raise OSError(28, "made-up-error-text")

    class Down(Exception):
        status = 503

    async def down(address):
        raise Down("503")
    box.fake.create_webhook = counted
    monkeypatch.setattr(box.y, "webhook_drop", drop, raising=False)
    monkeypatch.setattr(box.y, "webhook_get", down)
    assert config(box, "test-sender-make", to="her-room", name="tryout")["ok"] is True       # its add refused: made, said, not refused
    (box.priv / "secrets" / "there.webhook").write_bytes(THEIRS)
    keys = secrets(box)
    for name, road in (("there", lambda: None), ("refused", lambda: setattr(box.fake, "refuse", no_make())),
                       ("unkept", lambda: (setattr(box.fake, "refuse", None), monkeypatch.setattr(daemon, "fill", broken)))):
        road()
        assert config(box, "test-sender-make", to="her-room", name=name)["ok"] is False, name
        assert (secrets(box), len(live) - len(dropped)) == (keys, 1), name
    assert [r[2] for r in rows(box.y)] == ["made", "refused", "refused", "refused"]


def test_t19_q4_a_told_line_never_goes_into_a_room_with_people(box):
    posted: list[tuple[str, str]] = []

    async def notify(room, text):
        posted.append((room, text))
        return ["1"]
    box.dc.notify = notify
    line = f"{words.NOT_DONE} " + words.SETUP_PUT_BACK.format(unit="yerkd-standin", s="60", names="added second-on-yerk and restart config restart")
    setup.told(box.state, [{"name": "config restart", "op": "restart", "room": "example-room"}], line)
    setup.told(box.state, [{"name": "config restart", "op": "restart", "room": "her-room"}], line)   # a name now a person's room's
    box.y.room_confs["example-room"].update(privacy="family", people=[31])     # switched to people before the next start
    asyncio.run(box.y.say_told(wait=0.0, every=0.01))
    assert [r for r, _ in posted if not box.y.owner(r)] == []


def test_t19_q5_a_crlf_yerkd_toml_keeps_every_other_byte(box):
    text = YERKD.replace("\n", "\r\n")
    (box.priv / "yerkd.toml").write_bytes(text.encode())
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    assert config(box, "test-sender-add", file="hook.url")["ok"]
    a, b = text.encode().splitlines(keepends=True), (box.priv / "yerkd.toml").read_bytes().splitlines(keepends=True)
    assert sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b)) == 1


# fix 2: a call that leaves anything is never refused, a cancelled call still ends in its row, the reservation as it was made

OWN = "example-room"


def made_row(name="tryout"):
    return (OWN, "config", "done", TOOL, "test-sender-make", f"test-sender-make, room example-room, key {name}.webhook, id 22, her-room's channel")


def logged(caplog):
    return [r.getMessage() for r in caplog.records]


def test_t20_a_make_whose_webhook_cannot_be_taken_back_is_left_never_refused_and_its_token_is_said_nowhere(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    def broken(fd, data):
        raise OSError(28, "made-up-error-text")

    async def no(address):
        raise RuntimeError(f"made-up refusal on {address}")                  # an error whose text holds the address
    monkeypatch.setattr(daemon, "fill", broken)
    monkeypatch.setattr(box.y, "webhook_drop", no, raising=False)
    got = config(box, "test-sender-make", to="her-room", name="tryout")
    line = words.CONFIG_HOOK_LEFT.format(name="tryout", room="her-room")
    assert line == ("not made: its address could not be kept, and Discord did not take back webhook tryout on her-room's channel: "
                    "remove it in that channel's settings")
    assert got == {"ok": False, "line": line}
    assert rows(box.y) == [(OWN, "config", "left", TOOL, "test-sender-make", "test-sender-make, room example-room, key tryout.webhook")]
    assert f"config: left test-sender-make, room example-room, key tryout.webhook: {line}" in logged(caplog)
    assert same(box) and box.fake.made == [(ROOM_CH, "tryout")]             # nothing on disk; the webhook on Discord, said
    said_nowhere(got, caplog, box)


def test_t21_a_make_answered_without_its_token_is_taken_back_by_its_id_and_without_its_id_is_left_never_did_not_make(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    answers = [{"id": HOOK_ID, "type": 1, "name": "tryout"},                 # no token: taken back by its id
               {"id": HOOK_ID, "type": 1, "name": "second"},                 # no token, and the take back by its id fails
               {"type": 1, "name": "third", "token": TOKEN}]                 # no id: nothing to take it back by

    async def half(cid, *, name):
        box.fake.made.append((cid, name))
        return answers[len(box.fake.made) - 1]

    async def unmake(wid):
        box.fake.unmade.append(wid)
        if len(box.fake.unmade) > 1:
            raise RuntimeError("made-up refusal")
    box.fake.create_webhook = half
    monkeypatch.setattr(box.y, "webhook_unmake", unmake, raising=False)
    got = [config(box, "test-sender-make", to="her-room", name=n) for n in ("tryout", "second", "third")]
    back = words.CONFIG_HOOK_HALF.format(name="tryout")
    assert back == "not made: Discord made webhook tryout but answered without its address, so Yerk took it back; try again in a while"
    left = [words.CONFIG_HOOK_UNSAID.format(name=n, room="her-room") for n in ("second", "third")]
    assert left[0] == ("not made: Discord made webhook second on her-room's channel but answered without its address, and Yerk could "
                       "not take it back: remove it in that channel's settings")
    assert got == [{"ok": False, "line": back}, {"ok": False, "line": left[0]}, {"ok": False, "line": left[1]}]
    assert box.fake.unmade == [22, 22] and box.fake.dropped == [] and same(box)
    assert [r[2] for r in rows(box.y)] == ["refused", "left", "left"]
    assert [r[5] for r in rows(box.y)] == ["test-sender-make, room example-room, her-room's channel, id 22",
                                           "test-sender-make, room example-room, her-room's channel, id 22",
                                           "test-sender-make, room example-room, her-room's channel"]
    assert not [g for g in got if "did not make" in g["line"] or g["line"] == words.CONFIG_DISCORD_NO]
    said_nowhere(got[0], caplog, box, *map(json.dumps, got))


def test_t22_a_put_back_that_fails_is_left_with_its_backup_0600_and_says_to_put_it_back_before_yerk_restarts(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    real, n, why, bad = daemon.write_private, [], "made-up-error-text", "test_senders = [\n"     # a text that does not read

    def write(path, text, mode=0o600):
        if path.name == "yerkd.toml" and (n.append(1) or len(n) % 2 == 0):    # each call's put back fails, its first write not
            raise OSError(28, why, str(path))
        return real(path, text, mode)
    monkeypatch.setattr(daemon, "write_private", write)
    monkeypatch.setattr(setup, "senders", lambda text, ids: text + bad)
    line = words.CONFIG_NOT_PUT_BACK
    assert line == ("not changed in the running set: yerkd.toml could not be put back as it was; its copy from before this change "
                    "stays in the private folder's backups: put it back by hand before Yerk restarts")
    answers = [config(box, "test-sender-add", file="hook.url")]
    assert answers[0] == {"ok": False, "line": line} and box.dc.test_senders == {55}
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() + bad.encode()           # what is left, and said
    kept = list((box.priv / "backups").iterdir())
    assert [k.read_bytes() for k in kept] == [YERKD.encode()] and stat.S_IMODE(kept[0].stat().st_mode) == 0o600
    (box.priv / "yerkd.toml").write_bytes(YERKD.encode())                    # put back by hand; then a remove and a make
    answers.append(config(box, "test-sender-remove", hook="55"))
    assert answers[1] == {"ok": False, "line": line} and box.dc.test_senders == {55}
    (box.priv / "yerkd.toml").write_bytes(YERKD.encode())
    answers.append(config(box, "test-sender-make", to="her-room", name="tryout"))
    assert answers[2] == {"ok": False, "line": "\n".join([words.CONFIG_MADE.format(name="tryout", room="her-room"), line,
                                                          words.CONFIG_ADD_LATER.format(name="tryout")])}
    assert rows(box.y) == [(OWN, "config", "left", TOOL, "test-sender-add", "test-sender-add, room example-room, id 22"),
                           (OWN, "config", "left", TOOL, "test-sender-remove", "test-sender-remove, room example-room, id 55"),
                           (OWN, "config", "left", TOOL, "test-sender-make", "test-sender-make, room example-room, key tryout.webhook, id 22")]
    assert len(list((box.priv / "backups").iterdir())) == 3 and box.dc.test_senders == {55} and "/" not in line
    for said in [json.dumps(a) for a in answers] + logged(caplog) + [repr(rows(box.y))]:
        assert why not in said and str(box.tmp) not in said and TOKEN not in said, said


def test_t22_a_refused_call_whose_own_file_cannot_be_taken_out_again_is_left_and_names_it(box, monkeypatch, caplog):
    """K18's re-read of every other refused road: the one way one leaves a file is its own file's removal failing after the step
    that failed (the reservation, a key's first bytes, the backup of yerkd.toml); each is left, and said with no path."""
    caplog.set_level(logging.INFO)
    real, fill, why = Path.unlink, daemon.fill, "made-up-error-text"

    def stuck(self, missing_ok=False):
        if self.parent.name in ("secrets", "backups") and self.name != "discord.token":
            raise OSError(30, why, str(self))
        return real(self, missing_ok=missing_ok)

    def half(fd, data):
        os.write(fd, data[:5])
        raise OSError(28, why)
    monkeypatch.setattr(Path, "unlink", stuck)
    box.fake.refuse = no_make()
    got = [config(box, "test-sender-make", to="her-room", name="tryout")]
    box.fake.refuse = None
    monkeypatch.setattr(daemon, "fill", half)
    (box.work / "caught.txt").write_bytes(KEY)
    got.append(config(box, "key-put", name="caught", file="caught.txt"))
    monkeypatch.setattr(daemon, "fill", fill)
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    monkeypatch.setattr(setup, "senders", lambda text, ids: text.replace("quiet_seconds = 240", "quiet_seconds = 1"))
    got.append(config(box, "test-sender-add", file="hook.url"))
    stays = words.CONFIG_STAYS.format
    assert stays(what="x") == "left: x could not be taken out again; remove it by hand"
    assert words.CONFIG_COPY == "this change's copy of yerkd.toml in the private folder's backups"
    assert got == [{"ok": False, "line": words.CONFIG_DISCORD_NO + "\n" + stays(what="tryout.webhook in the secrets folder")},
                   {"ok": False, "line": words.CONFIG_NOT_WRITTEN + "\n" + stays(what="key caught in the secrets folder")},
                   {"ok": False, "line": words.CONFIG_PUT_BACK + "\n" + stays(what=words.CONFIG_COPY)}]
    assert [r[2] for r in rows(box.y)] == ["left"] * 3 and box.dc.test_senders == {55}
    assert secrets(box) == ["caught", "discord.token", "tryout.webhook"] and (box.work / "caught.txt").read_bytes() == KEY
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and len(list((box.priv / "backups").iterdir())) == 1
    for said in [json.dumps(g) for g in got] + logged(caplog) + [repr(rows(box.y))]:
        assert why not in said and str(box.tmp) not in said and TOKEN not in said and "made-up-key" not in said, said


def test_t22_a_restart_whose_start_fails_and_whose_waiting_record_cannot_be_taken_out_again_is_left(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    quiet, keep, why = Quiet(monkeypatch), setup.keep_waits, "made-up-error-text"

    def no_start(argv):
        quiet.started.append(argv)
        raise OSError(5, why)

    def stuck(folder, d):
        if not d.get("changes"):
            raise OSError(30, why, str(folder))
        keep(folder, d)
    monkeypatch.setattr(setup, "begin", no_start)
    monkeypatch.setattr(setup, "keep_waits", stuck)
    got = config(box, "restart")
    line = words.CONFIG_WAIT_LEFT
    assert line == ("not started: the restart could not start, and its waiting record could not be taken out again: remove "
                    "setup-restart.json from Yerk's state folder by hand before the next restart")
    assert got == {"ok": False, "line": line} and len(quiet.started) == 1 and setup.WAITS == "setup-restart.json"
    assert [c["room"] for c in setup.waits(box.state)["changes"]] == ["example-room"]        # what is left, and said
    assert rows(box.y) == [(OWN, "config", "left", TOOL, "restart", "restart, room example-room")]
    for said in [json.dumps(got)] + logged(caplog) + [repr(rows(box.y))]:
        assert why not in said and str(box.tmp) not in said, said


def hold(box, monkeypatch, at, reached, free):
    """The call held at `at` until `free` is set: Discord making the webhook, Discord asked for it after, or yerkd.toml written."""
    if at == "make":
        make = box.fake.create_webhook

        async def making(cid, *, name):
            reached.set()
            while not free.is_set():
                await asyncio.sleep(0.01)
            return await make(cid, name=name)
        box.fake.create_webhook = making
    elif at == "asked":
        get = box.fake.get

        async def asking(address):
            reached.set()
            while not free.is_set():
                await asyncio.sleep(0.01)
            return await get(address)
        monkeypatch.setattr(box.y, "webhook_get", asking)
    else:
        write, loop = box.y.senders_write, asyncio.get_running_loop()

        def writing(wid, add):
            loop.call_soon_threadsafe(reached.set)
            free.wait(60)
            return write(wid, add)
        monkeypatch.setattr(box.y, "senders_write", writing)


@pytest.mark.parametrize("kind, at", [("test-sender-make", "make"), ("test-sender-make", "asked"), ("test-sender-make", "written"),
                                      ("test-sender-add", "asked"), ("test-sender-add", "written")])
def test_t23_a_call_cancelled_at_each_await_ends_in_its_row_and_holds_the_lock_until_its_last_write_ends(box, monkeypatch, caplog, kind, at):
    caplog.set_level(logging.INFO)
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    waited = []

    async def go():
        reached, free = asyncio.Event(), threading.Event()
        hold(box, monkeypatch, at, reached, free)
        t = asyncio.ensure_future(box.y.tool_config(OWN, kind, "her-room", "tryout", "hook.url" if kind == "test-sender-add" else "", "", ASK))
        await asyncio.wait_for(reached.wait(), 30)
        t.cancel()                                                            # the MCP client's notifications/cancelled
        with pytest.raises(asyncio.CancelledError):
            await t
        second = asyncio.ensure_future(box.y.tool_config(OWN, "test-sender-remove", "", "", "", "31", ASK))
        await asyncio.sleep(0.05)
        waited.append(not second.done())                                      # on rooms_lock, while the first is held
        free.set()
        return await asyncio.wait_for(second, 30)
    assert asyncio.run(go()) == {"ok": False, "line": words.CONFIG_NOT_SENDER.format(id="31")} and waited == [True]
    first = made_row() if kind == "test-sender-make" else (OWN, "config", "done", TOOL, kind, "test-sender-add, room example-room, id 22, her-room's channel")
    assert rows(box.y) == [first, (OWN, "config", "refused", TOOL, "test-sender-remove", "test-sender-remove, room example-room, id 31")]
    assert [m for m in logged(caplog) if m.startswith(f"config: done {first[5]}: ")]
    assert box.dc.test_senders == {55, 22} and tomllib.loads((box.priv / "yerkd.toml").read_text())["discord"]["test_senders"] == [55, 22]
    assert kind != "test-sender-make" or (box.priv / "secrets" / "tryout.webhook").read_text() == ADDRESS + "\n"
    for said in logged(caplog) + [repr(rows(box.y))]:
        assert TOKEN not in said and "webhooks/" not in said and str(box.tmp) not in said, said


def test_t23_yerkd_s_stop_lets_a_config_call_in_flight_end_with_its_row_before_the_channel_closes(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(daemon, "notify", lambda *a: None)
    at_close = []

    async def go():
        reached, free = asyncio.Event(), threading.Event()
        hold(box, monkeypatch, "make", reached, free)
        t = asyncio.ensure_future(box.y.tool_config(OWN, "test-sender-make", "her-room", "tryout", "", "", ASK))
        await asyncio.wait_for(reached.wait(), 30)
        monkeypatch.setattr(box.y, "rooms", {})                                # no room's process to end here
        loop = asyncio.get_running_loop()
        loop.call_later(0.05, os.kill, os.getpid(), signal.SIGTERM)
        loop.call_later(0.4, free.set)                                        # Discord answers inside the stop's cap

        async def close():                                                    # the channel closed: the rows by then
            at_close.append([r[2] for r in rows(box.y)])
        await box.y.until_stopped([asyncio.ensure_future(asyncio.Event().wait())], close)
        free.set()
        return await asyncio.wait_for(t, 30)
    assert asyncio.run(go())["ok"] is True
    assert at_close == [["done"]] and rows(box.y) == [made_row()]


def test_t23_a_write_in_flight_at_the_stop_s_cap_runs_to_its_end_and_the_call_ends_in_its_row(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    (box.work / "hook.url").write_text(ADDRESS + "\n")

    async def go():
        reached, free = asyncio.Event(), threading.Event()
        hold(box, monkeypatch, "written", reached, free)
        t = asyncio.ensure_future(box.y.tool_config(OWN, "test-sender-add", "", "", "hook.url", "", ASK))
        await asyncio.wait_for(reached.wait(), 30)
        asyncio.get_running_loop().call_later(0.2, free.set)                 # yerkd.toml's write ends past the cap
        await box.y.configs_end(0.05)
        return await asyncio.wait_for(t, 30)
    assert asyncio.run(go()) == {"ok": True, "line": added()}
    assert rows(box.y) == [(OWN, "config", "done", TOOL, "test-sender-add", "test-sender-add, room example-room, id 22, her-room's channel")]
    assert box.dc.test_senders == {55, 22} and tomllib.loads((box.priv / "yerkd.toml").read_text())["discord"]["test_senders"] == [55, 22]


def stopped_at(box, call, hang, cap=0.05):
    """`call` run as a task until `hang` holds it on an await for good, then yerkd's stop's own step for config calls with `cap`
    seconds (configs_end): the call cut. Then a second call (a remove of an id not there) runs: the lock was let go."""
    async def go():
        reached = asyncio.Event()
        hang(reached)
        t = asyncio.ensure_future(call())
        await asyncio.wait_for(reached.wait(), 30)
        await box.y.configs_end(cap)
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(t, 30)
        return await asyncio.wait_for(box.y.tool_config(OWN, "test-sender-remove", "", "", "", "31", ASK), 30)
    return asyncio.run(go())


def test_t23_a_call_past_the_stop_s_cap_is_cut_and_its_row_says_what_it_reached(box, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    (box.work / "hook.url").write_text(ADDRESS + "\n")

    def asked(reached):
        async def get(address):
            reached.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(box.y, "webhook_get", get)
    not_there = {"ok": False, "line": words.CONFIG_NOT_SENDER.format(id="31")}
    assert stopped_at(box, lambda: box.y.tool_config(OWN, "test-sender-make", "her-room", "tryout", "", "", ASK), asked) == not_there
    assert stopped_at(box, lambda: box.y.tool_config(OWN, "test-sender-add", "", "", "hook.url", "", ASK), asked) == not_there
    stopped = words.CONFIG_STOPPED
    assert stopped == "not changed: Yerk stopped before this change was made"
    made = "\n".join([words.CONFIG_MADE.format(name="tryout", room="her-room"), stopped, words.CONFIG_ADD_LATER.format(name="tryout")])
    assert [r[2] for r in rows(box.y)] == ["made", "refused", "refused", "refused"]
    assert rows(box.y)[0] == (OWN, "config", "made", TOOL, "test-sender-make", "test-sender-make, room example-room, key tryout.webhook")
    assert f"config: made test-sender-make, room example-room, key tryout.webhook: {made}" in logged(caplog)
    assert f"config: refused test-sender-add, room example-room: {stopped}" in logged(caplog)
    assert (box.priv / "secrets" / "tryout.webhook").read_text() == ADDRESS + "\n" and box.fake.made == [(ROOM_CH, "tryout")]
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and box.dc.test_senders == {55} and not (box.priv / "backups").exists()
    for said in logged(caplog) + [repr(rows(box.y))]:
        assert TOKEN not in said and "webhooks/" not in said and str(box.tmp) not in said, said


def test_t24_a_hard_link_to_the_reservation_or_its_mode_opened_while_discord_makes_it_refuses_and_writes_nothing(box, caplog):
    caplog.set_level(logging.INFO)
    make, s = box.fake.create_webhook, box.priv / "secrets"

    def acting(act):
        async def made(cid, *, name):
            act(s / f"{name}.webhook")
            return await make(cid, name=name)
        box.fake.create_webhook = made
    acting(lambda p: os.link(p, box.work / "copy.webhook"))                   # another link to the reservation
    got = [config(box, "test-sender-make", to="her-room", name="linked")]
    acting(lambda p: os.chmod(p, 0o644))                                      # the reservation's mode opened
    got.append(config(box, "test-sender-make", to="her-room", name="opened"))
    acting(lambda p: p.unlink())                                              # the reservation removed: no other's file there
    got.append(config(box, "test-sender-make", to="her-room", name="gone"))
    assert got == [{"ok": False, "line": words.CONFIG_HOOK_THERE.format(name=n)} for n in ("linked", "opened")] + [
        {"ok": False, "line": words.CONFIG_NOT_WRITTEN}]
    assert (box.work / "copy.webhook").read_bytes() == b"" and (s / "linked.webhook").read_bytes() == b""
    assert (s / "opened.webhook").read_bytes() == b"" and not os.path.lexists(s / "gone.webhook") and box.dc.test_senders == {55}
    assert box.fake.dropped == [ADDRESS, ADDRESS + "-again", ADDRESS + "-again"] and box.fake.asked == []
    assert [r[2] for r in rows(box.y)] == ["refused"] * 3
    said_nowhere(got[0], caplog, box, json.dumps(got[1]), (box.work / "copy.webhook").read_text())


# T25: the re-judge's tests of the breaks that lived under this file (R1, R2, R3, R7, R8), as this file's

def test_t25_q1_a_stop_past_its_cap_while_discord_makes_it_takes_the_reservation_back_and_its_row_is_left(box, caplog):
    """The re-judge's cancel while Discord makes it, with K19: the call's own cancel no longer reaches the make, so yerkd's stop
    past its cap is what cuts it; its row is now written, as left, before and after Discord made the webhook."""
    caplog.set_level(logging.INFO)

    def at_make(on):
        def hang(reached):
            async def make(cid, *, name):
                if on:                                                        # Discord made it; its answer never reached the call
                    box.fake.made.append((cid, name))
                reached.set()
                await asyncio.Event().wait()
            box.fake.create_webhook = make
        return hang
    for name, on in (("before", False), ("after", True)):
        got = stopped_at(box, lambda n=name: box.y.tool_config(OWN, "test-sender-make", "her-room", n, "", "", ASK), at_make(on))
        assert got == {"ok": False, "line": words.CONFIG_NOT_SENDER.format(id="31")}       # the next call ran: the lock let go
        assert not os.path.lexists(box.priv / "secrets" / f"{name}.webhook")                # the reservation taken back
    line = words.CONFIG_STOPPED_MAKE.format(name="after", room="her-room")
    assert line == "not made: Yerk stopped while Discord made webhook after on her-room's channel: if it is there, remove it in that channel's settings"
    assert [r[2] for r in rows(box.y)] == ["left", "refused", "left", "refused"]
    assert rows(box.y)[2] == (OWN, "config", "left", TOOL, "test-sender-make", "test-sender-make, room example-room, her-room's channel")
    assert f"config: left test-sender-make, room example-room, her-room's channel: {line}" in logged(caplog)
    assert box.fake.made == [(ROOM_CH, "after")] and box.fake.dropped == [] and same(box)


def test_t25_q1_a_name_taken_while_discord_makes_it_and_the_make_failing_leaves_the_other_s_file(box):
    make = box.fake.create_webhook

    async def landed_then_fail(cid, *, name):
        (p := box.priv / "secrets" / f"{name}.webhook").unlink()
        p.write_bytes(THEIRS)
        box.fake.refuse = no_make()
        return await make(cid, name=name)
    box.fake.create_webhook = landed_then_fail
    got = config(box, "test-sender-make", to="her-room", name="tryout")
    assert got == {"ok": False, "line": words.CONFIG_DISCORD_NO} and (box.priv / "secrets" / "tryout.webhook").read_bytes() == THEIRS
    assert box.fake.dropped == [] and [r[2] for r in rows(box.y)] == ["refused"]


def test_t25_q3_a_refused_call_never_removes_a_backups_folder_it_did_not_make(box, monkeypatch):
    (box.priv / "backups").mkdir(mode=0o700)                                  # the owner's own, empty
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    monkeypatch.setattr(setup, "senders", lambda text, ids: text.replace("quiet_seconds = 240", "quiet_seconds = 1"))
    assert config(box, "test-sender-add", file="hook.url") == {"ok": False, "line": words.CONFIG_PUT_BACK}
    assert (box.priv / "backups").is_dir() and list((box.priv / "backups").iterdir()) == []


def test_t25_q6_a_secrets_or_backups_folder_that_cannot_be_made_refuses_with_nothing_left(box, caplog):
    caplog.set_level(logging.INFO)
    (box.work / "hook.url").write_text(ADDRESS + "\n")
    (box.work / "caught.txt").write_bytes(KEY)
    for p in (box.priv / "secrets").iterdir():
        p.unlink()
    (box.priv / "secrets").rmdir()
    before, mode = sorted(p.name for p in box.priv.iterdir()), stat.S_IMODE(box.priv.stat().st_mode)
    box.priv.chmod(0o500)
    try:
        got = [config(box, "test-sender-make", to="her-room", name="tryout"), config(box, "key-put", name="caught", file="caught.txt"),
               config(box, "test-sender-add", file="hook.url")]
    finally:
        box.priv.chmod(mode)
    assert got == [{"ok": False, "line": words.CONFIG_NOT_WRITTEN}] * 3
    assert not (box.priv / "secrets").exists() and not (box.priv / "backups").exists() and box.fake.made == []
    assert (box.priv / "yerkd.toml").read_bytes() == YERKD.encode() and (box.work / "caught.txt").read_bytes() == KEY
    assert sorted(p.name for p in box.priv.iterdir()) == before                # no temp file of a write left
    assert [r[2] for r in rows(box.y)] == ["refused"] * 3
    for said in [json.dumps(g) for g in got] + logged(caplog) + [repr(rows(box.y))]:
        assert str(box.tmp) not in said and "Permission" not in said and TOKEN not in said, said


def test_t26_a_make_whose_answer_never_comes_back_is_left_and_says_it_may_be_there(box, caplog):
    """A make Discord may have performed whose answer never came back as Discord's own no (a 5xx after the make, a dropped
    connection, a client timeout): left, ok false, its line saying the webhook may be on the channel and how to remove it,
    the reservation taken back and nothing added; Discord's own no (an answer in the 400s) stays refused, nothing left."""
    caplog.set_level(logging.INFO)
    keys, toml = secrets(box), (box.priv / "yerkd.toml").read_bytes()
    maybe = words.CONFIG_HOOK_MAYBE.format(name="tryout", room="her-room")
    assert maybe == ("not made as far as Yerk knows: Discord's answer to making webhook tryout on her-room's channel never "
                     "came back: if it is there, remove it in that channel's settings")
    for err in (discord.DiscordServerError(NS(status=502, reason="Bad Gateway"), "made-up"), ConnectionResetError("made-up"),
                asyncio.TimeoutError()):
        box.fake.refuse = err
        assert config(box, "test-sender-make", to="her-room", name="tryout") == {"ok": False, "line": maybe}, repr(err)
        assert secrets(box) == keys and (box.priv / "yerkd.toml").read_bytes() == toml, repr(err)
    for err, line in ((no_make(), words.CONFIG_DISCORD_NO),
                      (discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50013, "message": "Missing Permissions"}),
                       words.CONFIG_NO_WEBHOOKS.format(room="her-room"))):
        box.fake.refuse = err
        assert config(box, "test-sender-make", to="her-room", name="tryout") == {"ok": False, "line": line}, repr(err)
        assert secrets(box) == keys and (box.priv / "yerkd.toml").read_bytes() == toml, repr(err)
    assert [r[2] for r in rows(box.y)] == ["left"] * 3 + ["refused"] * 2 and box.dc.test_senders == {55}
    assert box.fake.made == [(ROOM_CH, "tryout")] * 5
    for said in logged(caplog) + [repr(rows(box.y))]:
        assert TOKEN not in said and str(box.tmp) not in said, said


class Posts:
    """Discord stood in under both roads a make could take: the bot's REST client's own session (discord.py, which sends a
    POST again after a 5xx) and a session the daemon opens itself; every POST is counted and takes the next answer."""

    def __init__(self, answers):
        self.answers, self.sent = list(answers), []

    def __call__(self, *args, **kw):                   # aiohttp.ClientSession(...), opened by the daemon itself
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def request(self, method, url, **kw):
        self.sent.append((method, url, kw))
        answer = self.answers.pop(0)

        class Ctx:
            async def __aenter__(self):
                return answer

            async def __aexit__(self, *exc):
                return False
        return Ctx()


class Answered:
    """One answer of Discord's to a POST: its status and its JSON body."""

    def __init__(self, status, body):
        self.status, self.reason, self.body, self.headers = status, "made-up", body, {"content-type": "application/json"}

    async def text(self, encoding="utf-8"):
        return json.dumps(self.body)

    async def json(self, **kw):
        return self.body


BOT = "made-up-bot-token-of-this-test"


def test_t27_a_make_is_one_post_never_sent_again_so_discord_s_no_on_it_means_nothing_was_made(box, monkeypatch, caplog):
    """The make is ONE POST of the bot's, never sent again: the bot's own client sends a POST again after a 5xx, so a try
    Discord made a webhook on whose answer was lost sat beside the next try's answer, and a no on that next try was told
    "Discord did not make the webhook". After one POST: a 5xx is left and says the webhook may be there, a 4xx refused, a
    200 made; the POST is on the channel's webhooks with the bot's token in its header alone, no redirect followed."""
    import aiohttp
    caplog.set_level(logging.INFO)
    monkeypatch.delattr(box.y, "webhook_make", raising=False)          # the daemon's own make, not the stand-in's
    keys, toml = secrets(box), (box.priv / "yerkd.toml").read_bytes()
    made = {"id": HOOK_ID, "type": 1, "channel_id": str(ROOM_CH), "name": "tryout", "token": TOKEN}
    maybe = {"ok": False, "line": words.CONFIG_HOOK_MAYBE.format(name="tryout", room="her-room")}

    def make(answers):
        posts = Posts(answers)
        monkeypatch.setattr(aiohttp, "ClientSession", posts)

        async def go():
            c = discord.http.HTTPClient(asyncio.get_running_loop())
            c._HTTPClient__session, c.token = posts, BOT
            c._global_over = asyncio.Event()
            c._global_over.set()
            box.dc.client.http = c
            return await box.y.tool_config("example-room", "test-sender-make", "her-room", "tryout", "", "", ASK)
        return asyncio.run(go()), posts

    for answers, want in (([Answered(502, {"message": "made-up"}), Answered(400, {"code": 30007, "message": "made-up"})], maybe),
                          ([Answered(504, {"message": "made-up"}), Answered(200, made)], maybe),
                          ([Answered(400, {"code": 50035, "message": "made-up"})], {"ok": False, "line": words.CONFIG_DISCORD_NO}),
                          ([Answered(403, {"code": 50013, "message": "made-up"})],
                           {"ok": False, "line": words.CONFIG_NO_WEBHOOKS.format(room="her-room")})):
        got, posts = make(answers)
        assert len(posts.sent) == 1, (answers[0].status, len(posts.sent))       # one POST, never sent again
        assert got == want, answers[0].status
        assert secrets(box) == keys and (box.priv / "yerkd.toml").read_bytes() == toml
    got, posts = make([Answered(200, made)])
    assert len(posts.sent) == 1 and got["ok"] is True and rows(box.y)[-1][2] == "done"
    method, url, kw = posts.sent[0]
    assert (method, url, kw["json"], kw["allow_redirects"]) == ("POST", f"{discord.http.Route.BASE}/channels/{ROOM_CH}/webhooks", {"name": "tryout"}, False)
    assert kw["headers"]["Authorization"] == f"Bot {BOT}"
    assert (box.priv / "secrets" / "tryout.webhook").read_text() == ADDRESS + "\n"
    assert [r[2] for r in rows(box.y)] == ["left", "left", "refused", "refused", "done"]
    for said in logged(caplog) + [repr(rows(box.y))]:
        assert BOT not in said and TOKEN not in said and "webhooks/" not in said, said


class Status(Exception):
    """An error with a `status` of any kind, as a library other than discord.py may raise one."""

    def __init__(self, status):
        super().__init__("made-up")
        self.status = status


def test_t28_only_an_answer_from_400_to_499_is_refused_and_every_other_error_of_a_make_is_left(box, caplog):
    """The make's error read at its bounds: 400 to 499, Discord's own no, refused (403 naming Manage Webhooks); 399, every
    5xx, a status that is not an int, an error with none and a dropped link left, saying the webhook may be there; nothing
    on disk either way and nothing said of the address."""
    caplog.set_level(logging.INFO)
    keys, toml = secrets(box), (box.priv / "yerkd.toml").read_bytes()
    maybe = {"ok": False, "line": words.CONFIG_HOOK_MAYBE.format(name="tryout", room="her-room")}
    no = {"ok": False, "line": words.CONFIG_DISCORD_NO}

    def http_error(status):
        return discord.HTTPException(NS(status=status, reason="made-up"), {"code": 0, "message": "made-up"})
    cases = [(http_error(400), no), (http_error(404), no), (http_error(429), no), (http_error(499), no),
             (http_error(403), {"ok": False, "line": words.CONFIG_NO_WEBHOOKS.format(room="her-room")}),
             (http_error(399), maybe), (http_error(500), maybe), (http_error(503), maybe), (http_error(524), maybe),
             (Status(None), maybe), (Status("404"), maybe), (Status(404.0), maybe), (RuntimeError("made-up"), maybe),
             (OSError(errno.ECONNRESET, "made-up"), maybe)]
    for err, want in cases:
        box.fake.refuse = err
        assert config(box, "test-sender-make", to="her-room", name="tryout") == want, repr(err)
        assert secrets(box) == keys and (box.priv / "yerkd.toml").read_bytes() == toml, repr(err)
    assert [r[2] for r in rows(box.y)] == ["left" if w is maybe else "refused" for _, w in cases]
    assert box.dc.test_senders == {55} and box.fake.dropped == [] and box.fake.unmade == []
    for said in logged(caplog) + [repr(rows(box.y))]:
        assert TOKEN not in said and "webhooks/" not in said and str(box.tmp) not in said, said
