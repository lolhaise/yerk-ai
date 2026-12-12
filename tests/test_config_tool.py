"""Checks that the owner's own rooms change Yerk's own settings and restart it on the owner's word (the `config` tool): a test
sender (a webhook whose posts this install takes as the owner's tests) added to yerkd.toml's [discord] test_senders and to
the running channel at once, or taken out, or made on a room's channel first; a key a script caught put in the secrets
folder; a quiet restart whose outcome is said in the room that asked once yerkd is back. The case behind it: those three
jobs went back to a person at a terminal, since the restart gate refuses each inside the owner's turn and a restart by
hand ends the turn that asked. Every room, person, id, token and key here is made up (decision 22)."""
from __future__ import annotations

import asyncio
import json
import logging
import stat
import tomllib
from types import SimpleNamespace as NS

import discord
import pytest
from test_discord import ROOM_CH
from test_people import install, start
from test_setup import Quiet
from test_slash import run_discord

from yerk_ai import setup, words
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


class Discord:
    """Discord's answer on a webhook's own address (the daemon's webhook_get), and the bot's REST client making one."""

    def __init__(self):
        self.channel, self.asked, self.made, self.refuse = ROOM_CH, [], [], None

    async def get(self, address):
        self.asked.append(address)
        return {"id": HOOK_ID, "type": 1, "channel_id": str(self.channel), "name": "a-hook", "token": TOKEN}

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


def test_t9_a_restart_is_setup_s_quiet_restart_with_the_asking_room_on_its_change(box, monkeypatch):
    quiet = Quiet(monkeypatch)
    got = config(box, "restart")
    assert got == {"ok": True, "line": f"{words.DONE} a quiet restart waits until no room has had a message for 4 min (at most 60 min); "
                                       "then the rooms have config restart restart"}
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
