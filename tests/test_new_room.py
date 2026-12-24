"""Checks that the owner's room makes a new room for a person (the `new_room` tool), and that `yerk room add` makes one with no
chat to move in. The case behind it (need 170): an owner room was asked for a fresh channel in which to try a person's room
out; its Discord tool only reads and posts, and `yerk room add`, Yerk's one way to make a room, writes rooms.toml, which no
room writes, so a person had to run it. Now the owner's own words of the turn make it by that same road: the channel with
the person let in, the layer written from the person template with the voice the room wrote, never copied from the room it
is made like, the block, then setup's quiet restart, which puts rooms.toml and the layer back when yerkd will not start on
them. Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import pytest
from test_discord import BOT, OWNER, ROOM_CH
from test_move import layer, run  # noqa: F401  (`yerk room add` against a fake Discord)
from test_people import LISTED, install, start

import yerk_ai.move as move
from yerk_ai import context, mcp_server, memory, nolink, setup, words
from yerk_ai.config import REPO, load_toml, rooms
from yerk_ai.daemon import WHO_MOST
from yerk_ai.engine import SessionTable
from yerk_ai.room import Inbound

GUILD, NEWCOMER, MADE = 100, 41, "77"
ASK = "please make a room where the new voice can be tried"
WHO = "The owner of this install talks here to try the room out."
ME = "Placeholder"                                                   # [import] me: no one's first name
OWS = [{"id": str(OWNER), "type": 1, "allow": "536988752", "deny": "0"}, {"id": str(GUILD), "type": 0, "allow": "0", "deny": "1024"},
       {"id": str(LISTED), "type": 1, "allow": "117824", "deny": "0"}]
LET_IN = {"id": str(NEWCOMER), "type": 1, "allow": "117824", "deny": "0"}
# the bot's own member overwrite (fix 4, K1): view 1024, read history 65536, send 2048, embed 16384, attach 32768, react 64
BOTS = {"id": str(BOT), "type": 1, "allow": str(1024 | 65536 | 2048 | 16384 | 32768 | 64), "deny": "0"}


class Discord:
    """The REST calls move.add makes, recorded; the channel it makes is MADE."""

    def __init__(self):
        self.calls: list[tuple] = []

    async def get_all_guild_channels(self, guild):
        self.calls.append(("channels", guild))
        return [{"id": str(ROOM_CH), "name": "her-room", "type": 0}]

    async def get_channel(self, cid):
        self.calls.append(("channel", cid))
        return {"id": cid, "permission_overwrites": list(OWS)}

    async def create_channel(self, guild, kind, **kw):
        self.calls.append(("create_channel", guild, kind, kw))
        return {"id": MADE}

    async def get_roles(self, guild):
        self.calls.append(("roles", guild))
        return [{"id": "60", "managed": True, "tags": {"bot_id": str(BOT)}}, {"id": "61", "managed": False}]

    async def delete_channel(self, cid):
        self.calls.append(("delete_channel", cid))

    async def logs_from(self, cid, limit, before=None):
        self.calls.append(("logs", cid))
        return []

    async def channel_webhooks(self, cid):
        self.calls.append(("webhooks", cid))
        return []

    async def create_webhook(self, cid, name):
        self.calls.append(("create_webhook", cid, name))
        return {"id": "88", "name": name, "token": "tok"}


@pytest.fixture
def made(tmp_path, monkeypatch):
    """The daemon on a copy of the example layer: her-room, a person's room on Discord made like, and example-room, an owner
    room, each on the fake adapter; the bot's REST client the fake above; setup's quiet restart a stand-in keeping the change."""
    priv, state = install(tmp_path)
    (priv / "secrets").mkdir(exist_ok=True)
    (priv / "secrets" / "discord.token").write_text("fake-token\n")
    (priv / "yerkd.toml").write_text(f'[discord]\ntoken_file = "secrets/discord.token"\nguild = {GUILD}\nowner = {OWNER}\n\n'
                                     f'[import]\nme = "{ME}"\n')
    y, dc, ch, her, taken = start(tmp_path)
    home = y.add_room("example-room", dc)
    y.room_confs["example-room"]["sandbox"] = {"enabled": True, "filesystem": {"allowWrite": [str(tmp_path / "desk")]}}   # its own folder
    fake = Discord()

    class Client:
        user = SimpleNamespace(id=BOT)                              # set by discord.py's login, the bot's own user

        def __init__(self, **kw):
            self.http = fake

        async def login(self, token):
            assert token == "fake-token"

        async def close(self):
            pass

    monkeypatch.setattr(move.discord, "Client", Client)
    changes: list[dict] = []
    monkeypatch.setattr(setup, "restarting", lambda private, folder, change, by_hand: changes.append(change) or f"{words.DONE} restart waits")
    (voice := tmp_path / "desk" / "voice.md").parent.mkdir()
    voice.write_text("# how this room talks: short answers, one question at a time\n")
    home.busy, home.inflight = True, [Inbound("m-9", "owner", ASK)]
    return y, home, fake, changes, voice


def tool(y, room="example-room", name="tryout", person=str(NEWCOMER), voice="", who=WHO, said=ASK, like=""):
    return asyncio.run(y.tool_new_room(room, name, person, voice, who, said, like))


def tree(root):
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and ".lock" not in p.name}


def test_the_owner_s_ask_makes_a_person_s_room_with_its_channel_its_layer_and_its_block_then_serves_it_with_no_restart(made):
    """The wall: no room wrote rooms.toml nor made a channel. The owner's ask makes both, the person let in and the person of
    the room it is made like not, the voice the room wrote copied in, the persona's section on its person filled from `who`
    and [import] me; no history read and no test webhook; the room served at once on the running adapter, no restart asked. With
    no adapter up the change goes to setup's restart as it always has, whose put-back undoes it."""
    y, home, fake, changes, voice = made
    before, y.link = setup.texts(y.private), y.channels["example-room"]
    got = tool(y, voice=str(voice))
    assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room="tryout-on-yerk", like="her-room", channel=MADE)
                   + "\n" + words.NEW_ROOM_SERVED}
    b, lay = rooms(y.private)["tryout-on-yerk"], (y.private / "tryout").resolve()
    assert b["channel"] == f"discord:{MADE}" and b["people"] == [NEWCOMER] and b["privacy"] == "family" and b["layer"] == str(lay)
    assert b["tools"] == ["Read", "Grep", "Glob"] and (lay / "rooms" / "tryout.md").read_text() == voice.read_text()
    persona = (lay / "persona.md").read_text()
    assert WHO in persona and f"{ME}'s life outside it is {ME}'s to tell" in persona
    assert not {"OWNER", "PERSON", "RELATION"} & set(persona.split("# About the owner", 1)[1].replace(".", " ").replace("'", " ").split())
    assert [c for c in fake.calls if c[0] == "create_channel"] == [
        ("create_channel", GUILD, 0, {"name": "tryout-on-yerk", "permission_overwrites": OWS[:2] + [BOTS, LET_IN]})]
    assert not [c for c in fake.calls if c[0] in ("logs", "webhooks", "create_webhook")]
    assert changes == [] and y.link.people[int(MADE)] == {NEWCOMER} and y.link.rooms[int(MADE)] is y.rooms["tryout-on-yerk"]
    assert tool(y, voice=str(voice))["line"] == words.NEW_ROOM_NAME.format(name="tryout")      # made once
    lay, y.link, then = (y.private / "second").resolve(), None, setup.texts(y.private)      # nothing up to serve it on: the restart's road
    got = tool(y, name="second", person=str(NEWCOMER + 1), voice=str(voice), like="her-room")
    assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room="second-on-yerk", like="her-room", channel=MADE)
                   + f"\n{words.DONE} restart waits"}
    assert changes == [{"name": "second-on-yerk", "op": "added", "texts": then, "journal": None, "written": ["second"], "moved": [],
                        "channel": MADE}]
    setup.put_back(y.private, y.state, changes)                     # what a restart yerkd gave no status on does
    assert setup.texts(y.private) == then != before and not lay.exists() and (y.private / "tryout").is_dir()


def test_each_wall_refuses_with_its_line_and_nothing_is_made_or_sent(made, tmp_path):
    y, home, fake, changes, voice = made
    kept = tree(y.private)
    over = tmp_path / "desk" / "long.md"
    over.write_text("x" * (y.budgets["session_start"]["appended"]["room_voice"] + 1))
    (link := tmp_path / "desk" / "link.md").symlink_to(y.private / "secrets" / "discord.token")
    work = y.state / "rooms" / "example-room" / "work"
    (fifo := work / "pipe.md").parent.mkdir(parents=True, exist_ok=True)
    os.mkfifo(fifo)
    cases = [(dict(room="her-room"), words.NEW_ROOM_OWNER_ONLY), (dict(said="a few other words"), words.PEOPLE_NOT_SAID),
             (dict(name="Not A Name"), words.NEW_ROOM_NAME.format(name="Not A Name")),
             (dict(name="memory"), words.NEW_ROOM_NAME.format(name="memory")),          # a folder of the private layer already
             (dict(person="someone"), words.NEW_ROOM_PERSON),
             (dict(voice=str(y.private / "persona.md")), words.NEW_ROOM_VOICE_WHERE.format(name="persona.md")),
             (dict(voice=str(link)), words.NEW_ROOM_VOICE_LINK.format(name="link.md")),            # never followed (D6b)
             (dict(voice=str(y.state / "ledger.sqlite")), words.NEW_ROOM_VOICE_WHERE.format(name="ledger.sqlite")),
             (dict(voice=str(fifo)), words.NEW_ROOM_VOICE_FILE.format(name="pipe.md")),
             (dict(voice=str(tmp_path / "desk" / "none.md")), words.NEW_ROOM_VOICE_FILE.format(name="none.md")),
             (dict(voice=str(over)), words.NEW_ROOM_VOICE_SIZE.format(name="long.md", most=y.budgets["session_start"]["appended"]["room_voice"])),
             (dict(who="a friend"), words.NEW_ROOM_WHO.format(most=WHO_MOST)), (dict(who="x " * WHO_MOST), words.NEW_ROOM_WHO.format(most=WHO_MOST)),
             (dict(like="example-room"), words.NEW_ROOM_LIKE.format(like="example-room", rooms="her-room"))]
    for kw, line in cases:
        assert tool(y, **{"voice": str(voice), **kw}) == {"ok": False, "line": line}, kw
    home.inflight = [Inbound("m-9", "person", ASK)]                  # the same words, from a person: never the owner's ask
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.PEOPLE_NOT_SAID}
    assert fake.calls == [] and changes == [] and tree(y.private) == kept


def test_a_name_a_channel_has_already_is_refused_and_a_refusal_from_discord_reaches_the_room_in_words(made):
    """A channel of that name already there would be kept as it is, with whoever it lets in and its person not let in: refused,
    nothing made. A refusal from Discord reaches the room as a line of words, its status code in the log alone (STYLE rule 4)."""
    y, home, fake, changes, voice = made
    kept, before = tree(y.private), fake.get_all_guild_channels

    async def with_one(guild):
        return [*(await before(guild)), {"id": "55", "name": "tryout-on-yerk", "type": 0}]
    fake.get_all_guild_channels = with_one
    there = words.NEW_ROOM_NOT_MADE.format(why=words.NEW_ROOM_CHANNEL_THERE.format(room="tryout-on-yerk"))
    assert tool(y, voice=str(voice)) == {"ok": False, "line": there}
    fake.get_all_guild_channels = before
    for status, kind in ((403, move.discord.Forbidden), (400, move.discord.HTTPException)):
        async def refused(guild, kind_=0, _k=kind, _s=status, **kw):
            raise _k(SimpleNamespace(status=_s, reason="Refused"), "a placeholder refusal")
        fake.create_channel = refused
        got = tool(y, voice=str(voice))
        assert got == {"ok": False, "line": words.NEW_ROOM_DISCORD_NO} and str(status) not in got["line"], status
    assert changes == [] and tree(y.private) == kept and "tryout-on-yerk" not in rooms(y.private)


def test_a_room_for_a_test_the_owner_plays_lets_no_one_else_in_and_keeps_the_owner_s_own_overwrite(made):
    y, home, fake, changes, voice = made
    assert tool(y, person=f"<@{OWNER}>", voice=str(voice))["ok"] and rooms(y.private)["tryout-on-yerk"]["people"] == [OWNER]
    assert [c[3]["permission_overwrites"] for c in fake.calls if c[0] == "create_channel"] == [OWS[:2] + [BOTS]]


def test_a_voice_in_the_room_s_own_work_folder_is_taken(made):
    y, home, fake, changes, voice = made
    (mine := y.state / "rooms" / "example-room" / "work" / "draft.md").parent.mkdir(parents=True, exist_ok=True)
    mine.write_text("# a draft of how the new room talks\n")
    assert tool(y, voice="draft.md")["ok"] and (y.private / "tryout" / "rooms" / "tryout.md").read_text() == mine.read_text()


def test_a_voice_is_read_from_the_room_s_own_folders_alone_never_a_hidden_name_a_secret_s_shape_or_a_folder_holding_yerk_s(made, tmp_path):
    """may_send's rule, not whatever the daemon can read: a key in a home dot folder outside the room's folders, a hidden name
    inside one, a text of a secret's shape, and a sandbox folder that holds Yerk's own (it opens nothing) are each refused,
    nothing made or sent; a folder the room's `read` opens it reads and never writes, so no voice comes from it (fix 3, D6a),
    and the sandbox's own allowWrite folder is taken again."""
    y, home, fake, changes, voice = made
    kept, desk = tree(y.private), tmp_path / "desk"
    (key := tmp_path / "home" / ".ssh" / "id_ed25519").parent.mkdir(parents=True)
    key.write_text("placeholder key text, no secret's shape at all\n")
    (hid := desk / ".ssh" / "id_ed25519").parent.mkdir()
    hid.write_text(key.read_text())
    (shaped := desk / "notes.md").write_text("# how this room talks\n-----BEGIN OPENSSH " + "PRIVATE KEY-----\n")   # built: no key here
    for p in (key, hid, shaped):
        assert tool(y, voice=str(p)) == {"ok": False, "line": words.NEW_ROOM_VOICE_WHERE.format(name=p.name)}, p
    y.room_confs["example-room"]["sandbox"]["filesystem"]["allowWrite"] = [str(tmp_path)]       # holds the private and state folders
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_VOICE_WHERE.format(name="voice.md")}
    assert fake.calls == [] and changes == [] and tree(y.private) == kept
    y.read_dirs["example-room"] = [desk.resolve()]
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_VOICE_WHERE.format(name="voice.md")}
    y.room_confs["example-room"]["sandbox"]["filesystem"]["allowWrite"] = [str(desk)]
    assert tool(y, voice=str(voice))["ok"] and (y.private / "tryout" / "rooms" / "tryout.md").read_text() == voice.read_text()


def test_the_tool_is_on_the_owner_rooms_allow_alone_and_says_its_line_through_the_server(made, monkeypatch):
    y, home, fake, changes, voice = made
    assert "mcp__yerk__new_room" in y.spec_for("example-room").settings["permissions"]["allow"]
    assert "mcp__yerk__new_room" not in y.spec_for("her-room").settings["permissions"]["allow"]
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "her-room")
    server = mcp_server.build(y, y.port, y.hook)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert list(tools["new_room"].inputSchema["properties"]) == ["name", "person", "voice", "who", "said", "like", "standing"]
    got = asyncio.run(server.call_tool("new_room", {"name": "tryout", "person": str(NEWCOMER), "voice": str(voice), "who": WHO, "said": ASK}))
    assert json.loads((got[0] if isinstance(got, tuple) else got)[0].text) == {"ok": False, "line": words.NEW_ROOM_OWNER_ONLY}


def test_room_add_with_no_chat_to_move_in_makes_a_new_room_and_reads_no_history(layer, capsys):  # noqa: F811
    priv, state, fake = layer
    assert run(priv, state, "fresh", "--person", "6") == 0
    out = capsys.readouterr().out
    assert rooms(priv)["fresh-on-yerk"]["channel"] == "discord:77" and rooms(priv)["fresh-on-yerk"]["people"] == [6]
    assert not [c for c in fake.calls if c[0] == "logs"] and "history:" not in out
    assert "\n# fresh-on-yerk: made new by `yerk room add`\n" in (priv / "rooms.toml").read_text()
    assert "persona.md: OWNER, PERSON and RELATION in its last section are yours to fill in" in out
    assert run(priv, state, "x", "--from", "discord:not-an-id") == 2



def test_two_calls_at_once_each_make_their_room_and_rooms_toml_keeps_both_blocks(made, monkeypatch):
    """A model's two tool calls in one reply run on the daemon's loop together. move.add reads rooms.toml, awaits Discord's
    channel and writes what it read with its block: unheld, both said made and the second's write dropped the first's block,
    its layer and channel left with no room behind them. One at a time (rooms_lock), the second reads the first's block, and
    setup's switch, asked meanwhile, waits too and reads both."""
    y, home, fake, changes, voice = made
    ids, seen = iter(range(70, 90)), []

    async def create(guild, kind, **kw):
        fake.calls.append(("create_channel", guild, kind, kw))
        await asyncio.sleep(0.01)                                    # a REST call yields to the loop
        return {"id": str(next(ids))}
    fake.create_channel = create
    monkeypatch.setattr(setup, "switch", lambda name, on, private, folder, **kw: seen.append(sorted(rooms(private))) or 0)

    async def all_three():
        return await asyncio.gather(y.tool_new_room("example-room", "alpha", str(NEWCOMER), str(voice), WHO, ASK),
                                    y.tool_new_room("example-room", "beta", str(NEWCOMER + 1), str(voice), WHO, ASK),
                                    y.setup_switch("example-room", "voice", True))
    alpha, beta, switched = asyncio.run(all_three())
    assert alpha["ok"] and beta["ok"] and switched == {"ok": True, "lines": []}
    got = rooms(y.private)
    assert (got["alpha-on-yerk"]["channel"], got["beta-on-yerk"]["channel"]) == ("discord:70", "discord:71")
    assert {"alpha-on-yerk", "beta-on-yerk"} <= set(seen[0])
    assert "\n[rooms.alpha-on-yerk]\n" in changes[1]["texts"]["rooms.toml"]          # the second's put-back keeps the first's


def test_a_block_written_while_discord_answers_is_kept(made):
    """rooms.toml is read again after the channel is made, just before the write, and the block is loaded and walled on it
    again: a change another writer made in the meantime (a terminal's `yerk setup on`) is kept, and the backup is the file
    as it was just before the new block."""
    y, home, fake, changes, voice = made
    toml, made_one = y.private / "rooms.toml", fake.create_channel
    meanwhile = "\n# a line another writer put here while Discord answered\n"

    async def create(guild, kind, **kw):
        toml.write_text(toml.read_text() + meanwhile)
        return await made_one(guild, kind, **kw)
    fake.create_channel = create
    assert tool(y, voice=str(voice))["ok"]
    assert meanwhile in toml.read_text() and "tryout-on-yerk" in rooms(y.private)
    assert [p.read_text().endswith(meanwhile) for p in (y.private / "backups").glob("rooms.toml.pre-tryout-*")] == [True]


def test_a_name_yerk_writes_a_folder_of_is_refused_while_that_folder_is_not_there_yet(made):
    """A new room's layer is <private>/NAME and move.add backs rooms.toml up into <private>/backups: the room named backups on
    an install with no backups folder yet held the owner's whole rooms.toml in its own layer, and every later backup. Each
    name Yerk writes a folder of there is refused, there or not, nothing made or sent."""
    y, home, fake, changes, voice = made
    kept = tree(y.private)
    for name in sorted(move.OWN_NAMES - {p.name for p in y.private.iterdir()}):
        assert tool(y, name=name, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_NAME.format(name=name)}, name
    assert "backups" in move.OWN_NAMES and not (y.private / "backups").exists()
    assert fake.calls == [] and changes == [] and tree(y.private) == kept


@pytest.mark.parametrize("left", ["its folder", "its session", "nothing"])
def test_a_name_a_room_had_before_is_refused_with_nothing_made_since_what_that_one_kept_would_be_the_new_person_s(made, left):
    """A room taken out of rooms.toml leaves its folder in the state folder (its uploads, its browser's sign-ins, the people added to it)
    and its row in sessions.json: a new person's room of that name would open on them. Each alone is enough; with neither, it is made."""
    y, home, fake, changes, voice = made
    y.link, calls = y.channels["example-room"], len(fake.calls)
    if left == "its folder":
        (inbox := y.state / "rooms" / "tryout-on-yerk" / "work" / "inbox").mkdir(parents=True)
        (inbox / "letter.txt").write_text("an older person's\n")
    elif left == "its session":
        SessionTable(y.state / "sessions.json").bind("tryout-on-yerk", "an-older-session", "one")
    before, state = tree(y.private), tree(y.state / "rooms")
    got = tool(y, voice=str(voice))
    if left == "nothing":
        assert got["ok"] and got["line"].endswith(words.NEW_ROOM_SERVED) and "tryout-on-yerk" in y.link.names
        return
    assert got == {"ok": False, "line": "not made: a room named tryout-on-yerk was here before, and what it kept is still on this machine; "
                                        "pick another name"}
    assert tree(y.private) == before and tree(y.state / "rooms") == state and len(fake.calls) == calls and changes == []
    assert "tryout-on-yerk" not in y.room_confs and "tryout-on-yerk" not in y.link.names and not y.made


def test_room_add_refuses_a_name_yerk_writes_a_folder_of(layer, capsys):  # noqa: F811
    priv, state, fake = layer
    kept = tree(priv)
    assert run(priv, state, "backups", "--person", "6") == 2 and "a room takes another name" in capsys.readouterr().err
    assert fake.calls == [] and tree(priv) == kept and not (priv / "backups").exists()


# fix 3 (the lane's decisions D1 to D6): a room the tool makes starts from nothing written for another audience

PERSON_T = load_toml(REPO / "examples" / "rooms" / "person.toml")
THIRD, ROLE, BOT_ROLE = 42, 62, 60                                   # a member, a role, the bot's managed role (get_roles)


def like_layer(y):
    return y.private / "layers" / "her-room"


def test_the_tool_s_room_is_written_from_the_template_never_from_the_files_of_the_room_it_is_made_like(made):
    """D1: her-room's persona and rulebook, a marker line in every section (its About section, a line naming its folder):
    none of it reaches the new room, whose persona and rulebook are the template's [new] text filled in, each under 1,500
    characters; with her-room's two files gone the tool still makes a room; the made line says what the room starts from."""
    y, home, fake, changes, voice = made
    lay = like_layer(y)
    (lay / "persona.md").write_text(f"# Persona\nMARK-ONE the voice of the other room\n\n# About the owner\nMARK-TWO its person\n\n"
                                    f"# Voice\nMARK-THREE warm\nits folder: {lay.resolve()}\n")
    (lay / "rulebook.md").write_text("# Rulebook\nMARK-FOUR a rule of its own\n\n# More\nMARK-FIVE another\n")
    got = tool(y, voice=str(voice))
    assert got["ok"] and "starts sealed, from a new persona and rulebook and its voice, with her-room's wall and plug-ins" in got["line"]
    new = (y.private / "tryout").resolve()
    assert not [p for p in new.rglob("*") if p.is_file() and "MARK-" in p.read_text()]
    fill = {"name": "tryout", "layer": str(new), "who": WHO, "owner": ME, "channel": MADE}
    persona, rulebook = (new / "persona.md").read_text(), (new / "rulebook.md").read_text()
    assert persona == PERSON_T["new"]["persona"].format(**fill) + "\n" + PERSON_T["about"].format(**fill)
    assert rulebook == PERSON_T["new"]["rulebook"].format(**fill) and len(persona) < 1500 and len(rulebook) < 1500
    for f in ("persona.md", "rulebook.md"):
        (lay / f).unlink()
    assert tool(y, name="second", person=str(NEWCOMER + 1), voice=str(voice), like="her-room")["ok"] and "second-on-yerk" in rooms(y.private)


def test_every_person_room_is_made_sealed_and_reads_no_rule_of_the_install(made, tmp_path):
    """D2: the made block is sealed and loads; its reader is sealed; with a rules file in the tree, context's rules part is
    empty for the made room and not for an owner room."""
    y, home, fake, changes, voice = made
    (rules := y.memory.root / memory.RULES).write_text("- a job: done this way, in every room.\n")
    assert tool(y, voice=str(voice))["ok"]
    b = rooms(y.private)["tryout-on-yerk"]
    assert b["sealed"] is True and memory.reader_of("tryout-on-yerk", b).sealed
    assert context.rules_text(b, rules) == ("", "") and context.rules_text(rooms(y.private)["example-room"], rules)[0]


def test_room_add_makes_a_person_room_sealed_too(layer):  # noqa: F811
    priv, state, fake = layer
    assert run(priv, state, "fresh", "--person", "6") == 0 and rooms(priv)["fresh-on-yerk"]["sealed"] is True


def test_the_new_channel_lets_in_the_owner_the_bot_and_the_person_and_no_one_else(made):
    """D3: the like channel lets in a third member and a role, and denies the person: the new channel holds @everyone's
    overwrite, the bot's (its member and its managed role's) and the owner's as found, and the person's allow, nothing else.
    The owner as the person: one overwrite for that id, both allows, its deny less what the template allows."""
    y, home, fake, changes, voice = made
    found = [{"id": str(GUILD), "type": 0, "allow": "0", "deny": "1024"}, {"id": str(OWNER), "type": 1, "allow": "1024", "deny": "2048"},
             {"id": str(BOT), "type": 1, "allow": "536988736", "deny": "0"}, {"id": str(BOT_ROLE), "type": 0, "allow": "1024", "deny": "0"},
             {"id": str(THIRD), "type": 1, "allow": "117824", "deny": "0"}, {"id": str(ROLE), "type": 0, "allow": "1024", "deny": "0"},
             {"id": str(NEWCOMER), "type": 1, "allow": "0", "deny": "1024"}, {"id": str(LISTED), "type": 1, "allow": "117824", "deny": "0"}]

    async def get_channel(cid):
        return {"id": cid, "permission_overwrites": [dict(o) for o in found]}
    fake.get_channel = get_channel
    assert tool(y, voice=str(voice))["ok"]
    assert [c[3]["permission_overwrites"] for c in fake.calls if c[0] == "create_channel"] == [found[:4] + [LET_IN]]
    fake.calls.clear()
    assert tool(y, name="mine", person=str(OWNER), voice=str(voice))["ok"]
    owner = {"id": str(OWNER), "type": 1, "allow": str(1024 | 117824), "deny": str(2048 & ~117824)}
    assert [c[3]["permission_overwrites"] for c in fake.calls if c[0] == "create_channel"] == [[found[0], owner, *found[2:4]]]


def test_a_value_of_the_like_room_holding_its_own_folder_stops_the_tool_and_its_name_alone_is_renamed(made):
    """D4: her-room's plug-in passes its own layer inside a longer value (a layer whose path names no room, so the folder
    alone stops it), or its name inside one: not made, the key named and never its value, nothing made or sent. A plug-in
    passing `--room her-room` and YERK_ROOM is renamed, and the room is made."""
    y, home, fake, changes, voice = made
    toml, shelf = y.private / "rooms.toml", y.private / "layers" / "shelf"
    shutil.copytree(like_layer(y), shelf)
    base = toml.read_text().replace('layer = "layers/her-room"', 'layer = "layers/shelf"', 1)
    plug = '\n[rooms.her-room.mcp.browse]\ntype = "stdio"\nargs = ["server.mjs", "--profile", "{}"]\n'
    for value in (f"{shelf.resolve()}/browser", "/srv/her-room/cache"):
        toml.write_text(base + plug.format(value))
        kept = tree(y.private)
        got = tool(y, voice=str(voice))
        assert got == {"ok": False, "line": words.NEW_ROOM_NOT_MADE.format(why=words.NEW_ROOM_LIKE_OWN.format(key="mcp.browse.args", like="her-room"))}
        assert value not in got["line"] and fake.calls == [] and changes == [] and tree(y.private) == kept, value
    toml.write_text(base + '\n[rooms.her-room.mcp.browse]\ntype = "stdio"\nargs = ["server.mjs", "--room", "her-room"]\n'
                    'env = { YERK_ROOM = "her-room" }\n')
    assert tool(y, voice=str(voice))["ok"]
    web = rooms(y.private)["tryout-on-yerk"]["mcp"]["browse"]
    assert web["args"] == ["server.mjs", "--room", "tryout-on-yerk"] and web["env"] == {"YERK_ROOM": "tryout-on-yerk"}


def test_a_room_made_like_a_room_on_free_reads_only_keeps_the_switch_beside_its_own_room(made):
    """A customer's room is made ahead of time like one kept ready (this tool, on the owner's standing word for that `like`):
    the web plug-in's table comes from that room with its args as written, so its `--free` (plugins/web: free reads only, no
    rung or engine that books a spend row) is kept beside the new room's own --room; one made like a room without it gets
    none (the test above)."""
    y, home, fake, changes, voice = made
    toml = y.private / "rooms.toml"
    toml.write_text(toml.read_text() + '\n[rooms.her-room.mcp.web-ladder]\ntype = "stdio"\ncommand = "node"\n'
                    'args = ["server.mjs", "--private", "/srv/p", "--state", "/srv/s", "--room", "her-room", "--free"]\n')
    assert tool(y, voice=str(voice))["ok"]
    made_web = rooms(y.private)["tryout-on-yerk"]["mcp"]["web-ladder"]
    assert made_web["args"] == ["server.mjs", "--private", "/srv/p", "--state", "/srv/s", "--room", "tryout-on-yerk", "--free"]
    assert rooms(y.private)["her-room"]["mcp"]["web-ladder"]["args"][-2:] == ["her-room", "--free"]          # the like room as it was


def test_a_failure_after_the_channel_is_made_deletes_it_puts_back_what_was_written_and_frees_the_name(made, monkeypatch):
    """D5: rooms.toml's write fails after create_channel: the channel this call made is deleted by its id, rooms.toml is as
    it was, the layer it wrote is in the trash, and the line says nothing was made; a second call with the name makes it."""
    y, home, fake, changes, voice = made
    toml, real = y.private / "rooms.toml", move.write_private
    before = toml.read_text()

    def failing(path, text, mode=0o600):
        if path == y.private / "rooms.toml":
            raise OSError(28, "No space left on device")
        return real(path, text, mode)
    monkeypatch.setattr(move, "write_private", failing)
    got = tool(y, voice=str(voice))
    assert got == {"ok": False, "line": words.NEW_ROOM_UNDONE.format(why=words.NEW_ROOM_FAILED["rooms"])}     # the fault's words: the log's
    assert ("delete_channel", MADE) in fake.calls and toml.read_text() == before and not (y.private / "tryout").exists()
    assert [p.name for p in (y.state / "trash").rglob("tryout")] == ["tryout"] and changes == []
    monkeypatch.setattr(move, "write_private", real)
    fake.calls.clear()
    assert tool(y, voice=str(voice))["ok"] and "tryout-on-yerk" in rooms(y.private) and not [c for c in fake.calls if c[0] == "delete_channel"]


def test_a_channel_this_call_did_not_make_is_never_deleted(made):
    """D5: a channel of that name already there is refused and never deleted, and a failure before the channel is made
    deletes nothing."""
    y, home, fake, changes, voice = made
    before = fake.get_all_guild_channels

    async def with_one(guild):
        return [*(await before(guild)), {"id": "55", "name": "tryout-on-yerk", "type": 0}]
    fake.get_all_guild_channels = with_one
    assert not tool(y, voice=str(voice))["ok"]
    fake.get_all_guild_channels = before

    async def roles(guild):
        raise OSError("a placeholder fault before the channel")
    fake.get_roles = roles
    assert not tool(y, voice=str(voice))["ok"]
    assert not [c for c in fake.calls if c[0] in ("delete_channel", "create_channel")] and "tryout-on-yerk" not in rooms(y.private)


def test_a_voice_comes_from_a_folder_the_room_writes_never_one_it_only_reads(made, tmp_path):
    """D6a: a voice in a `read` folder of the room is refused; one in its sandbox's allowWrite folder is taken."""
    y, home, fake, changes, voice = made
    (shelf := tmp_path / "shelf").mkdir()
    (there := shelf / "voice.md").write_text("# how this room talks\n")
    y.read_dirs["example-room"] = [shelf.resolve()]
    assert tool(y, voice=str(there)) == {"ok": False, "line": words.NEW_ROOM_VOICE_WHERE.format(name="voice.md")}
    assert fake.calls == [] and tool(y, voice=str(voice))["ok"]


def test_a_voice_reached_through_a_link_on_the_way_is_refused_even_inside_the_work_folder(made):
    """D6b: work/via is a link to work/real; the voice named through it is refused, never read through the link."""
    y, home, fake, changes, voice = made
    work = y.state / "rooms" / "example-room" / "work"
    (real := work / "real" / "voice.md").parent.mkdir(parents=True)
    real.write_text("# how this room talks\n")
    (work / "via").symlink_to(work / "real")
    assert tool(y, voice="via/voice.md") == {"ok": False, "line": words.NEW_ROOM_VOICE_LINK.format(name="voice.md")}
    assert fake.calls == [] and tool(y, voice="real/voice.md")["ok"]


def test_each_discord_fault_reaches_the_room_in_its_own_words(made):
    """D6c: the like room's channel unreadable (403, 404), the channel refused (403), Discord not answering (a 5xx, a
    connection fault, a timeout): each its own line, no status code in it, nothing made."""
    y, home, fake, changes, voice = made
    read, make = fake.get_channel, fake.create_channel
    resp = lambda n: SimpleNamespace(status=n, reason="Placeholder")     # noqa: E731
    cases = [("get_channel", move.discord.Forbidden(resp(403), "a placeholder refusal"), words.NEW_ROOM_LIKE_UNREAD.format(like="her-room")),
             ("get_channel", move.discord.NotFound(resp(404), "a placeholder refusal"), words.NEW_ROOM_LIKE_UNREAD.format(like="her-room")),
             ("create_channel", move.discord.Forbidden(resp(403), "a placeholder refusal"), words.NEW_ROOM_DISCORD_NO),
             ("create_channel", move.discord.DiscordServerError(resp(503), "a placeholder fault"), words.NEW_ROOM_DISCORD_DOWN),
             ("create_channel", aiohttp.ClientConnectionError("a placeholder fault"), words.NEW_ROOM_DISCORD_DOWN),
             ("get_channel", asyncio.TimeoutError(), words.NEW_ROOM_DISCORD_DOWN)]
    for call, e, line in cases:
        async def fault(*a, _e=e, **kw):
            raise _e
        fake.get_channel, fake.create_channel = read, make
        setattr(fake, call, fault)
        got = tool(y, voice=str(voice))
        assert got == {"ok": False, "line": line} and not any(c.isdigit() for c in got["line"]), (call, e)
    assert len({line for _, _, line in cases}) == 3 and "tryout-on-yerk" not in rooms(y.private) and changes == []


def test_the_tool_s_measure_runs_off_the_daemon_s_loop(made, monkeypatch):
    """D6d: while the tool's road measures the new room's start (a stand-in that blocks until the loop has ticked ten times more), a
    coroutine on the daemon's loop goes on ticking."""
    y, home, fake, changes, voice = made
    ticks, seen = [0], []

    def slow(*a, **kw):
        at, end = ticks[0], time.monotonic() + 20
        while ticks[0] < at + 10 and time.monotonic() < end:
            time.sleep(0.01)
        seen.append((ticks[0] - at, threading.current_thread() is threading.main_thread()))
        return [], []
    monkeypatch.setattr(move, "measure", slow)

    async def both():
        job = asyncio.ensure_future(y.tool_new_room("example-room", "tryout", str(NEWCOMER), str(voice), WHO, ASK))
        while not job.done():
            ticks[0] += 1
            await asyncio.sleep(0.01)
        return job.result()
    assert asyncio.run(both())["ok"]
    assert seen[0][0] >= 10 and not seen[0][1]


def test_the_tool_s_public_words_name_a_person_and_a_test_room_alone():
    """D6e: the tool's description, its docs/tools.md section and its abilities entry's asks name a person and a test room,
    never the trade word the first cut carried (built from pieces here)."""
    text = (REPO / "yerk_ai" / "mcp_server.py").read_text().split("async def new_room(", 1)[1].split('"""', 2)[1]
    doc = (REPO / "docs" / "tools.md").read_text().split("## new_room", 1)[1].split("\n## ", 1)[0]
    asked = load_toml(REPO / "abilities.toml")["abilities"]["new-room"]["asked_as"]
    assert ("cust" + "omer") not in text + doc + " ".join(asked) and "a test room" in asked


# fix 4 (the lane's K1 to K5): the judge's six findings on 07794a69, each a test red there, and its eleven missing tests

def resp(n):
    return SimpleNamespace(status=n, reason="Placeholder")


def failing_rooms_write(y, monkeypatch):
    """rooms.toml's write fails as a full disk does, its path in the fault as the system gives it; every other write lands."""
    real = move.write_private

    def failing(path, text, mode=0o600):
        if path == y.private / "rooms.toml":
            raise OSError(28, "No space left on device", str(path))
        return real(path, text, mode)
    monkeypatch.setattr(move, "write_private", failing)


def sent(fake):
    return [c[3]["permission_overwrites"] for c in fake.calls if c[0] == "create_channel"]


def test_the_made_channel_lets_the_bot_in_by_its_own_member_overwrite_whatever_the_like_channel_holds(made):
    """Finding A (K1): a like channel that lets the bot in by a plain role it holds, with no overwrite for its id, and the
    suite's own, an administrator bot's with nothing for it: each made channel holds the bot's own member overwrite, the
    bits the daemon uses in a room's channel with deny 0, and the plain role stays out. An allow found for the bot's id is
    joined to those bits and its deny dropped."""
    y, home, fake, changes, voice = made
    found = [{"id": str(GUILD), "type": 0, "allow": "0", "deny": "1024"}, {"id": "63", "type": 0, "allow": "3072", "deny": "0"}]

    async def get_channel(cid):
        return {"id": cid, "permission_overwrites": [dict(o) for o in found]}

    async def roles(guild):
        return [{"id": "60", "managed": True, "tags": {"bot_id": str(BOT)}}, {"id": "63", "managed": False, "name": "helpers"}]
    read, fake.get_channel, fake.get_roles = fake.get_channel, get_channel, roles
    assert tool(y, voice=str(voice))["ok"] and sent(fake) == [[found[0], BOTS, LET_IN]]
    found.append({"id": str(BOT), "type": 1, "allow": str(1 << 29), "deny": "2048"})
    fake.calls.clear()
    assert tool(y, name="second", person=str(NEWCOMER + 1), voice=str(voice), like="her-room")["ok"]
    assert sent(fake) == [[found[0], BOTS | {"allow": str(int(BOTS["allow"]) | 1 << 29)}, LET_IN | {"id": str(NEWCOMER + 1)}]]
    fake.calls.clear()
    fake.get_channel = read
    assert tool(y, name="third", person=str(NEWCOMER + 2), voice=str(voice), like="her-room")["ok"]
    assert sent(fake) == [OWS[:2] + [BOTS, LET_IN | {"id": str(NEWCOMER + 2)}]]


def test_an_undo_cuts_its_own_block_by_its_text_and_never_says_the_name_is_free_when_it_cannot(made, monkeypatch):
    """Finding B (K2): rooms.toml rewritten after this call's write (a line put at its top), then a fault in the measure: the
    block goes by its own text, every other line kept, and the name is free again. The block's own text changed meanwhile,
    or there twice: nothing is cut, the channel is still deleted and the layer trashed, and the line says the block could
    not be taken back and the name stays taken, never that it is free. And when the undo itself fails on the way (the layer
    could not be moved) with the block left there, the call is never said as made."""
    y, home, fake, changes, voice = made
    toml, top, left = y.private / "rooms.toml", "# a line another writer put at the top\n", []
    before = toml.read_text()

    def rewrite(how):
        def failing(*a, **kw):
            left.append(how(toml.read_text()))
            toml.write_text(left[-1])
            raise OSError(5, "a placeholder fault in the measure")
        monkeypatch.setattr(move, "measure", failing)
    rewrite(lambda t: top + t)
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_UNDONE.format(why=words.NEW_ROOM_FAILED["measure"])}
    assert toml.read_text() == top + before and ("delete_channel", MADE) in fake.calls and not (y.private / "tryout").exists()
    for name, how in (("noted", lambda t: t.replace("made new by", "made new, then noted, by")), ("twice", lambda t: t + t[len(before):])):
        toml.write_text(before)
        fake.calls.clear()
        rewrite(how)
        got = tool(y, name=name, voice=str(voice))       # a name of its own: its layer's trash folder is named by the second
        stays = words.NEW_ROOM_STAYS.format(why=words.NEW_ROOM_FAILED["measure"], channel=words.NEW_ROOM_GONE, room=f"{name}-on-yerk")
        assert got == {"ok": False, "line": stays} and "free again" not in got["line"] and toml.read_text() == left[-1] != before
        assert ("delete_channel", MADE) in fake.calls and not (y.private / name).exists() and changes == []

    def stuck(*a, **kw):
        raise OSError(13, "a placeholder fault moving the folder")
    toml.write_text(before)
    rewrite(lambda t: t.replace("made new by", "made new, then noted, by"))
    monkeypatch.setattr(move.shutil, "move", stuck)
    got = tool(y, name="stuck", voice=str(voice))
    assert got == {"ok": False, "line": words.NEW_ROOM_NOT_MADE.format(why=words.NEW_ROOM_FAILED["measure"])} and changes == []


def test_a_swap_of_the_voice_s_folder_or_one_above_it_for_a_link_after_the_check_is_never_read_through(made, tmp_path, monkeypatch):
    """Finding C (K3): the stand-in swaps a folder for a link inside pinned's first call, after voice_of resolved its roots
    and before the open: a root itself (nested allowWrite folders, so it is a root of its own) for a link to the private
    folder, and a folder above a root for a link to a folder outside every root. Each is refused as a link and nothing is
    sent: the open walks from the root of the disk with no link anywhere on the way."""
    y, home, fake, changes, voice = made
    desk, real = tmp_path / "desk", nolink.pinned
    for folder in (desk / "inner", desk / "mid" / "inner", tmp_path / "outside" / "inner"):
        folder.mkdir(parents=True)
        (folder / "persona.md").write_text("# OUTSIDE every root\n" if "outside" in folder.parts else "# the room's own file of that name\n")
    for roots, swap, to in (([desk / "inner", desk], desk / "inner", y.private), ([desk / "mid" / "inner"], desk / "mid", tmp_path / "outside")):
        y.room_confs["example-room"]["sandbox"]["filesystem"]["allowWrite"] = [str(r) for r in roots]
        done: list[Path] = []

        def swapped(root, *parts, _swap=swap, _to=to, _done=done, **kw):
            if not _done:
                _done.append(_swap.rename(_swap.with_name(_swap.name + "-was")))
                _swap.symlink_to(_to)
            return real(root, *parts, **kw)
        monkeypatch.setattr(nolink, "pinned", swapped)
        assert tool(y, voice=str(roots[0] / "persona.md")) == {"ok": False, "line": words.NEW_ROOM_VOICE_LINK.format(name="persona.md")}, swap
        assert done and fake.calls == [] and not (y.private / "tryout").exists()


def test_a_voice_named_through_the_link_its_allowwrite_folder_is_named_by_is_taken(made, tmp_path):
    """Finding D (K3): the sandbox's allowWrite folder sits under a link, the owner's own setting: a voice named as the
    allowWrite names it is taken, and by its resolved path too; a link below that folder is still refused."""
    y, home, fake, changes, voice = made
    (real := tmp_path / "realparent" / "desk2").mkdir(parents=True)
    (tmp_path / "linkparent").symlink_to(tmp_path / "realparent")
    (real / "v.md").write_text("# a voice in an allowWrite folder whose parent is a link\n")
    y.room_confs["example-room"]["sandbox"]["filesystem"]["allowWrite"] = [str(tmp_path / "linkparent" / "desk2")]
    assert tool(y, voice=f"{tmp_path}/linkparent/desk2/v.md")["ok"]
    assert (y.private / "tryout" / "rooms" / "tryout.md").read_text() == (real / "v.md").read_text()
    assert tool(y, name="second", person=str(NEWCOMER + 1), voice=str(real / "v.md"), like="her-room")["ok"]
    (real / "via").symlink_to(real)
    assert tool(y, name="third", person=str(NEWCOMER + 2), voice=f"{tmp_path}/linkparent/desk2/via/v.md", like="her-room") == {
        "ok": False, "line": words.NEW_ROOM_VOICE_LINK.format(name="v.md")}


def test_a_voice_path_that_steps_back_with_dot_dot_is_refused_in_its_own_words(made, tmp_path):
    """Finding E (K3): a `..` anywhere in the path as written is refused before any normalising: one stepping back out of a
    link (read lexically it named another file than the room's shell reads there), one coming back into its own folder,
    and relative ones from the work folder; nothing made or sent."""
    y, home, fake, changes, voice = made
    (inner := tmp_path / "outside" / "inner").mkdir(parents=True)
    (tmp_path / "outside" / "voice.md").write_text("# OUTSIDE\n")
    (tmp_path / "desk" / "sub").symlink_to(inner)
    (work := y.state / "rooms" / "example-room" / "work").mkdir(parents=True, exist_ok=True)
    (work / "draft.md").write_text("# a draft of how the new room talks\n")
    for path in (f"{tmp_path}/desk/sub/../voice.md", f"{tmp_path}/desk/../desk/voice.md", "../work/draft.md", "x/../draft.md"):
        assert tool(y, voice=path) == {"ok": False, "line": words.NEW_ROOM_VOICE_BACK.format(name=Path(path).name)}, path
    assert fake.calls == [] and changes == [] and "tryout-on-yerk" not in rooms(y.private)


def test_no_line_of_a_failed_call_carries_the_fault_s_own_words(made, monkeypatch):
    """Finding G (K4, STYLE rule 4): rooms.toml's write failing (the undone line), the same with Discord refusing the delete
    (the stranded line), and a fault before the channel (the not-made line): each says what failed in words of words.py,
    no Errno, no exception's class name and no path; the fault's own words go to the log alone."""
    y, home, fake, changes, voice = made
    failing_rooms_write(y, monkeypatch)
    undone, deleted = tool(y, voice=str(voice))["line"], fake.delete_channel

    async def refused(cid):
        raise move.discord.Forbidden(resp(403), "a placeholder refusal")
    fake.delete_channel = refused
    stranded = tool(y, voice=str(voice))["line"]

    async def roles(guild):
        raise PermissionError(13, "Permission denied", str(y.private / "secrets"))
    fake.delete_channel, fake.get_roles = deleted, roles
    not_made = tool(y, name="second", person=str(NEWCOMER + 1), voice=str(voice))["line"]
    assert (undone, stranded, not_made) == (words.NEW_ROOM_UNDONE.format(why=words.NEW_ROOM_FAILED["rooms"]), words.NEW_ROOM_STRANDED.format(
        why=words.NEW_ROOM_FAILED["rooms"], room="tryout-on-yerk"), words.NEW_ROOM_NOT_MADE.format(why=words.NEW_ROOM_FAILED["discord"]))
    for line in (undone, stranded, not_made):
        assert not [w for w in ("Errno", "OSError", "PermissionError", "Forbidden", "No space", "denied", "/") if w in line], line


def test_the_bot_s_role_is_its_managed_role_by_its_tag_alone(made):
    """The judge's M02, M03: a plain role of the bot's own name and another bot's managed role, each allowed on the like
    channel, are left out; the bot's own managed role (its tags.bot_id) is kept, with the bot's member overwrite."""
    y, home, fake, changes, voice = made
    move.discord.Client.user = SimpleNamespace(id=BOT, name="placeholder-bot")

    async def roles(guild):
        return [{"id": "60", "name": "placeholder-bot", "managed": True, "tags": {"bot_id": str(BOT)}},
                {"id": "63", "name": "placeholder-bot", "managed": False},
                {"id": "64", "name": "another-bot", "managed": True, "tags": {"bot_id": "999"}}]
    found = [{"id": str(GUILD), "type": 0, "allow": "0", "deny": "1024"}, {"id": "60", "type": 0, "allow": "1024", "deny": "0"},
             {"id": "63", "type": 0, "allow": "1024", "deny": "0"}, {"id": "64", "type": 0, "allow": "1024", "deny": "0"}]

    async def get_channel(cid):
        return {"id": cid, "permission_overwrites": [dict(o) for o in found]}
    fake.get_roles, fake.get_channel = roles, get_channel
    assert tool(y, voice=str(voice))["ok"] and sent(fake) == [found[:2] + [BOTS, LET_IN]]


def test_the_like_room_s_name_inside_a_longer_word_does_not_stop_the_tool(made):
    """The judge's M05, the whole-word rule: her-room inside her-roomy and other-her-room names another thing, so it is made."""
    y, home, fake, changes, voice = made
    toml = y.private / "rooms.toml"
    toml.write_text(toml.read_text() + '\n[rooms.her-room.mcp.browse]\ntype = "stdio"\n'
                    'args = ["server.mjs", "--theme", "her-roomy", "--from", "other-her-room"]\n')
    assert tool(y, voice=str(voice))["ok"]


def test_a_failure_in_the_measure_after_the_write_takes_back_its_own_block_alone(made, monkeypatch):
    """The judge's M10: rooms.toml is written, then the measure fails; another writer appended a line meanwhile. The block
    this call wrote goes, the other writer's line stays, the channel is deleted and the layer is in the trash."""
    y, home, fake, changes, voice = made
    toml = y.private / "rooms.toml"
    before, other = toml.read_text(), "\n# another writer's line, appended while the call measured\n"

    def failing(*a, **kw):
        assert "[rooms.tryout-on-yerk]" in toml.read_text()
        toml.write_text(toml.read_text() + other)
        raise OSError(5, "a placeholder fault in the measure")
    monkeypatch.setattr(move, "measure", failing)
    got = tool(y, voice=str(voice))
    assert got["line"].startswith("not made: ") and got["line"].endswith(words.NEW_ROOM_UNDONE.split("\n", 1)[1]), got
    assert toml.read_text() == before + other and ("delete_channel", MADE) in fake.calls
    assert not (y.private / "tryout").exists() and changes == [] and "tryout-on-yerk" not in rooms(y.private)


def test_a_delete_discord_refuses_is_said_and_never_claimed_done(made, monkeypatch):
    """The judge's M11: the write fails after the channel is made and Discord refuses the delete: the stranded line, naming
    the channel."""
    y, home, fake, changes, voice = made
    failing_rooms_write(y, monkeypatch)

    async def refused(cid):
        raise move.discord.Forbidden(resp(403), "a placeholder refusal")
    fake.delete_channel = refused
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_STRANDED.format(why=words.NEW_ROOM_FAILED["rooms"], room="tryout-on-yerk")}


def test_discord_not_answering_on_the_like_channel_s_read_or_with_a_500_is_down(made):
    """The judge's M12, M14: a 503 reading the like room's channel and a 500 making the channel or reading it are Discord not
    answering."""
    y, home, fake, changes, voice = made
    read, make = fake.get_channel, fake.create_channel
    for call, e in (("get_channel", move.discord.DiscordServerError(resp(503), "a placeholder fault")),
                    ("create_channel", move.discord.DiscordServerError(resp(500), "a placeholder fault")),
                    ("get_channel", move.discord.HTTPException(resp(500), "a placeholder fault"))):
        async def fault(*a, _e=e, **kw):
            raise _e
        fake.get_channel, fake.create_channel = read, make
        setattr(fake, call, fault)
        assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_DISCORD_DOWN}, (call, e)


def test_the_tool_s_loads_and_writes_run_off_the_daemon_s_loop(made, monkeypatch):
    """The judge's M15, M16, M17: the first load with its walls, the layer's writes, rooms.toml's backup and write each run
    off the loop."""
    y, home, fake, changes, voice = made
    seen, real_w, real_walls = [], move.write_private, move.context.walls

    def w(p, *a, **k):
        seen.append(("write", Path(p).name, threading.current_thread() is threading.main_thread()))
        return real_w(p, *a, **k)

    def walls(*a, **k):
        seen.append(("walls", "", threading.current_thread() is threading.main_thread()))
        return real_walls(*a, **k)
    monkeypatch.setattr(move, "write_private", w)
    monkeypatch.setattr(move.context, "walls", walls)
    assert tool(y, voice=str(voice))["ok"]
    assert {s[1] for s in seen} >= {"persona.md", "rooms.toml", ""} and not [s for s in seen if s[2]], seen


def test_a_value_holding_the_like_room_s_work_folder_as_it_resolves_stops_the_tool(made, tmp_path):
    """The judge's M19: her-room's work folder is a link to a folder whose path names no room; a plug-in passing that folder
    stops it, nothing sent."""
    y, home, fake, changes, voice = made
    (cache := tmp_path / "cachedir").mkdir()
    (work := y.state / "rooms" / "her-room" / "work").parent.mkdir(parents=True, exist_ok=True)
    work.symlink_to(cache)
    toml = y.private / "rooms.toml"
    toml.write_text(toml.read_text() + f'\n[rooms.her-room.mcp.browse]\ntype = "stdio"\nargs = ["server.mjs", "--cache", "{cache.resolve()}/x"]\n')
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_NOT_MADE.format(
        why=words.NEW_ROOM_LIKE_OWN.format(key="mcp.browse.args", like="her-room"))}
    assert fake.calls == []


def test_a_voice_in_a_missing_folder_makes_no_folder(made, tmp_path):
    """The judge's M23: a voice named in a folder that is not there is no file, and no folder is made for it."""
    y, home, fake, changes, voice = made
    got = tool(y, voice=str(tmp_path / "desk" / "nosuch" / "deeper" / "voice.md"))
    assert got == {"ok": False, "line": words.NEW_ROOM_VOICE_FILE.format(name="voice.md")} and not (tmp_path / "desk" / "nosuch").exists()


def test_an_allowwrite_folder_inside_yerk_s_own_is_no_voice_root(made):
    """The judge's M26: a sandbox allowWrite folder inside the state folder (another room's work folder) is no root of the
    voice."""
    y, home, fake, changes, voice = made
    (other := y.state / "rooms" / "her-room" / "work").mkdir(parents=True, exist_ok=True)
    (v := other / "voice.md").write_text("# another room's draft of how a room talks\n")
    y.room_confs["example-room"]["sandbox"]["filesystem"]["allowWrite"] = [str(other)]
    assert tool(y, voice=str(v)) == {"ok": False, "line": words.NEW_ROOM_VOICE_WHERE.format(name="voice.md")} and fake.calls == []


def test_a_layer_there_before_the_call_is_never_moved_to_the_trash(made, monkeypatch):
    """The judge's M09: move.add on the tool's road over a layer folder there before, the write failing past the channel: the
    channel is deleted and the folder stays where it was (the daemon's name check refuses such a name first)."""
    y, home, fake, changes, voice = made
    (lay := y.private / "tryout").mkdir()
    (lay / "keep.md").write_text("# there before the call\n")
    failing_rooms_write(y, monkeypatch)
    a = argparse.Namespace(room="tryout", source="", person=NEWCOMER, voice="", voice_text="# a voice\n", since=None, like="her-room",
                           fresh=True, dry_run=False, private=str(y.private), state=str(y.state), hook=False, who=WHO, owner="the owner")
    with pytest.raises(OSError):
        asyncio.run(move.add(a, lambda s: None))
    assert getattr(a, "undone", "") == "deleted" and (lay / "keep.md").is_file()


# the restart's road: yerkd gave no status after it, and what the room wrote goes back, its channel with it while nobody wrote there
@pytest.mark.parametrize("then", ["deleted", "written", "kept"])
def test_a_restart_with_no_status_after_it_puts_the_room_back_and_its_channel_too_while_nobody_wrote_there(made, monkeypatch, then):
    from test_setup import Quiet
    y, home, fake, changes, voice = made
    y.link, before = None, setup.texts(y.private)                    # nothing up to serve it on: the restart's road
    assert tool(y, voice=str(voice))["ok"] and changes[0]["channel"] == MADE
    read = fake.get_channel

    async def get_channel(cid):                                     # somebody wrote in it since: Discord names the last message
        return {**await read(cid), **({"last_message_id": "4242"} if then == "written" else {})}

    async def refused(cid):
        fake.calls.append(("delete_channel", cid))
        raise move.discord.Forbidden(resp(403), "a placeholder refusal")
    fake.get_channel, fake.delete_channel = get_channel, refused if then == "kept" else fake.delete_channel
    Quiet(monkeypatch)
    monkeypatch.setattr(setup.deploy, "quiet", lambda *a, **k: (True, ""))
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: None)          # no status after the restart
    setup.keep_waits(y.state, {"unit": "yerkd-standin", "changes": changes})
    said: list[str] = []
    assert setup.restart(y.private, y.state, say=said.append, sleep=lambda s: None, proof=0) == 1
    assert said == [f"{words.NOT_DONE} " + words.SETUP_PUT_BACK.format(unit="yerkd-standin", s="0", names="added tryout-on-yerk")
                    + "; " + words.PUT_BACK_CHANNEL[then].format(room="tryout-on-yerk")], said
    assert ("delete_channel", MADE) in fake.calls if then != "written" else not [c for c in fake.calls if c[0] == "delete_channel"]
    assert setup.texts(y.private) == before and not (y.private / "tryout").exists() and "tryout-on-yerk" not in rooms(y.private)


def test_a_config_change_s_put_back_touches_no_channel(made, monkeypatch):
    from test_setup import Quiet
    y, home, fake, changes, voice = made
    Quiet(monkeypatch)
    monkeypatch.setattr(setup.deploy, "quiet", lambda *a, **k: (True, ""))
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: None)
    setup.keep_waits(y.state, {"unit": "yerkd-standin", "changes": [{"name": "research", "op": "on", "texts": {}, "written": [], "moved": []}]})
    said: list[str] = []
    assert setup.restart(y.private, y.state, say=said.append, sleep=lambda s: None, proof=0) == 1
    assert said == [f"{words.NOT_DONE} " + words.SETUP_PUT_BACK.format(unit="yerkd-standin", s="0", names="on research")]
    assert not [c for c in fake.calls if c[0] in ("delete_channel", "channel")]


# an undo's trash folder is its own: two in one second never share one, and a put-back that moved nothing makes none
def test_two_undos_in_one_second_each_keep_a_folder_whole_and_one_that_moved_nothing_leaves_none(tmp_path, monkeypatch):
    priv, state = tmp_path / "private", tmp_path / "state"
    priv.mkdir(), state.mkdir()
    (state / "setup.json").write_text("{}")
    held = {"%Y-%m-%d": "2026-01-02", "%H%M%S": "030405", "%Y-%m-%d/%H%M%S": "2026-01-02/030405"}      # the clock on one second
    monkeypatch.setattr(setup.time, "strftime", lambda f, *a: held[f])
    for n in ("one", "two"):                                        # two undos of one name
        (priv / "tryout").mkdir()
        (priv / "tryout" / "kept.md").write_text(f"the made-up {n}\n")
        setup.put_back(priv, state, [{"name": "tryout-on-yerk", "op": "added", "texts": {}, "journal": None, "written": ["tryout"], "moved": []}])
    day = state / "trash" / "2026-01-02"
    assert sorted(p.name for p in day.iterdir()) == ["030405", "030405-1"] and not (priv / "tryout").exists()
    assert [sorted(str(p.relative_to(day / f)) for p in (day / f).rglob("*")) for f in ("030405", "030405-1")] == [
        ["setup", "setup/tryout", "setup/tryout/kept.md"]] * 2
    assert [(day / f / "setup" / "tryout" / "kept.md").read_text() for f in ("030405", "030405-1")] == ["the made-up one\n", "the made-up two\n"]
    setup.put_back(priv, state, [{"name": "none", "op": "added", "texts": {}, "journal": None, "written": ["gone"], "moved": []}])
    assert sorted(p.name for p in day.iterdir()) == ["030405", "030405-1"]
    assert setup.trash(state) == day / "030405-2" / "setup" and (day / "030405-2").is_dir()


def test_a_room_whose_only_person_was_added_by_asking_is_offered_and_taken_as_the_room_to_copy(made):
    """her-room answers a person the owner had it answer by asking, and nobody rooms.toml names: offered, and made like, as a
    room with people; the new room answers its own person alone, never hers."""
    y, home, fake, changes, voice = made
    toml = y.private / "rooms.toml"
    toml.write_text(toml.read_text().replace(f"people = [{LISTED}]\n", "", 1))
    assert "people" not in rooms(y.private)["her-room"]
    (y.state / "rooms" / "her-room").mkdir(parents=True, exist_ok=True)
    (y.state / "rooms" / "her-room" / "override.json").write_text(json.dumps({"people": [{"id": str(LISTED), "name": "p31", "day": "Jan 1", "by": "m:1"}]}))
    assert move.answers(y.state, "her-room", rooms(y.private)["her-room"]) == {LISTED}
    offered = tool(y, voice=str(voice), like="no-such-room")["line"]
    assert offered == words.NEW_ROOM_LIKE.format(like="no-such-room", rooms="her-room"), offered
    y.link = y.channels["example-room"]
    got = tool(y, voice=str(voice), like="her-room")
    assert got["ok"] and got["line"].startswith(words.NEW_ROOM_MADE.format(room="tryout-on-yerk", like="her-room", channel=MADE)), got
    assert rooms(y.private)["tryout-on-yerk"]["people"] == [NEWCOMER] and LISTED not in y.link.people[int(MADE)]
