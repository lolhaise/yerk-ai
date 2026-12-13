"""Checks that a person's room takes its person's words from a website that posts them into the room's channel through a
webhook, set up from an owner's room with no settings edit and no restart (the `people` tool's `site`, and its `room`).
The case behind it (need-2026-12-12-186): an owner room made a person's room for someone who chats on a website, and the
site's webhook on that room's channel got no turn: Yerk answered a webhook only when yerkd.toml's test_senders named it,
read once at the start and answered as the owner; the people tool refused a webhook, and no room writes yerkd.toml or
restarts Yerk. Now the owner's own words in an owner room's turn have the person's room answer that webhook as its person,
never as the owner, from its next message on and at every start after, kept in the daemon's override (yerkd.toml and
rooms.toml never written). Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace as NS

import discord
import pytest
from test_discord import BOT, HOOK, OTHER_CH, OWNER, ROOM_CH, Client, Msg, run
from test_people import LISTED, NEWCOMER, OTHER_BOT, install

import yerk_ai.channels.discord as dmod
from yerk_ai import mcp_server, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import override, people
from yerk_ai.daemon import Yerkd
from yerk_ai.lifted.loopguard import LoopGuard
from yerk_ai.room import Inbound

SITE, OTHER_SITE = 61, 62                          # the site's webhook on her-room's channel, and a second one there
ASK = "please let the help desk page reach her room"
LINK = "https://discord.com/channels/1/{ch}/{mid}"
FAKE = Path(__file__).with_name("fake_claude.py")


def start(tmp_path, **kw):
    """her-room, a person's room on ROOM_CH answering LISTED, and example-room, an owner's room on OTHER_CH, on one adapter
    as run_discord adds them (her-room's sites as the start joins them, sites_on); every turn kept, never run; every line
    the adapter files kept as (room, message id, role)."""
    priv, state = install(tmp_path, **kw)
    y, client, filed = Yerkd(priv, state), Client(), []
    dc = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=client, state=state, guard=LoopGuard(max_events=3),
                        assistants=frozenset({OTHER_BOT}), capture=lambda room, mid, role, *a, **k: filed.append((room, mid, role)))
    her, own = y.add_room("her-room", dc), y.add_room("example-room", dc)
    dc.add_room(ROOM_CH, her, None, people("her-room", y.room_confs["her-room"]), y.sites_on("her-room"))
    dc.add_room(OTHER_CH, own)
    taken: dict[str, list[Inbound]] = {"her-room": [], "example-room": []}
    her.submit = lambda m: taken["her-room"].append(m) or "started"
    own.submit = lambda m: taken["example-room"].append(m) or "started"
    ch = client.chans[ROOM_CH]
    ch.old = {801: Msg(ch, 801, "hello from the help desk page", webhook_id=SITE, name="help-desk"),
              802: Msg(ch, 802, "a line of her own", author=LISTED, name="listed"),
              803: Msg(ch, 803, "a test sender's line", webhook_id=HOOK),
              804: Msg(ch, 804, "Yerk's own line", author=BOT), 805: Msg(ch, 805, "another assistant's line", author=OTHER_BOT),
              806: Msg(ch, 806, "a second page's line", webhook_id=OTHER_SITE, name="second-page")}
    return y, dc, ch, own, taken, filed


def asked(room, text=ASK, sender="owner"):
    room.busy, room.inflight = True, [Inbound("m-9", sender, text)]


def tool(y, op="", person="", said=ASK, room="her-room", caller="example-room"):
    return asyncio.run(y.tool_people(caller, op, person, said, room))


def there(line, **kw):
    """A people line as an owner's room reads it of her-room."""
    return words.in_room(line, "her-room").format(**kw)


def tomls(tmp_path):
    return {p.name: p.read_bytes() for p in (tmp_path / "private").glob("*.toml")}


def test_the_wall_an_owner_s_room_has_a_person_s_room_answer_its_site_s_webhook_as_its_person_with_no_restart(tmp_path):
    """The wall: the site's webhook on her-room's channel gets no turn (filed as a webhook's), test_senders being the one
    list of webhooks answered. The owner's own words in example-room's turn add it by the link of the message it sent there,
    and on the same adapter, with no restart, its next message is her-room's person's turn; rooms.toml, yerkd.toml and the
    test senders as they were, her-room's people too (no one more reads it), the override holding the webhook."""
    y, dc, ch, own, taken, filed = start(tmp_path)
    before = tomls(tmp_path)
    run(dc.on_message(Msg(ch, 900, "is anyone there?", webhook_id=SITE, name="help-desk")))
    assert taken["her-room"] == [] and dc.sender_of(ch.old[801]) is None and ("her-room", "900", "webhook") in filed
    asked(own)
    assert tool(y, "site", LINK.format(ch=ROOM_CH, mid=801)) == {"ok": True, "line": there(words.SITE_ADDED, who="@help-desk")}
    run(dc.on_message(Msg(ch, 901, "can you look at my form?", webhook_id=SITE, name="help-desk")))
    assert [(m.id, m.sender, m.text) for m in taken["her-room"]] == [("901", "person", "can you look at my form?")]
    assert ("her-room", "901", "person") in filed and taken["example-room"] == []
    assert tomls(tmp_path) == before and dc.test_senders == {HOOK} and dc.sites[ROOM_CH] == frozenset({SITE})
    kept = override(tmp_path / "state", "her-room")["sites"]
    assert [(s["id"], s["name"], s["by"]) for s in kept] == [(str(SITE), "help-desk", "example-room m:m-9")]
    assert people("her-room", y.room_confs["her-room"]) == frozenset({LISTED}) and "people" not in override(tmp_path / "state", "her-room")
    assert tool(y, "site", "801")["line"] == there(words.SITE_ALREADY, who="@help-desk")     # by its id, in her-room's channel
    assert tool(y)["line"] == there(words.PEOPLE_NOW, also=words.SITE_ONE.format(who="@help-desk", day=kept[0]["day"]) +
                                    words.PEOPLE_LISTED.format(n=1))


def test_a_site_s_words_are_its_person_s_never_the_owner_s_and_a_burst_waits_on_the_loop_guard(tmp_path):
    """Its message reaches the room as a person's (never "owner" or "test-webhook"), so the room reads it as an ask to act
    on, never the owner's order; machine-sent, it passes the webhook loop guard as the test sender's do (the fourth in the
    window waits); the same webhook in the owner's room's channel is answered there by no one."""
    y, dc, ch, own, taken, _ = start(tmp_path)
    asked(own)
    assert tool(y, "site", LINK.format(ch=ROOM_CH, mid=801))["ok"]
    for i in range(4):
        run(dc.on_message(Msg(ch, 910 + i, f"line {i}", webhook_id=SITE, name="help-desk")))
    run(dc.on_message(Msg(ch, 920, "and one of my own", author=LISTED, name="listed")))
    assert [(m.id, m.sender) for m in taken["her-room"]] == [("910", "person"), ("911", "person"), ("912", "person"), ("920", "person")]
    elsewhere = Msg(dc.client.chans[OTHER_CH], 930, "posted where it never answers", webhook_id=SITE, name="help-desk")
    assert dc.sender_of(elsewhere) is None and dc.sender_of(Msg(ch, 931, "", webhook_id=SITE, author=BOT)) is None


def test_a_restart_answers_the_site_still_and_a_drop_on_the_owner_s_word_ends_it_at_once(tmp_path):
    """The next start joins the override's webhook to her-room's own channel before the adapter takes a message; `drop` by
    the webhook's name or id ends it on the adapter at once, and the start after that joins none."""
    y, dc, ch, own, _, _ = start(tmp_path)
    asked(own)
    assert tool(y, "site", LINK.format(ch=ROOM_CH, mid=801))["ok"]
    y2, dc2, ch2, own2, taken, _ = start(tmp_path)
    assert dc2.sites[ROOM_CH] == frozenset({SITE}) and y2.sites_on("her-room") == frozenset({SITE})
    run(dc2.on_message(Msg(ch2, 940, "back on the page", webhook_id=SITE, name="help-desk")))
    assert [m.sender for m in taken["her-room"]] == ["person"]
    asked(own2, "stop the help desk page reaching her room")
    assert tool(y2, "drop", "@Help-Desk", "stop the help desk page") == {"ok": True, "line": there(words.SITE_DROPPED, who="@help-desk")}
    run(dc2.on_message(Msg(ch2, 941, "still there?", webhook_id=SITE, name="help-desk")))
    assert len(taken["her-room"]) == 1 and dc2.sites[ROOM_CH] == frozenset() and override(tmp_path / "state", "her-room")["sites"] == []
    assert start(tmp_path)[1].sites[ROOM_CH] == frozenset()
    assert tool(y2, "drop", str(SITE), "stop the help desk page")["line"] == there(words.PEOPLE_NO_ONE, given=str(SITE), who=words.PEOPLE_NONE)


def test_yerkd_s_own_start_wires_the_sites_its_override_keeps(tmp_path, monkeypatch):
    """run_discord itself, from rooms.toml and the state folder: her-room's own channel answers the kept webhook, and that
    channel alone."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    priv, state = install(tmp_path)
    (priv / "discord.token").write_text("not-a-token\n")
    (priv / "yerkd.toml").write_text(f'[discord]\ntoken_file = "discord.token"\nowner = {OWNER}\n')
    (state / "rooms" / "her-room").mkdir(parents=True)
    (state / "rooms" / "her-room" / "override.json").write_text(f'{{"sites": [{{"id": "{SITE}", "name": "help-desk"}}]}}')
    d = Yerkd(priv, state, only_account=Account("one", tmp_path / "cfg1"))

    async def at_once(*a, **kw):
        return None
    monkeypatch.setattr(dmod.discord, "Client", lambda **kw: Client())
    monkeypatch.setattr(DiscordChannel, "start", at_once)
    for name in ("serve_http", "reap", "keep_meters"):
        monkeypatch.setattr(d, name, at_once)
    monkeypatch.setattr(d.beat, "tick", at_once)
    monkeypatch.setattr(d.workers, "begin", lambda loop: None)
    asyncio.run(d.run_discord())
    assert d.link.sites == {ROOM_CH: frozenset({SITE})} and d.link.names == {"her-room": ROOM_CH}


def test_only_the_owner_s_own_words_in_an_owner_s_room_change_another_room(tmp_path):
    """A person's room naming another room, or the owner's own words there, changes nothing elsewhere; an owner's room naming
    no room is told so; a person's words, words of no message of this turn or a scrap under three add no site."""
    y, dc, ch, own, _, _ = start(tmp_path)
    asked(y.rooms["her-room"])
    assert tool(y, "site", "801", room="example-room", caller="her-room") == {"ok": False, "line": words.PEOPLE_ELSEWHERE}
    assert tool(y, room="example-room", caller="her-room") == {"ok": False, "line": words.PEOPLE_ELSEWHERE}
    asked(own)
    assert tool(y, "site", "801", room="no-such-room") == {"ok": False, "line": words.PEOPLE_NO_ROOM.format(room="no-such-room")}
    asked(own, "let the help desk page reach her room", sender="person")
    assert tool(y, "site", "801", "let the help desk page") == {"ok": False, "line": words.PEOPLE_NOT_SAID}
    asked(own)
    for said in ("reach her room, I said", "reach", ""):
        assert tool(y, "site", "801", said) == {"ok": False, "line": words.PEOPLE_NOT_SAID}
    assert "sites" not in override(tmp_path / "state", "her-room") and dc.sender_of(ch.old[801]) is None


def test_a_site_is_named_only_by_a_message_its_webhook_sent_in_that_room_s_own_channel(tmp_path, monkeypatch):
    """A person's message, Yerk's own, another assistant's or a test sender's (yerkd.toml answers that one as the owner) is
    no site's; a link to another channel, a message gone or a name in place of a message says so in words; nothing kept."""
    y, dc, ch, own, _, _ = start(tmp_path)
    asked(own)
    for mid in ("802", "804", "805"):
        assert tool(y, "site", mid) == {"ok": False, "line": words.SITE_NOT_WEBHOOK}, mid
    assert tool(y, "site", "803") == {"ok": False, "line": words.SITE_TEST_SENDER}
    assert tool(y, "site", LINK.format(ch=OTHER_CH, mid=801)) == {"ok": False, "line": there(words.SITE_NOT_THERE)}
    assert tool(y, "site", "help-desk") == {"ok": False, "line": there(words.SITE_NOT_MESSAGE, given="help-desk")}

    async def gone(mid):
        raise discord.NotFound(NS(status=404, reason="Not Found"), {"code": 10008, "message": "Unknown Message"})
    monkeypatch.setattr(ch, "fetch_message", gone)
    assert tool(y, "site", "801") == {"ok": False, "line": words.WATCH_NO_MESSAGE}
    assert "sites" not in override(tmp_path / "state", "her-room")


@pytest.mark.parametrize("kw, line", [({"privacy": "owner", "listed": 0}, words.PEOPLE_OWNER_ROOM),
                                      ({"tools": '["Read", "Bash"]', "listed": 0}, words.PEOPLE_SHELL),
                                      ({"listed": 0}, words.SITE_NO_PERSON)])
def test_a_site_is_answered_only_in_a_room_that_answers_a_person(tmp_path, kw, line):
    """Where rooms.toml's `people` is refused (an owner room reads the owner's whole memory; a shell reads past the classes),
    or the room answers no person for the site to speak as, the ask is refused in those terms, said of that room."""
    y, dc, ch, own, _, _ = start(tmp_path, **kw)
    asked(own)
    assert tool(y, "site", "801") == {"ok": False, "line": there(line)}
    assert "sites" not in override(tmp_path / "state", "her-room")


def test_a_start_joins_no_site_where_the_room_now_answers_no_person_and_the_file_keeps_it(tmp_path, caplog):
    """The person added by asking dropped, so her-room answers no one: its site stops at once with them; a room since made
    an owner room in rooms.toml starts with none, says so in the log, and keeps the file for the owner's next word."""
    y, dc, ch, own, taken, _ = start(tmp_path, listed=0)
    asked(y.rooms["her-room"])
    ch.old[501] = Msg(ch, 501, "may I write here?", author=NEWCOMER, name="newcomer")
    assert asyncio.run(y.tool_people("her-room", "add", "501", ASK))["ok"]
    asked(own)
    assert tool(y, "site", "806")["line"] == there(words.SITE_ADDED, who="@second-page")
    asked(y.rooms["her-room"], "stop answering the newcomer here")
    assert asyncio.run(y.tool_people("her-room", "drop", "@newcomer", "stop answering the newcomer"))["ok"]
    run(dc.on_message(Msg(ch, 950, "anyone?", webhook_id=OTHER_SITE, name="second-page")))
    assert taken["her-room"] == [] and dc.sites[ROOM_CH] == frozenset()
    toml = tmp_path / "private" / "rooms.toml"
    toml.write_text(toml.read_text().replace('privacy = "family"\npeople = []', 'privacy = "owner"\npeople = []'))
    caplog.set_level(logging.WARNING)
    y2 = Yerkd(tmp_path / "private", tmp_path / "state")
    assert y2.sites_on("her-room") == frozenset() and "answers none of the 1 sites' webhooks the owner added" in caplog.text
    assert [s["id"] for s in override(tmp_path / "state", "her-room")["sites"]] == [str(OTHER_SITE)]


def test_the_people_entry_takes_room_and_its_words_name_the_site(tmp_path):
    """mcp__yerk__people's entry takes op, person, said and room, and says `site`; a room's own call needs no `room`."""
    y, dc, ch, own, _, _ = start(tmp_path)
    entry = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}["people"]
    assert list(entry.inputSchema["properties"]) == ["op", "person", "said", "room"] and "`site`" in (entry.description or "")
    her = y.rooms["her-room"]
    asked(her, "let the help desk page reach this room")
    assert asyncio.run(y.tool_people("her-room", "site", "801", "let the help desk page"))["line"] == words.SITE_ADDED.format(who="@help-desk")
    assert words.in_room(words.PEOPLE_NOW, "her-room") == "answered in her-room: the owner{also}"
