"""Checks that a person's room made like a room whose shell is trusted starts with that room's tools and its own sandbox table
(need 214). The case behind it: rooms kept ready ahead of the people they are for were made like one whose shell runs inside
the daemon's wall with no network, and each came out with the person template's Read, Grep and Glob and no sandbox table. Both
were then written into rooms.toml after the make, where the running daemon reads a served room's block only at its next start,
so no such room could be given to anyone until then. Now the room it is made like gives them with its wall (move.as_like), on
the tool's road and `yerk room add`'s alike, and the room is served with them at once. Every room, person and value here is a
placeholder."""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from test_discord import OWNER
from test_move import COUSIN, OLD, ROOMS, layer, run  # noqa: F401  (`yerk room add` against a fake Discord)
from test_new_room import MADE, NEWCOMER, made, tool, tree  # noqa: F401  (the new_room tool against a fake Discord)
from test_people import install
from test_standing_rooms import ahead, word

import yerk_ai.move as move
from yerk_ai import context, memory, setup, words
from yerk_ai.config import REPO, load_toml, rooms

TOOLS = ["Read", "Grep", "Glob", "Bash", "Write"]                      # a shell among them
NET = {"filesystem": {"denyRead": ["/srv/shared/kept"]}, "network": {"strictAllowlist": True, "allowedDomains": ["docs.example.org"]}}
TABLE = ('\n[rooms.{room}.sandbox.filesystem]\ndenyRead = ["/srv/shared/kept"]\n\n[rooms.{room}.sandbox.network]\nstrictAllowlist = true\n'
         'allowedDomains = ["docs.example.org"]\n')
PERSON = load_toml(REPO / "examples" / "rooms" / "person.toml")


@pytest.fixture
def walled(tmp_path, monkeypatch):
    """Ahead of `made`, which starts the daemon on these folders: her-room, the room the tool makes rooms like, with a shell
    among its tools, that shell trusted, and a sandbox table of its own, in a home of the test's (its wall is built around it)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    priv, _ = install(tmp_path, tools=str(TOOLS).replace("'", '"') + '\nshell = "trusted"')
    with (priv / "rooms.toml").open("a") as f:
        f.write(TABLE.format(room="her-room"))
    return priv


def test_a_room_made_like_one_with_a_trusted_shell_starts_with_its_tools_and_its_sandbox_table_and_is_served_with_them(walled, made):  # noqa: F811
    """The wall: made like a room with a shell and a sandbox table of its own, a room came out with Read, Grep and Glob and no
    table, and the lines written into rooms.toml after it waited for a restart. Made like it now, its block holds both as that room's has them,
    through the people guard as written, and the room is served at once on them: its first process has the shell, inside the
    daemon's wall with that table's allowlist, walled from the room it is made like. Nothing is restarted, nothing else of
    rooms.toml changes, and the tool's line says the tools and the table came with it."""
    y, home, fake, changes, voice = made
    y.link, like, text = y.channels["example-room"], rooms(y.private)["her-room"], (y.private / "rooms.toml").read_text()
    assert like["tools"] == TOOLS and like["shell"] == "trusted" and like["sandbox"] == NET
    got = tool(y, voice=str(voice))
    assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room="tryout-on-yerk", like="her-room", channel=MADE)
                   + words.NEW_ROOM_TOOLS.format(like="her-room") + "\n" + words.NEW_ROOM_SERVED}
    b = rooms(y.private)["tryout-on-yerk"]
    assert b["tools"] == TOOLS and b["shell"] == "trusted" and b["sandbox"] == NET
    assert b["people"] == [NEWCOMER] and b["sealed"] is True and b["privacy"] == "family" and b["layer"] == str((y.private / "tryout").resolve())
    assert rooms(y.private)["her-room"] == like and (y.private / "rooms.toml").read_text().startswith(text)     # the room it is made like as it was
    assert changes == [] and not y.made and y.link.rooms[int(MADE)] is y.rooms["tryout-on-yerk"]                 # served, no restart asked
    assert y.room_confs["tryout-on-yerk"] == b                         # the daemon runs it on the block as written: no later start reads more
    spec = y.spec_for("tryout-on-yerk")
    box = spec.settings["sandbox"]
    assert spec.tools == [*TOOLS, "Edit"] and box["network"] == NET["network"]     # Edit after its own, as any room with people that reads
    assert NET["filesystem"]["denyRead"][0] in box["filesystem"]["denyRead"]       # its table's deny beside the daemon's
    assert (box["enabled"], box["allowUnsandboxedCommands"], box["failIfUnavailable"]) == (True, False, True)   # the daemon's wall, whole
    denied = [Path(p) for p in box["filesystem"]["denyRead"]]

    def shut(folder):
        return any(folder.resolve().is_relative_to(d) for d in denied)
    assert shut(y.private / "layers" / "her-room") and shut(y.state / "rooms" / "her-room") and shut(y.private / "rooms.toml")
    assert not shut(y.state / "rooms" / "tryout-on-yerk" / "work") and not shut(Path(b["layer"]))     # its own folders are its shell's


def test_a_room_made_like_one_with_no_trusted_shell_takes_the_template_s_own_tools_and_no_sandbox_table(made):  # noqa: F811
    """A room that only reads gives no tools and no table: one made like it has the person template's Read, Grep and Glob, and
    a sandbox table found in that room's block is dropped as before, the tool's line saying nothing of either."""
    y, home, fake, changes, voice = made
    toml = y.private / "rooms.toml"
    toml.write_text(toml.read_text() + TABLE.format(room="her-room"))
    assert rooms(y.private)["her-room"]["sandbox"] == NET and "shell" not in rooms(y.private)["her-room"]
    y.link = y.channels["example-room"]
    got = tool(y, voice=str(voice))
    assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room="tryout-on-yerk", like="her-room", channel=MADE) + "\n" + words.NEW_ROOM_SERVED}
    b = rooms(y.private)["tryout-on-yerk"]
    assert b["tools"] == ["Read", "Grep", "Glob"] and not {"sandbox", "shell"} & set(b)
    assert y.spec_for("tryout-on-yerk").tools == ["Read", "Grep", "Glob", "Write", "Edit"] and "sandbox" not in y.spec_for("tryout-on-yerk").settings


def test_rooms_made_ahead_on_the_standing_word_each_start_with_the_tools_and_the_table_of_the_room_they_are_made_like(walled, made):  # noqa: F811
    """The ask's own road: rooms made ahead of their people, one after another in a turn that holds no words of the owner's, on
    their standing word for the room they are made like. Each is served at once with that room's tools and sandbox table, and
    its line says so before what the word gives it."""
    y, home, fake, changes, voice = made
    ids, y.link = iter(range(70, 80)), y.channels["example-room"]

    async def create(guild, kind, **kw):
        fake.calls.append(("create_channel", guild, kind, kw))
        return {"id": str(next(ids))}
    fake.create_channel = create
    assert word(y, home)["ok"]
    for n, (name, cid) in enumerate((("spare-one", "70"), ("spare-two", "71"), ("spare-three", "72")), 1):
        got = ahead(y, home, voice, name=name)
        assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room=f"{name}-on-yerk", like="her-room", channel=cid)
                       + words.NEW_ROOM_TOOLS.format(like="her-room") + words.MAKES_SENDER + "\n" + words.NEW_ROOM_SERVED}, name
        b = rooms(y.private)[f"{name}-on-yerk"]
        assert (b["tools"], b["shell"], b["sandbox"], b["people"]) == (TOOLS, "trusted", NET, [OWNER]), name
        assert y.spec_for(f"{name}-on-yerk").settings["sandbox"]["network"] == NET["network"] and y.made_today("example-room") == n
    assert changes == [] and {"spare-one-on-yerk", "spare-two-on-yerk", "spare-three-on-yerk"} <= set(y.rooms)


@pytest.mark.parametrize("table, key", [
    ('[rooms.her-room.sandbox.filesystem]\ndenyRead = ["{work}/kept"]\n', "sandbox.filesystem.denyRead"),
    ('[rooms.her-room.sandbox.filesystem]\ndenyWrite = ["/srv/notes/her-room/drafts"]\n', "sandbox.filesystem.denyWrite")])
def test_a_sandbox_table_that_names_the_room_it_is_made_like_or_holds_a_folder_of_its_own_stops_the_tool(walled, made, table, key):  # noqa: F811
    """What a trusted room gives is checked as the rest of its wall is: a deny that holds one of its own folders, or names it,
    is that room's own, and a room for someone new takes none of it. The tool says which key, and nothing is made or sent."""
    y, home, fake, changes, voice = made
    toml = y.private / "rooms.toml"
    toml.write_text(toml.read_text().replace(TABLE.format(room="her-room"), "\n" + table.format(work=y.state / "rooms" / "her-room" / "work")))
    kept = tree(y.private)
    got = tool(y, voice=str(voice))
    assert got == {"ok": False, "line": words.NEW_ROOM_NOT_MADE.format(why=words.NEW_ROOM_LIKE_OWN.format(key=key, like="her-room"))}
    assert fake.calls == [] and changes == [] and tree(y.private) == kept
    toml.write_text(toml.read_text().replace("\n" + table.format(work=y.state / "rooms" / "her-room" / "work"),
                                             '\n[rooms.her-room.sandbox.filesystem]\ndenyRead = ["/srv/notes/kept"]\n'))
    assert tool(y, voice=str(voice))["ok"]                              # a deny that is no folder of that room's comes with the rest
    assert rooms(y.private)["tryout-on-yerk"]["sandbox"] == {"filesystem": {"denyRead": ["/srv/notes/kept"]}}


def test_yerk_room_add_makes_a_person_s_room_like_a_trusted_one_with_its_tools_and_its_sandbox_table(layer, capsys):  # noqa: F811
    """The same road from a terminal: `yerk room add --person` like a room whose shell is trusted writes that room's tools and
    its sandbox table into the new block, which loads as built and passes the daemon's guard; the dry run prints them first."""
    priv, state, fake = layer
    (priv / "rooms.toml").write_text(ROOMS.replace('tools = ["Read", "Grep", "Glob"]\nprivacy = "family"',
                                                   f'tools = {str(TOOLS).replace(chr(39), chr(34))}\nshell = "trusted"\nprivacy = "family"')
                                     + TABLE.format(room="aunt-room"))
    args = ("cousin", "--from", f"discord:{OLD}", "--person", str(COUSIN))
    assert run(priv, state, *args, "--dry-run") == 0 and "cousin-on-yerk" not in rooms(priv)
    shown = tomllib.loads(capsys.readouterr().out.split("in backups/:\n", 1)[1].split("\nhistory: ", 1)[0])["rooms"]["cousin-on-yerk"]
    assert (shown["tools"], shown["shell"], shown["sandbox"]) == (TOOLS, "trusted", NET)
    assert run(priv, state, *args) == 0
    rs = rooms(priv)
    b = rs["cousin-on-yerk"]
    assert (b["tools"], b["shell"], b["sandbox"], b["people"]) == (TOOLS, "trusted", NET, [COUSIN]) and b["sealed"] is True
    assert rs["aunt-room"]["sandbox"] == NET and rs["aunt-room"]["tools"] == TOOLS                      # the other room as it was
    context.walls(priv, state, memory.settings(priv, state, {"root": "memory"}).scope.roots, rs)   # the daemon's guard


def test_the_template_says_what_a_trusted_room_gives_and_any_other_room_gives_neither():
    """move.as_like is the one place it is decided: the person template names the keys (`trusted`), a room whose shell is
    trusted gives those it has, neither dropped nor set over, and every other room, a template with no such key (the owner's)
    and a trusted room with no tools of its own leave the template as it is written."""
    assert PERSON["trusted"] == ["tools", "sandbox"] and "sandbox" in PERSON["drop"] and PERSON["set"]["tools"] == ["Read", "Grep", "Glob"]
    like = {"channel": "discord:1", "shell": "trusted", "tools": TOOLS, "sandbox": NET, "read": ["~/notes"]}
    t = move.as_like(PERSON, like)
    assert "sandbox" not in t["drop"] and "tools" not in t["set"] and {"read", "sealed"} <= set(t["drop"]) and t["set"]["sealed"] is True
    block = move.block_of(t, like, {"name": "n", "channel": "2", "layer": "/srv/n", "who": "", "owner": ""})
    assert (block["tools"], block["sandbox"], block["shell"]) == (TOOLS, NET, "trusted") and "read" not in block and block["channel"] == "discord:2"
    assert move.as_like(PERSON, like | {"shell": None}) == PERSON == move.as_like(PERSON, {"tools": TOOLS, "sandbox": NET})
    bare = move.as_like(PERSON, {"shell": "trusted"})                  # nothing of its own to give: the template's tools, no table
    assert bare["set"]["tools"] == ["Read", "Grep", "Glob"] and "sandbox" in bare["drop"]
    owner = load_toml(REPO / "examples" / "rooms" / "owner.toml")
    assert "trusted" not in owner and move.as_like(owner, like) == owner
    assert setup.texts and PERSON["drop"] == load_toml(REPO / "examples" / "rooms" / "person.toml")["drop"]   # as_like changed no template


def test_an_empty_table_is_written_as_its_header_so_the_block_loads_as_built():
    """A sandbox table that holds nothing, or a sub-table of it that does, is part of the block a trusted room gives: written as
    its header alone, where it used to be left out and the block then refused as one that would not load as it was built."""
    for table in ({"channel": "discord:1", "sandbox": {}}, {"channel": "discord:1", "sandbox": {"enabled": True, "filesystem": {}}},
                  {"channel": "discord:1", "mcp": {"web": {"args": ["a"]}}, "sandbox": {"network": {"allowedDomains": []}}}):
        assert tomllib.loads("\n".join(move.toml_lines("rooms.r", table)))["rooms"]["r"] == table
