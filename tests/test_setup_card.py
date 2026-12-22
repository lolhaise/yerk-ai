"""Checks /setup's card on the rooms' own bot and the `setup` tool (D7 to D9), against fake interactions on a copy of the example
layer: the card answered for the owner alone and posted in an owner room's own channel (the check's lines, then a post a group,
a button for each switch by its state, raw components with no view kept), every other caller, a room with people and a
watched channel refused in one ephemeral line with nothing posted; a tap that asks for a key answered with a form kept in no
store, its submit writing the key 0600 with the key in no log record, ledger row or answer; a slow tap answered in two; and the
tool the owner rooms' alone. Every key is a made-up canary; nothing reaches Discord or systemd."""
import asyncio
import json
import logging
import re
import shutil
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace as NS

import discord
import pytest
from test_saved import OTHER_CH, OWNER, PERSON, POST, QUIET, QUIET_CH, ROOM, ROOM_CH, STRANGER, Client, Tap, buttons
from test_setup import LADDER, own_mail, snapshot
from test_slash import FAKE, It

import yerk_ai.channels.discord as dmod
from yerk_ai import mcp_server, setup, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import SETUP_TOOL, Yerkd

KEY = "not-a-real-" + "card-key"
CHECK = [f"{words.DONE} the private folder: ok", f"{words.NOTHING} bwrap: not on the PATH"]


@pytest.fixture
def y(tmp_path, monkeypatch):
    """The daemon on a copy of the example layer whose [defaults] runs the web plug-in as web-ladder (the browser on); the
    check a stand-in of two lines; a systemd-run would fail the test."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    (tmp_path / "state").mkdir()
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path / "state", only_account=Account("one", tmp_path / "cfg1"))
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    with (priv / "rooms.toml").open("a") as f:
        f.write(LADDER.format(browser=', "mcp__web-ladder__web_browser"', server=setup.SERVER, priv=priv, state=d.state))
    d.private = priv
    monkeypatch.setattr(setup, "check", lambda private, state, run=None, say=print: [say(x) for x in CHECK] and 0)
    monkeypatch.setattr(setup, "begin", lambda argv: pytest.fail("a restart was started"))
    return d


def on_discord(y, people=frozenset()):
    client = Client()
    dc = DiscordChannel("token", OWNER, [], y.ledger, client=client, state=y.state, daemon=y)
    dc.add_room(ROOM_CH, y.add_room(ROOM, dc), OTHER_CH, people=people)
    dc.add_room(QUIET_CH, y.add_room(QUIET, dc))
    return dc, client


class Form(Tap):
    """A tap whose answer may be a form (send_modal), on the card's post `post`; and a form's submit with its typed fields."""
    def __init__(self, custom_id, user=OWNER, channel=ROOM_CH, post=POST, fields=None):
        super().__init__(custom_id, user, channel)
        self.message = NS(id=post)
        self.response.send_modal = self._modal
        if fields is not None:
            self.type = discord.InteractionType.modal_submit
            self.data = {"custom_id": custom_id, "components": [{"type": 18, "id": i, "component": {"type": 4, "id": i + 1, "custom_id": k,
                                                                                                    "value": v}}
                                                                for i, (k, v) in enumerate(fields.items(), 1)]}

    async def _modal(self, modal):
        self.said.append(("modal", modal, None))


def run(dc, it):
    asyncio.run(dc.on_interaction(it))
    return it.said


def setup_slash(dc, user=OWNER, channel=ROOM_CH):
    it = It("setup", user=user, channel=channel)
    return run(dc, it)


def test_setup_posts_the_check_and_a_post_a_group_each_switch_a_button_by_its_state_for_the_owner_alone(y):
    dc, client = on_discord(y)
    assert setup_slash(dc) == [("message", f"{words.DONE} the setup card is posted in this room: a button each", True)]
    posts = client.posts
    assert [p["channel"] for p in posts] == [ROOM_CH] * 5 and client.dms == []
    assert posts[0]["content"] == "\n".join([*CHECK, "-# /setup brings this back"]) and buttons(posts[0]) == []
    assert [p["content"].splitlines()[0] for p in posts[1:]] == ["-# reach", "-# mail", "-# media", "-# self"]
    reach = posts[1]["content"].splitlines()
    assert reach[1] == f"{words.DONE} browser: on. Pages, search and pictures from the web, and a browser that opens, reads and fills pages"
    assert reach[2] == f"{words.NOTHING} research: off; on asks an Exa key. Research with its sources, and a page watched until it says yes"
    ids = [[(b["custom_id"], b["label"]) for b in buttons(p)] for p in posts[1:]]
    assert ids == [[("yerk-setup:browser:off", "Turn off browser"), ("yerk-setup:research:on", "Turn on research")],
                   [("yerk-setup:email:on", "Turn on email"), ("yerk-setup:mail-watch:on", "Turn on mail-watch"),
                    ("yerk-setup:mail-codes:on", "Turn on mail-codes")],
                   [("yerk-setup:openai:on", "Turn on openai"), ("yerk-setup:motion:on", "Turn on motion"),
                    ("yerk-setup:voice-notes:on", "Turn on voice-notes")], []]
    assert all(len(row["components"]) <= 5 for p in posts for row in p.get("components") or [])
    assert y.ledger.db.execute("SELECT count(*) FROM outbound WHERE kind = 'setup-card'").fetchone()[0] == 5
    # anyone else, a room with people, a watched channel: one ephemeral line each, nothing posted
    assert setup_slash(dc, user=STRANGER) == [("message", f"{words.NOT_DONE} {words.NOT_OWNER}", True)]
    assert setup_slash(dc, channel=OTHER_CH) == [("message", f"{words.NOT_DONE} {words.WATCHED.format(room=ROOM, own=ROOM_CH)}", True)]
    people, client2 = on_discord(y, people=frozenset({PERSON}))
    assert setup_slash(people) == [("message", f"{words.NOT_DONE} the setup card is for a room of yours alone: /setup in one with no people", True)]
    assert client2.posts == [] and len(client.posts) == 5


def test_a_tap_that_asks_for_a_key_is_a_form_kept_in_no_store_and_its_submit_writes_the_key_and_edits_the_post(y, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(dmod, "QUICK", 30.0)                         # one answer, however busy the machine
    dc, client = on_discord(y)
    key = y.private / "secrets" / "exa.key"
    said = run(dc, Form("yerk-setup:research:on"))
    assert [(h, e) for h, _, e in said] == [("modal", None)]
    modal = said[0][1]
    assert modal.is_finished() and modal.custom_id == "yerk-setup:research:ask" and len(modal.title) <= 45
    assert modal.to_dict()["title"] == "research: sent through Discord to your bot"
    (field,) = modal.to_dict()["components"]
    assert (field["type"], field["label"], field.get("description")) == (18, "an Exa key", None)
    assert {k: field["component"][k] for k in ("type", "style", "custom_id", "required")} == {"type": 4, "style": 1, "custom_id": "key", "required": True}
    assert not key.exists()
    # the same submit from anyone else, or from a room with people: refused, nothing written
    assert run(dc, Form("yerk-setup:research:ask", user=STRANGER, fields={"key": KEY})) == [("message", f"{words.NOT_DONE} {words.NOT_OWNER}", True)]
    people, _ = on_discord(y, people=frozenset({PERSON}))
    assert run(people, Form("yerk-setup:research:ask", fields={"key": KEY}))[0][1].startswith(f"{words.NOT_DONE} the setup card is for")
    assert not key.exists() and client.edits == []
    # the owner's submit: the key straight to its file, the post's lines and buttons edited to on
    said = run(dc, Form("yerk-setup:research:ask", fields={"key": KEY}))
    assert len(said) == 1 and said[0][0] == "message" and said[0][2] is True
    assert said[0][1].splitlines() == [f"{words.DONE} read an Exa key (typed in /setup's form), never an argument",
                                       f"{words.DONE} wrote secrets/exa.key, 0600",
                                       f"{words.DONE} wrote 2 allow line(s) for [defaults.mcp.web-ladder] in rooms.toml",
                                       f"{words.DONE} research is on",
                                       f"{words.PLAIN} no yerkd running: nothing to restart; its next start reads research",
                                       words.SETUP_VIA.format(name="research")]
    assert key.read_text() == KEY + "\n" and key.stat().st_mode & 0o777 == 0o600
    ((cid, mid, content, _),) = client.edits
    assert (cid, mid) == (ROOM_CH, POST) and f"{words.DONE} research: on. Research with" in content
    dump = "\n".join(sqlite3.connect(y.state / "ledger.sqlite").iterdump())
    assert KEY not in caplog.text and KEY not in dump and KEY not in json.dumps(client.posts) and KEY not in content
    assert any("setup: the owner's form for research in room example-room, its fields key" in r.getMessage() for r in caplog.records)


def test_a_form_field_past_discords_45_characters_is_cut_at_a_word_and_said_whole_in_its_description(y):
    dc, _ = on_discord(y)
    ((how, modal, _),) = run(dc, Form("yerk-setup:email:on"))
    fields = modal.to_dict()["components"]
    assert how == "modal" and [(f["label"], f.get("description"), f["component"]["custom_id"]) for f in fields] == [
        ("your Gmail address", None, "address"),
        ("an app password for it, made in your...", "an app password for it, made in your Google account", "password")]


def test_a_tap_on_email_where_the_install_has_its_own_gmail_answers_without_a_form_and_writes_nothing(y, monkeypatch):
    monkeypatch.setattr(dmod, "QUICK", 30.0)                         # one answer, however busy the machine
    own_mail(y.private)
    was = snapshot(y.private)
    dc, client = on_discord(y)
    assert run(dc, Form("yerk-setup:email:on")) == [
        ("message", f"{words.DONE} email is on already, from your own [gmail] in yerkd.toml, which yerk setup did not write; nothing written",
         True)]
    assert run(dc, Form("yerk-setup:email:off")) == [
        ("message", f"{words.PLAIN} yerkd.toml's [gmail] is email's and yerk setup did not write it: its lines stay; nothing written", True)]
    assert snapshot(y.private) == was and not (y.private / "secrets" / "gmail.password").exists()
    assert [c for _, _, c, _ in client.edits][-1].splitlines()[1:3] == [
        f"{words.DONE} email: on. Email sent as you from your Gmail, each one after your yes",
        f"{words.DONE} mail-watch: on. A line in the room when an answer to an email you sent lands"]


def test_a_slow_tap_is_answered_in_two_and_its_post_edited_once(y, monkeypatch):
    dc, client = on_discord(y)
    monkeypatch.setattr(dmod, "QUICK", 0.05)

    def slow(private, state, dry=False, run=None, say=print):        # npm and a Chromium download, stood in by a wait
        time.sleep(0.3)
        say(f"{words.DONE} installed the web plug-in's packages (npm ci --omit=dev in plugins/web)")
        return 0
    monkeypatch.setattr(setup, "on", slow)
    (y.private / "rooms.toml").write_text((EXAMPLE_PRIVATE / "rooms.toml").read_text())     # the browser off
    said = run(dc, Form("yerk-setup:browser:on"))
    assert [(h, e) for h, _, e in said] == [("defer", True), ("followup", True)]
    assert said[1][1] == f"{words.DONE} installed the web plug-in's packages (npm ci --omit=dev in plugins/web)"
    assert len(client.edits) == 1 and client.edits[0][:2] == (ROOM_CH, POST)


def via_server(y, monkeypatch, room, **args):
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: room)
    got = asyncio.run(mcp_server.build(y, y.port, y.hook).call_tool("setup", args))
    return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)


def test_the_setup_tool_lists_in_an_owner_room_refuses_a_key_and_a_room_with_people_and_is_on_no_such_room_s_allow(y, monkeypatch):
    got = via_server(y, monkeypatch, ROOM, op="list")
    assert got["ok"] and len(got["lines"]) == 14 and got["lines"][1].startswith(f"{words.NOTHING} research: off; on asks an Exa key.")
    assert via_server(y, monkeypatch, ROOM, op="on", name="research") == {
        "ok": False, "error": "research asks for a key, and a key is never typed in a room: the owner turns it on with its button on "
                              "/setup's card, or with `yerk setup on research` in a terminal"}
    assert not (y.private / "secrets" / "exa.key").exists()
    assert via_server(y, monkeypatch, ROOM, op="grant") == {"ok": False, "error": words.SETUP_OPS}
    assert SETUP_TOOL in y.spec_for(ROOM).settings["permissions"]["allow"]
    y.room_confs[ROOM]["privacy"] = "family"                          # a room with people
    assert via_server(y, monkeypatch, ROOM, op="list") == {"ok": False, "error": "setup answers in the owner's own rooms only"}
    allow = y.spec_for(ROOM).settings["permissions"]["allow"]
    assert SETUP_TOOL not in allow and "mcp__yerk__saved" in allow


def test_the_setup_tool_names_the_own_browser_lists_sites_alone_in_an_owner_room_whose_read_of_the_private_folder_stays_shut(y, monkeypatch):
    """need-2026-12-20-207: a room asked whether the web settings' own-browser list names a site had its look for web.json in the
    private folder refused, rightly, since that folder holds the install's keys. That wall stays: the room's settings still
    open no read of the private folder. The setup tool's op own-browser reads the list for it, in the daemon, and answers the
    names alone (setup.own_browser): no key, no other setting and no value of the file reach the room. A room with people is
    refused it, as every op of the tool."""
    from test_setup import CANARY, LISTED, WEB
    (y.private / "web.json").write_text(json.dumps(WEB))
    got = via_server(y, monkeypatch, ROOM, op="own-browser")
    assert got == {"ok": True, "sites": ["listed.example", "jobs.example"], "lines": [LISTED]}
    assert CANARY not in json.dumps(got) and "front.example.net" not in json.dumps(got) and str(y.private) not in json.dumps(got)
    assert via_server(y, monkeypatch, ROOM, op=" Own-Browser ", name="research")["sites"] == ["listed.example", "jobs.example"]
    y.room_confs[ROOM]["layer"] = "layers/own"         # an owner room on a layer of its own, as the room that met the wall runs
    shutil.copytree(y.private / "rooms", y.private / "layers" / "own" / "rooms")
    spec, web = y.spec_for(ROOM), (y.private / "web.json").resolve()
    opened = [Path(m[1]) for r in spec.settings["permissions"]["allow"] if (m := re.fullmatch(r"Read\(/(/.+?)(?:/\*\*)?\)", r))]
    assert opened and f"Read(/{y.private.resolve() / 'layers' / 'own'}/**)" in spec.settings["permissions"]["allow"]
    assert not [p for p in opened if web.is_relative_to(p)] and not [d for d in spec.add_dirs if web.is_relative_to(Path(d).resolve())]
    (y.private / "web.json").unlink()
    assert via_server(y, monkeypatch, ROOM, op="own-browser") == {"ok": True, "sites": [], "lines": [f"{words.NOTHING} {words.SETUP_OWN_NONE}"]}
    y.room_confs[ROOM]["privacy"] = "family"                          # a room with people
    (y.private / "web.json").write_text(json.dumps(WEB))
    assert via_server(y, monkeypatch, ROOM, op="own-browser") == {"ok": False, "error": words.SETUP_OWNER_ONLY}
