"""C5g-1: a session's words are compared at every post, by the session that made them, on the three roads the earlier builds
left open: the session a tool call is compared as (road 3: the row its token named at the token check, never the room's
process at the read), a notice that names a file the session chose (road 1), and a crash's pending parts posted again after
a restart (road 2: the audience each delivery row keeps). Made-up rooms, people, ids and files throughout; the stand-in owner
makes each unlucky moment on purpose, at the step it names, never by a sleep."""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yerk_ai import ledger as ledger_mod
from yerk_ai import mcp_server, pictures, words
from yerk_ai.config import audience
from yerk_ai.channels.discord import REDELIVERED
from yerk_ai.ledger import Ledger
from test_discord import dc  # noqa: F401  (the Discord adapter on a stand-in client: the module's fixture)
from test_room_races import CANARY, _send_room

SECRET_NAME = "made-up-plan-of-the-owner.txt"      # a file name a session chose: never in a post once the room answers others


class Crash(BaseException):
    """The daemon dying between a delivery's plan and its post: its rows stay pending for the next start."""


def over_the_server(y, token, tool, arguments, between):
    """A tool call as a room's process makes it: POST /mcp with its token through the Guard's token check (Yerkd.check), and
    `between` run once right after that check passes, before the tool reads anything: the unlucky moment, made on purpose."""
    real, ran = y.check(), []

    def check(path, value):
        auth = real(path, value)
        if auth is not None and path.startswith("/mcp") and not ran:
            ran.append(1)
            between()
        return auth
    with TestClient(mcp_server.app(mcp_server.build(y, y.port, y.hook, y.control), check), base_url=f"http://127.0.0.1:{y.port}") as c:
        r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}},
                   headers={"x-yerk-secret": token, "accept": "application/json, text/event-stream"})
    assert ran and r.status_code == 200, (r.status_code, r.text[:300])
    return json.loads(r.json()["result"]["content"][0]["text"])


def _replaced(y, room_):
    """Who her-room answers changes (a person added) and a process made for that is bound in the old one's place."""
    from types import SimpleNamespace as NS

    from test_audience import joined

    def step():
        joined(y, 41)
        now = audience("her-room", y.room_confs["her-room"])
        y.sessions.bind("her-room", "sid-made-for-b", "one", token="tok-made-for-b", audience=now)
        room_.rp = NS(spec=NS(audience=now, token="tok-made-for-b"), session_id="sid-made-for-b")
    return step


def _gone(y, room_):
    """Who her-room answers changes and its process closes: none at the read, as Room._new_audience leaves it for a time."""
    from test_audience import joined

    def step():
        joined(y, 41)
        room_._new_audience()
    return step


def _posted(client):
    from test_discord import ROOM_CH
    return [m.content or "" for m in client.chans[ROOM_CH].sent]


# road 3: compared as the session whose token made the call
def test_t1_a_send_is_compared_as_the_session_whose_token_made_it_never_the_process_that_replaced_it(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    live = room_.rp
    try:
        out = over_the_server(y, live.spec.token, "send", {"room": "her-room", "text": f"a line: {CANARY}"}, _replaced(y, room_))
    finally:
        room_.rp = live
        room_.shutdown()
    assert _posted(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, (out, _posted(client))


def test_t1_the_plain_road_a_send_over_the_tool_server_posts_while_the_room_answers_who_its_session_was_made_for(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    try:
        out = over_the_server(y, room_.rp.spec.token, "send", {"room": "her-room", "text": f"a line: {CANARY}"}, lambda: None)
    finally:
        room_.shutdown()
    assert out["ok"] and _posted(client) == [f"a line: {CANARY}"], out


def test_t2_a_send_with_no_process_at_the_read_is_compared_as_its_session_and_posts_nothing(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    try:
        out = over_the_server(y, room_.rp.spec.token, "send", {"room": "her-room", "text": f"a line: {CANARY}"}, _gone(y, room_))
        assert room_.rp is None
    finally:
        room_.shutdown()
    assert _posted(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, (out, _posted(client))


def test_t2_a_rooms_call_with_no_session_row_is_refused_in_words_and_posts_nothing(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    try:
        sent = asyncio.run(y.tool_send("her-room", f"a line: {CANARY}", "", "her-room"))
        edit = asyncio.run(y.tool_unsend("her-room", ["4321"], f"an edit: {CANARY}"))
        with TestClient(mcp_server.app(mcp_server.build(y, y.port, y.hook, y.control), y.check())) as c:   # a token no row names
            stale = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "send", "arguments": {"room": "her-room", "text": CANARY}}},
                           headers={"x-yerk-secret": "tok-no-row-names", "accept": "application/json, text/event-stream"})
    finally:
        room_.shutdown()
    assert sent == edit == {"ok": False, "error": words.SEND_NO_SESSION} and stale.status_code == 401, (sent, edit)
    assert _posted(client) == []


@pytest.mark.parametrize("form", ["replaced", "no process"])
def test_t3_an_unsend_edit_is_compared_as_the_session_whose_token_made_it(tmp_path, monkeypatch, form):
    from test_discord import ROOM_CH
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    ch, live = client.chans[ROOM_CH], room_.rp
    try:
        asyncio.run(d.send_text("her-room", "a made-up first line of the room's own", key="x3a0made0up0-s1"))   # a send's key
        [m] = ch.sent
        ch.old[m.id] = m
        out = over_the_server(y, live.spec.token, "unsend", {"messages": [str(m.id)], "text": f"an edit: {CANARY}"},
                              _replaced(y, room_) if form == "replaced" else _gone(y, room_))
    finally:
        if form == "replaced":
            room_.rp = live
        room_.shutdown()
    assert [e for e in m.edits if CANARY in e] == [] and out == {"ok": False, "error": words.POST_OTHERS}, (out, m.edits)


# road 1: a notice that names a file the session chose carries the comparison of the post it speaks of
def test_t4_an_outside_file_refused_once_the_room_answers_others_is_said_in_yerks_own_line_naming_no_file(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    (outside := tmp_path / SECRET_NAME).write_text("a made-up file outside every folder of the room\n")
    try:
        joined(y, 41)                                     # who it answers changed; the calling session was made before
        out = over_the_server(y, room_.rp.spec.token, "send", {"room": "her-room", "file": str(outside)}, lambda: None)
    finally:
        room_.shutdown()
    assert not out["ok"] and "outside this room's folders" in out["error"], out
    assert _posted(client) == [f"{words.NOT_DONE} {words.POST_OTHERS}"], _posted(client)


def test_t4_the_plain_road_an_outside_file_refused_names_the_file_to_who_its_session_was_made_for(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    (outside := tmp_path / SECRET_NAME).write_text("a made-up file outside every folder of the room\n")
    try:
        out = over_the_server(y, room_.rp.spec.token, "send", {"room": "her-room", "file": str(outside)}, lambda: None)
    finally:
        room_.shutdown()
    [said] = _posted(client)
    assert not out["ok"] and SECRET_NAME in said and words.file_why("outside") in said, (out, said)


def test_t5_a_files_failure_notice_once_the_room_answers_others_names_no_file(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    (y.state / "rooms" / "her-room" / "work" / SECRET_NAME).write_text("")   # empty: send_file's own check says no
    try:
        joined(y, 41)
        out = over_the_server(y, room_.rp.spec.token, "send", {"room": "her-room", "text": f"a caption: {CANARY}",
                                                               "file": str(y.state / "rooms" / "her-room" / "work" / SECRET_NAME)}, lambda: None)
    finally:
        room_.shutdown()
    assert not out["ok"], out
    assert _posted(client) == [f"{words.NOT_DONE} {words.POST_OTHERS}"], _posted(client)
    [row] = [r for r in y.ledger.deliveries("her-room") if r["key"].endswith("-notice:0")]
    assert row["state"] == "failed" and row["error"] == words.POST_OTHERS


# road 2: the audience a delivery row keeps, compared before each post after a restart
def _crashed(d, post):
    """`post` (a coroutine of the adapter `d`'s, its comparison registered as the room's guard registers it) dies at the
    adapter's step right before its send: what a daemon killed there leaves, its rows pending. `d` is not used after."""
    async def crash(point):
        if point == "before-post":
            raise Crash()
    d._debug_pause = crash
    with pytest.raises(Crash):
        asyncio.run(post)


def _restarted(y, room_, client):
    """The next start's adapter on the same ledger, its catch-up run for her-room's own channel (recover, then redeliver)."""
    from test_discord import HOOK, OWNER, ROOM_CH
    from yerk_ai.channels.discord import DiscordChannel
    again = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=client, state=y.state)
    again.add_room(ROOM_CH, room_)
    y.channels["her-room"] = again
    asyncio.run(again.recover(ROOM_CH, room_))
    return again


def test_t6_pending_text_parts_after_a_restart_with_who_the_room_answers_changed_post_none_each_row_failed(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    made, text = room_.rp.spec.audience, "\n".join(f"a made-up line {i} of the session's own: {CANARY}" for i in range(120))
    try:
        d.post_check("her-room", "x6-s1", room_.fits(made))
        _crashed(d, d.send_text("her-room", text, key="x6-s1"))
        rows = y.ledger.deliveries("her-room", "pending")
        assert len(rows) >= 2, rows
        joined(y, 41)                                     # while the daemon was down
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert [c for c in _posted(client) if CANARY in c] == [], _posted(client)
    assert {(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", "x6-s1")} == {("failed", words.POST_OTHERS)}


def test_t6_the_plain_road_pending_text_parts_after_a_restart_post_once_labelled(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    made = room_.rp.spec.audience
    try:
        d.post_check("her-room", "x6-s2", room_.fits(made))
        _crashed(d, d.send_text("her-room", f"a made-up line: {CANARY}", key="x6-s2"))
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert _posted(client) == [f"{REDELIVERED}\na made-up line: {CANARY}"], _posted(client)


@pytest.mark.parametrize("snapshot", ["kept", "gone"])
def test_t7_a_pending_file_after_a_restart_with_who_the_room_answers_changed_posts_none_of_it_its_notice_included(
        tmp_path, monkeypatch, snapshot):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    (doc := y.state / "rooms" / "her-room" / "work" / SECRET_NAME).write_text("a made-up file\n")
    made = room_.rp.spec.audience
    try:
        d.post_check("her-room", "x7-s1", room_.fits(made))
        _crashed(d, d.send_file("her-room", doc, f"a caption: {CANARY}", key="x7-s1"))
        if snapshot == "gone":
            for snap in (y.state / "rooms" / "her-room" / "outbox").glob(f"*-x7-s1-{SECRET_NAME}"):
                snap.unlink()
        joined(y, 41)
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    from test_discord import ROOM_CH
    assert client.chans[ROOM_CH].sent == [], _posted(client)       # neither the file, its caption nor a notice naming it
    [row] = y.ledger.deliveries_of("her-room", "x7-s1")
    assert row["state"] == "failed" and row["error"] == words.POST_OTHERS, row


def test_t7_a_pending_files_notice_after_a_restart_is_compared_as_its_row_right_before_its_send(tmp_path, monkeypatch):
    """1c: the comparison holds when the file is found gone, then the owner adds a person at the notice's own step right before
    its send: the notice that names the file is not posted; Yerk's own line is, naming nothing of the session's."""
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    (doc := y.state / "rooms" / "her-room" / "work" / SECRET_NAME).write_text("a made-up file\n")
    made = room_.rp.spec.audience
    try:
        d.post_check("her-room", "x7-s2", room_.fits(made))
        _crashed(d, d.send_file("her-room", doc, "", key="x7-s2"))
        for snap in (y.state / "rooms" / "her-room" / "outbox").glob(f"*-x7-s2-{SECRET_NAME}"):
            snap.unlink()
        from test_discord import HOOK, OWNER, ROOM_CH
        from yerk_ai.channels.discord import DiscordChannel
        again = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=client, state=y.state)
        again.add_room(ROOM_CH, room_)
        seen = []

        async def pause(point):
            if point == "before-post" and not seen:
                seen.append(1)
                joined(y, 41)
        again._debug_pause = pause
        asyncio.run(again.recover(ROOM_CH, room_))
    finally:
        room_.shutdown()
    assert seen and _posted(client) == [f"{words.NOT_DONE} {words.POST_OTHERS}"], _posted(client)


def test_t7_a_pending_file_is_compared_again_right_before_its_send_after_a_restart(tmp_path, monkeypatch):
    """The comparison holds at the start's catch-up, then the owner adds a person at the file's own step right before its
    send: none of it is posted, its row failed POST_OTHERS."""
    from test_audience import joined
    from test_discord import HOOK, OWNER, ROOM_CH
    from yerk_ai.channels.discord import DiscordChannel
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    (doc := y.state / "rooms" / "her-room" / "work" / SECRET_NAME).write_text("a made-up file\n")
    try:
        d.post_check("her-room", "x7-s3", room_.fits(room_.rp.spec.audience))
        _crashed(d, d.send_file("her-room", doc, f"a caption: {CANARY}", key="x7-s3"))
        again, seen = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=client, state=y.state), []
        again.add_room(ROOM_CH, room_)

        async def pause(point):
            if point == "before-post" and not seen:
                seen.append(1)
                joined(y, 41)
        again._debug_pause = pause
        asyncio.run(again.recover(ROOM_CH, room_))
    finally:
        room_.shutdown()
    assert seen and client.chans[ROOM_CH].sent == [], _posted(client)
    [row] = y.ledger.deliveries_of("her-room", "x7-s3")
    assert row["state"] == "failed" and row["error"] == words.POST_OTHERS, row


def test_t8_a_row_from_before_the_column_posts_in_an_owners_room_and_never_in_a_room_that_answers_people(dc):  # noqa: F811
    from test_discord import PERSON, ROOM_CH, run
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    d.ledger.delivery_plan("t8a:0", "test-room", "reply", f"an old row's words: {CANARY}", "")   # no audience: before it
    run(d.recover(ROOM_CH, room))                         # the stand-in room answers the owner alone
    assert [m.content for m in ch.sent] == [f"{REDELIVERED}\nan old row's words: {CANARY}"]
    room.conf = {"privacy": "family", "people": [PERSON]}   # a room that answers people now
    d.ledger.delivery_plan("t8b:0", "test-room", "reply", f"another old row's words: {CANARY}", "")
    run(d.recover(ROOM_CH, room))
    assert len(ch.sent) == 1, [m.content for m in ch.sent]
    [row] = d.ledger.deliveries_of("test-room", "t8b")
    assert row["state"] == "failed" and row["error"] == words.POST_OTHERS, row


def test_t9_a_ledger_from_before_the_column_migrates_itself_the_column_there_its_old_rows_empty(tmp_path):
    path = tmp_path / "ledger.db"
    db = sqlite3.connect(path)
    db.executescript(ledger_mod.SCHEMA)                   # the shape before the column, at the version the code stands at
    db.execute("INSERT INTO deliveries (key, room, kind, body, state, created) VALUES ('t9:0', 'example-room', 'reply', "
               "'a made-up old part', 'pending', 1.0)")
    db.execute(f"PRAGMA user_version = {ledger_mod.MIGRATIONS[-1][0]}")
    db.commit()
    db.close()
    led = Ledger(path)                                    # nothing refused: the column added at the open
    try:
        have = {r[1] for r in led.db.execute("PRAGMA table_info(deliveries)")}
        [row] = led.deliveries("example-room")
        assert "audience" in have and row["audience"] is None and row["body"] == "a made-up old part", row
        assert led.version() == ledger_mod.MIGRATIONS[-1][0]
    finally:
        led.close()


# W3: a backfill chain begun in an owner's room outlives a restart; its next batch's end reaches the room as rooms.toml
# reads it then, so each sidecar is made private through the room's held folder at its own name, never through a link
def test_t10_a_link_at_a_pictures_sidecar_name_is_never_followed_when_its_batch_ends(tmp_path):
    from test_pictures import Rec, Units, daemon, picture
    y = daemon(tmp_path, "example-room", "her-room")
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id"}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    ops = Rec()
    y.add_room("ops-room", ops)
    y.workers.launcher = Units()
    pic = picture(tmp_path, "example-room", "m-00", at=1_760_000_000.0)
    r = asyncio.run(y.control({"pictures": {"room": "example-room"}}))
    (owners := tmp_path / "owners-own-notes.txt").write_text("a made-up file of the owner's\n")
    owners.chmod(0o644)
    os.symlink(owners, pictures.sidecar(pic))             # a shell's link at the sidecar's own name
    d = Path(r["staging"])
    (d / "TASKS.md").write_text((d / "TASKS.md").read_text().replace("- [ ]", "- [x]"))
    (d / "REPORT.md").write_text("0 filed\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert owners.stat().st_mode & 0o777 == 0o644 and pictures.sidecar(pic).is_symlink()
    assert ops.lines == ["pictures backfill example-room: batch 1 of 1 finished clean, 0 of 1 filed; done"], ops.lines
