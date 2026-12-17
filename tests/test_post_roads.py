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


# C5g-1b F1: a gate's line in the room (a hold's, a failed delete's) is compared as the session whose hook call it is, right
# before its send; a hold whose line was withheld is closed, so the owner's word releases only a hold that was shown
PLAN = "the owner plan"                             # the call's own words, the start of what CANARY's line holds
SHOWN = "a made-up line of the owner"               # CANARY up to its apostrophe, which the shell's quoting keeps apart


def _gh(sid, body=f"{PLAN}: {CANARY}", n=12, cwd=None, tid=""):
    """A PreToolUse of a call the approval gate holds, as her-room's session makes it."""
    return {"session_id": sid, "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd), "tool_use_id": tid,
            "tool_input": {"command": f'gh issue comment {n} --body "{body}"', "description": "a made-up comment"}}


def _hooked(y, payload, auth=None):
    """One hook call as the route hands it (`auth`, the token check's), every gate line it posts awaited (Yerkd.later)."""
    async def go():
        out = await y.hook(payload, auth)
        while y.later:
            await asyncio.gather(*list(y.later))
        return out
    return asyncio.run(go())


def _work(y):
    return y.state / "rooms" / "her-room" / "work"


def _owners_send_room(tmp_path, monkeypatch):
    """_send_room with her-room answering the owner alone (privacy owner, no people; install keeps the first folder it makes),
    its session made for that."""
    from test_people import install
    install(tmp_path, privacy="owner", listed="")
    out = _send_room(tmp_path, monkeypatch)
    from yerk_ai.config import OWNER_AUDIENCE
    assert audience("her-room", out[0].room_confs["her-room"]) == OWNER_AUDIENCE == out[1].rp.spec.audience
    return out


def test_f1_a_held_calls_words_are_not_posted_once_the_room_answers_a_person(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid, token = room_.rp.session_id, room_.rp.spec.token
    try:
        joined(y, 41)                                      # inside the session's run: the room answers a person now
        out = _hooked(y, _gh(sid, cwd=_work(y)))
        held = list(_posted(client))
        sent = over_the_server(y, token, "send", {"room": "her-room", "text": f"a line: {CANARY}"}, lambda: None)
    finally:
        room_.shutdown()
    assert not any(SHOWN in p or PLAN in p or "gh issue" in p for p in held), held
    assert held == [f"{words.WORKING} {words.HELD_OTHERS}"], held
    assert sent == {"ok": False, "error": words.POST_OTHERS}
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny", out
    assert y.ledger.holds_open("her-room", 0) == []        # the withheld hold is closed: no word releases it


@pytest.mark.parametrize("case", ["changed", "the payload names no row"])
def test_f1_over_the_hook_route_the_hold_is_compared_as_the_session_whose_token_made_the_call(tmp_path, monkeypatch, case):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid, token = room_.rp.session_id, room_.rp.spec.token
    try:
        if case == "changed":
            auth = y.check()("/hook", token)
            joined(y, 41)                                  # after the token check, before the line's send
        else:                                              # a session made for who the room answers now (a person in it)
            joined(y, 41)
            y.sessions.bind("her-room", "sid-made-for-b", "one", token="tok-made-for-b",
                            audience=audience("her-room", y.room_confs["her-room"]))
            auth, sid = y.check()("/hook", "tok-made-for-b"), "sid-no-row-has"
        assert auth and auth["kind"] == "room", auth
        _hooked(y, _gh(sid, cwd=_work(y)), auth)
    finally:
        room_.shutdown()
    held = _posted(client)
    if case == "changed":
        assert not any(SHOWN in p or PLAN in p or "gh issue" in p for p in held), held
        assert held == [f"{words.WORKING} {words.HELD_OTHERS}"], held
    else:
        assert len(held) == 1 and held[0].startswith(f"{words.WORKING} held:") and SHOWN in held[0], held


def test_f1_the_plain_road_a_hold_line_shows_the_call_where_the_room_answers_who_its_session_was_made_for(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid, token = room_.rp.session_id, room_.rp.spec.token
    try:
        out = _hooked(y, _gh(sid, cwd=_work(y)), y.check()("/hook", token))
    finally:
        room_.shutdown()
    held = _posted(client)
    assert len(held) == 1 and held[0].startswith(f"{words.WORKING} held:") and SHOWN in held[0], held
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny" and len(y.ledger.holds_open("her-room", 0)) == 1


def test_f1_a_held_calls_file_is_not_sent_once_the_room_answers_a_person(tmp_path, monkeypatch):
    from test_audience import joined
    from test_discord import ROOM_CH
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    long = " ".join([f"{PLAN} part {i}" for i in range(140)])
    assert len(long) > 1500
    try:
        joined(y, 41)
        _hooked(y, _gh(sid, body=long, cwd=_work(y)))
    finally:
        room_.shutdown()
    sent = client.chans[ROOM_CH].sent
    assert [m.file.filename for m in sent if m.file is not None] == [], [m.content[:60] for m in sent]
    assert not any(PLAN in (m.content or "") for m in sent) and _posted(client) == [f"{words.WORKING} {words.HELD_OTHERS}"]
    [row] = [r for r in y.ledger.deliveries("her-room") if r["kind"] == "file"]
    assert row["state"] == "failed" and row["error"] == words.POST_OTHERS, row


def test_f1_a_failed_deletes_line_names_no_file_once_the_room_answers_a_person(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    (_work(y) / SECRET_NAME).write_text("a made-up file\n")
    pre = {"session_id": sid, "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(_work(y)), "tool_use_id": "tu-f1-5",
           "tool_input": {"command": f"rm {SECRET_NAME}", "description": "a made-up delete"}}
    try:
        out = _hooked(y, pre)
        assert "updatedInput" in out["hookSpecificOutput"] and _posted(client) == [], (out, _posted(client))
        joined(y, 41)                                      # before the trash's failure comes back
        _hooked(y, {**pre, "hook_event_name": "PostToolUseFailure", "error": "Exit code 1\nmv: cannot move: Permission denied"})
    finally:
        room_.shutdown()
    assert _posted(client) == [f"{words.NOT_DONE} {words.POST_OTHERS}"], _posted(client)


@pytest.mark.parametrize("who", ["person", "owner"])
def test_f1_a_hook_from_a_session_no_row_has_is_compared_as_unknown(tmp_path, monkeypatch, who):
    from test_audience import joined
    y, room_, d, client, _, _, _ = (_send_room if who == "person" else _owners_send_room)(tmp_path, monkeypatch)
    try:
        if who == "person":
            joined(y, 41)
        _hooked(y, _gh("sid-no-row-has", cwd=_work(y)))  # no token: the room by its cwd, no row for its session
    finally:
        room_.shutdown()
    held = _posted(client)
    if who == "person":
        assert not any(SHOWN in p or PLAN in p or "gh issue" in p for p in held), held
        assert held == [f"{words.WORKING} {words.HELD_OTHERS}"], held
    else:
        assert len(held) == 1 and held[0].startswith(f"{words.WORKING} held:") and SHOWN in held[0], held


def test_f1_a_withheld_hold_is_closed_and_the_owners_word_approves_only_a_hold_that_was_shown(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    first, second = _gh(sid, body=f"{PLAN} one", n=12, cwd=_work(y)), _gh(sid, body=f"{PLAN} two", n=13, cwd=_work(y))
    try:
        _hooked(y, first)                                  # shown: the room answers who the session was made for
        joined(y, 41)
        _hooked(y, second)                                 # withheld: its line is HELD_OTHERS
        held = _posted(client)
        rows = y.ledger._select("SELECT * FROM approvals WHERE room = ?", ("her-room",))      # both holds, before the word
        got = y.ledger.approve("her-room", "owner", y.gates.window_s)
        again = y.ledger.approve("her-room", "owner", y.gates.window_s)
        out = _hooked(y, second)                           # the withheld call made again: held again, never released
    finally:
        room_.shutdown()
    one, two = sorted(r["id"] for r in rows)
    assert got is not None and got["id"] == one, ("the word took", got and got["id"], "the holds", one, two, "shown", held)
    assert again is None
    assert len(held) == 2 and PLAN in held[0] and held[1] == f"{words.WORKING} {words.HELD_OTHERS}", held
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny", out
    assert [r["decision"] for r in y.ledger._select("SELECT * FROM gates WHERE gate = 'approval' ORDER BY id", ())] == ["hold"] * 3
    assert y.ledger.approval(two)["approved_by"] == "withheld"


MAIN_APPROVE = ("SELECT * FROM approvals WHERE room = ? AND approved IS NULL AND held > ? AND held <= ? AND rule != 'text-thread' "
                "ORDER BY id DESC LIMIT 1")      # main's own reads of a hold (ledger.approve, holds_open, release) at 2430aa66
MAIN_OPEN = "SELECT * FROM approvals WHERE room = ? AND approved IS NULL AND held > ? ORDER BY id"
MAIN_RELEASE = ("SELECT * FROM approvals WHERE room = ? AND rule = ? AND call = ? AND cwd = ? AND approved > ? "
                "AND released IS NULL ORDER BY id DESC LIMIT 1")


def test_f1_a_ledger_from_before_the_close_keeps_its_holds_approvable(tmp_path):
    """Main's ledger, its hold made as main's hold_add makes it, opened by this code: no column is added (the close is the
    `approved` and `approved_by` main already has), and the hold made before stays approvable, then released once."""
    import time
    path = tmp_path / "ledger.db"
    db = sqlite3.connect(path)
    db.executescript(ledger_mod.SCHEMA)
    db.execute("INSERT INTO approvals (room, rule, what, held, gate_id, call, cwd) VALUES "
               "('example-room', 'gh-write', 'a made-up comment', ?, 1, 'gh issue comment 3', '/w')", (time.time() - 5,))
    db.execute(f"PRAGMA user_version = {ledger_mod.MIGRATIONS[-1][0]}")
    db.commit()
    db.close()
    led = Ledger(path)
    try:
        got = led.approve("example-room", "owner", 600)
        assert got is not None and got["call"] == "gh issue comment 3"
        assert led.release("example-room", "gh-write", "gh issue comment 3", "/w", 600) is not None
    finally:
        led.close()


def test_f1_a_closed_hold_read_by_mains_code_is_never_approved_listed_or_released(tmp_path):
    """This code's ledger with a withheld hold, read as main reads a hold (its three SELECTs, as they stand at 2430aa66): main
    lists it as no open hold, a word said after the close approves none (the older shown hold, when there is one), and the
    call made again is never released."""
    import time
    led = Ledger(tmp_path / "ledger.db")
    try:
        shown = led.hold_add("example-room", "gh-write", "a made-up comment", 1, "gh issue comment 3", "/w")
        closed = led.hold_add("example-room", "gh-write", "a made-up comment", 2, "gh issue comment 4", "/w")
        led.hold_withheld(closed)
    finally:
        led.close()
    db = sqlite3.connect(tmp_path / "ledger.db")
    db.row_factory = sqlite3.Row
    now = time.time() + 1
    assert [r["id"] for r in db.execute(MAIN_OPEN, ("example-room", 0))] == [shown]
    assert [r["id"] for r in db.execute(MAIN_APPROVE, ("example-room", now - 600, now))] == [shown]
    db.execute("UPDATE approvals SET approved = ?, approved_by = 'owner' WHERE id = ?", (now, shown))   # main's word takes it
    assert [r["id"] for r in db.execute(MAIN_APPROVE, ("example-room", now - 600, now))] == []
    assert [r["id"] for r in db.execute(MAIN_RELEASE, ("example-room", "gh-write", "gh issue comment 4", "/w", now - 600))] == []
    assert [r["id"] for r in db.execute(MAIN_RELEASE, ("example-room", "gh-write", "gh issue comment 3", "/w", now - 600))] == [shown]
    db.close()


def test_f1_a_restart_refusals_line_names_no_link_the_session_chose_once_the_room_answers_a_person(tmp_path, monkeypatch):
    """The one other line a PreToolUse gate posts: the restart refusal's names the file written (restart_hit), and a link the
    session made to a start-up file is named by the link's own name, a word the session chose; compared as the hold's line is."""
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    link = _work(y) / "a-made-up-plan-link.toml"
    os.symlink(y.private / "yerkd.toml", link)
    monkeypatch.setattr(y, "rebuild_running", lambda: True)          # a restart is refused now, in words
    try:
        joined(y, 41)
        out = _hooked(y, {"session_id": room_.rp.session_id, "hook_event_name": "PreToolUse", "tool_name": "Write",
                          "cwd": str(_work(y)), "tool_input": {"file_path": str(link), "content": "x = 1\n"}})
    finally:
        room_.shutdown()
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny", out
    assert not any("a-made-up-plan-link" in p for p in _posted(client)), _posted(client)
    assert _posted(client) == [f"{words.NOT_DONE} {words.POST_OTHERS}"], _posted(client)


# C5g-1b part two fix 1: a gate's held file goes out with its own hold, and a hold opens to the word only once its line and
# its file were shown; a file withheld after its line closes the hold and says so in Yerk's own line
@pytest.mark.parametrize("order", ["b_gate_first", "a_gate_first"])
def test_f1_each_held_call_posts_its_own_held_file_whatever_order_their_gates_run_in(tmp_path, monkeypatch, order):
    """Session A's call (its token checked while its row was the room's) and session B's (made for who the room answers
    after a person was added), each held with a text too long to show, their gates' threads overlapping in either order,
    forced by events, never a sleep: each hold line is followed by its own call's file, so B's line shows B's text and
    none of A's words goes out."""
    import threading
    from test_audience import joined
    from test_discord import ROOM_CH
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid, token = room_.rp.session_id, room_.rp.spec.token
    a_text = " ".join(f"{PLAN} of session A part {i}: {CANARY}" for i in range(60))
    b_text = " ".join(f"words of session B part {i}" for i in range(80))
    assert len(a_text) > 1500 and len(b_text) > 1500 and PLAN not in b_text and SHOWN not in b_text
    first_sid = "sid-made-for-b" if order == "b_gate_first" else sid
    first_ran, second_ran, handed = threading.Event(), threading.Event(), threading.Event()
    real_pre, real_told = y.pre_tool, y.notify_later

    def pre(name, room, sid_, payload, *looked):          # `looked`: the ask's look, read before it on the loop
        if sid_ == first_sid:
            out = real_pre(name, room, sid_, payload, *looked)      # the first gate writes its file
            first_ran.set()
            second_ran.wait(10)                            # and goes on only once the second gate wrote its own
            return out
        first_ran.wait(10)
        out = real_pre(name, room, sid_, payload, *looked)          # the second gate writes its file
        second_ran.set()
        handed.wait(10)                                    # and returns only once the first hook handed its line on
        return out

    def told(*a, **kw):
        real_told(*a, **kw)
        handed.set()
    monkeypatch.setattr(y, "pre_tool", pre)
    monkeypatch.setattr(y, "notify_later", told)
    try:
        auth_a = y.check()("/hook", token)                 # A's token checked while its row is the room's
        joined(y, 41)
        y.sessions.bind("her-room", "sid-made-for-b", "one", token="tok-made-for-b",
                        audience=audience("her-room", y.room_confs["her-room"]))
        auth_b = y.check()("/hook", "tok-made-for-b")

        async def go():
            await asyncio.gather(y.hook(_gh("sid-made-for-b", body=b_text, n=13, cwd=_work(y), tid="tu-13"), auth_b),
                                 y.hook(_gh(sid, body=a_text, n=12, cwd=_work(y), tid="tu-12"), auth_a))
            while y.later:
                await asyncio.gather(*list(y.later))
        asyncio.run(go())
        lines = _posted(client)
        held_dir = y.state / "rooms" / "her-room" / "held"
        files = [m.file.filename for m in client.chans[ROOM_CH].sent if m.file is not None]
        texts = [(held_dir / f).read_text() if (held_dir / f).is_file() else "" for f in files]   # each posted file's own text
    finally:
        room_.shutdown()
    whose = ["A" if PLAN in t else "B" if "session B" in t else "?" for t in texts]
    assert whose == ["B"], (order, whose, lines)
    assert any(words.HELD_ATTACHED in p for p in lines), lines                       # B's line, shown: its file follows
    assert f"{words.WORKING} {words.HELD_OTHERS}" in lines, lines                    # A's line in its place
    assert not any(PLAN in p or SHOWN in p for p in lines + texts), lines


def test_f1_a_hold_line_shown_and_its_file_withheld_closes_the_hold_and_says_so_in_yerks_own_line(tmp_path, monkeypatch):
    """A held call's line goes out shown and, before its file's send, who the room answers changes: the file is withheld,
    the hold is closed and Yerk's own line in the file's place says so; the owner's word then takes nothing, and the same
    call made again is held again."""
    from test_discord import ROOM_CH
    from test_room_races import _added_at_a_post
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    long = " ".join(f"{PLAN} part {i}: {CANARY}" for i in range(80))
    _added_at_a_post(y, d, monkeypatch, nth=2)            # a person added after the line's send, before the file's
    try:
        _hooked(y, _gh(sid, body=long, cwd=_work(y)))
        lines = list(_posted(client))
        files = [m.file.filename for m in client.chans[ROOM_CH].sent if m.file is not None]
        rows = [(r["kind"], r["state"], r["error"]) for r in y.ledger.deliveries("her-room")]
        [hold] = y.ledger._select("SELECT * FROM approvals WHERE room = ?", ("her-room",))
        left = y.ledger.holds_open("her-room", 0)
        word = y.ledger.approve("her-room", "owner", y.gates.window_s)       # the owner's word, said in the room
        again = _hooked(y, _gh(sid, body=long, cwd=_work(y)))               # the session makes the same call again
        row = y.ledger.approval(hold["id"])
    finally:
        room_.shutdown()
    assert len(lines) == 2 and lines[0].startswith(f"{words.WORKING} held:") and words.HELD_ATTACHED in lines[0] and \
        lines[1] == f"{words.WORKING} {words.HELD_FILE_OTHERS}" and files == [], (lines, files)
    assert ("file", "failed", words.POST_OTHERS) in rows, rows
    assert (row["approved"], row["approved_by"], row["released"]) == (0.0, "withheld", None), row
    assert left == [] and word is None, (left, word)
    assert (again or {}).get("hookSpecificOutput", {}).get("permissionDecision") == "deny", again


def test_f1_a_word_said_while_a_holds_line_waits_for_the_rooms_lock_takes_only_the_hold_that_was_shown(tmp_path, monkeypatch):
    """Hold 1 shown; a person added; the session's second call is held while another post of the room holds its lock, so
    hold 2's line waits before its comparison; the owner's word, meant for hold 1, the one shown, is said then, and the
    session makes the call it was told may run once again: the word takes hold 1, call 2 is held again, and hold 2 is
    closed by its withheld line, never released."""
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    one, two = _gh(sid, body=f"{PLAN} one", n=12, cwd=_work(y)), _gh(sid, body=f"{PLAN} two: {CANARY}", n=13, cwd=_work(y))
    try:
        _hooked(y, one)                                    # hold 1: shown
        joined(y, 41)

        async def go():
            lock = d._lock("her-room")
            await lock.acquire()                           # another post of the room holds its lock (a file going out)
            await y.hook(two)                              # hold 2 made; its line's task waits on the lock
            await asyncio.sleep(0.05)
            holds = [(r["id"], r["approved"]) for r in y.ledger._select("SELECT * FROM approvals ORDER BY id", ())]
            word = y.ledger.approve("her-room", "owner", y.gates.window_s)       # the word, said for hold 1
            again = await y.hook(two)                      # the session runs the same action again
            lock.release()
            while y.later:
                await asyncio.gather(*list(y.later))
            return holds, word, again
        holds, word, again = asyncio.run(go())
        two_row = y.ledger.approval(holds[1][0])
    finally:
        room_.shutdown()
    assert word is not None and word["id"] == holds[0][0], ("the word took the hold whose line was not yet shown", word and word["id"], holds)
    assert (again or {}).get("hookSpecificOutput", {}).get("permissionDecision") == "deny", again
    assert two_row["approved_by"] == "withheld" and two_row["released"] is None, two_row


def test_f1_a_word_said_after_a_holds_line_and_before_its_file_takes_nothing(tmp_path, monkeypatch):
    """The room unchanged; a held call's line goes out and, at the adapter's step right before its file's send, the owner's
    word is said: the hold is not open yet, so the word takes nothing; once the file went out too, the hold is open."""
    from test_discord import ROOM_CH
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    long = " ".join(f"{PLAN} part {i}: {CANARY}" for i in range(80))
    real, seen, took = d._debug_pause, [], []

    async def pause(point):                                # the stand-in owner, in the form of _added_at_a_post
        if point == "before-post":
            seen.append(1)
            if len(seen) == 2:                             # the file's step: its line went out, the file not yet
                took.append(y.ledger.approve("her-room", "owner", y.gates.window_s))
        await real(point)
    monkeypatch.setattr(d, "_debug_pause", pause)
    try:
        _hooked(y, _gh(sid, body=long, cwd=_work(y)))
        sent = list(client.chans[ROOM_CH].sent)
        [hold] = y.ledger._select("SELECT * FROM approvals WHERE room = ?", ("her-room",))
    finally:
        room_.shutdown()
    assert took == [None], took
    assert len(sent) == 2 and words.HELD_ATTACHED in (sent[0].content or "") and sent[1].file is not None, [m.content for m in sent]
    assert (hold["approved"], hold["approved_by"]) == (None, None), hold


def test_f1_a_word_written_before_a_holds_line_went_out_never_takes_that_hold(tmp_path, monkeypatch):
    """The room unchanged; hold 1 shown; hold 2 made while another post holds the room's lock, and a word written then,
    before hold 2's line went out, reaches the gate only after that line was shown: it takes hold 1, never hold 2."""
    import time
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    one, two = _gh(sid, body=f"{PLAN} one", n=12, cwd=_work(y)), _gh(sid, body=f"{PLAN} two", n=13, cwd=_work(y))
    try:
        _hooked(y, one)                                    # hold 1: shown

        async def go():
            lock = d._lock("her-room")
            await lock.acquire()                           # another post of the room holds its lock
            await y.hook(two)                              # hold 2 made; its line waits on the lock
            said = time.time()                             # the word written now, before hold 2's line went out
            lock.release()
            while y.later:
                await asyncio.gather(*list(y.later))       # hold 2's line goes out, shown
            return said
        said = asyncio.run(go())
        lines = list(_posted(client))
        word = y.ledger.approve("her-room", "owner", y.gates.window_s, before=said)
    finally:
        room_.shutdown()
    assert len(lines) == 2 and all(PLAN in p for p in lines), lines
    assert word is not None and "comment 12" in word["call"], ("the word took", word and word["call"])


def test_f1_the_withheld_close_never_writes_over_an_owners_approval_or_a_release(tmp_path):
    """A hold the owner approved and that ran once, and one the owner approved, each closed as withheld after: each keeps
    the owner's approval, and the first its release (the close takes only a hold not yet approved, open or waiting)."""
    led = Ledger(tmp_path / "ledger.db")
    try:
        ran = led.hold_add("example-room", "gh-write", "a made-up comment", 1, "gh issue comment 3", "/w")
        assert led.approve("example-room", "owner", 600)["id"] == ran
        assert led.release("example-room", "gh-write", "gh issue comment 3", "/w", 600)["id"] == ran
        said = led.hold_add("example-room", "gh-write", "a made-up comment", 2, "gh issue comment 4", "/w")
        assert led.approve("example-room", "owner", 600)["id"] == said
        led.hold_withheld(ran)
        led.hold_withheld(said)
        rows = [led.approval(ran), led.approval(said)]
    finally:
        led.close()
    assert [(r["approved_by"], r["approved"] > 0, r["released"] is not None) for r in rows] == [("owner", True, True),
                                                                                                ("owner", True, False)], rows


def test_f1_a_hold_whose_line_has_not_gone_out_read_by_mains_code_is_never_listed_approved_or_released(tmp_path):
    """This code's ledger with a gate's hold still waiting for its line and one opened once shown, read as main reads a hold
    (its three SELECTs): main lists and approves the opened one alone, and the waiting one's call is never released."""
    import time
    led = Ledger(tmp_path / "ledger.db")
    try:
        waiting = led.hold_add("example-room", "gh-write", "a made-up comment", 1, "gh issue comment 3", "/w", waits=True)
        opened = led.hold_add("example-room", "gh-write", "a made-up comment", 2, "gh issue comment 4", "/w", waits=True)
        led.hold_shown(opened)
    finally:
        led.close()
    db = sqlite3.connect(tmp_path / "ledger.db")
    db.row_factory = sqlite3.Row
    now = time.time() + 1
    assert tuple(db.execute("SELECT approved, approved_by FROM approvals WHERE id = ?", (waiting,)).fetchone()) == (-1.0, "waiting")
    assert [r["id"] for r in db.execute(MAIN_OPEN, ("example-room", 0))] == [opened]
    assert [r["id"] for r in db.execute(MAIN_APPROVE, ("example-room", now - 600, now))] == [opened]
    db.execute("UPDATE approvals SET approved = ?, approved_by = 'owner' WHERE id = ?", (now, opened))   # main's word takes it
    assert [r["id"] for r in db.execute(MAIN_APPROVE, ("example-room", now - 600, now))] == []
    assert [r["id"] for r in db.execute(MAIN_RELEASE, ("example-room", "gh-write", "gh issue comment 3", "/w", now - 600))] == []
    assert [r["id"] for r in db.execute(MAIN_RELEASE, ("example-room", "gh-write", "gh issue comment 4", "/w", now - 600))] == [opened]
    db.close()


def test_f1_a_hold_whose_line_has_not_gone_out_is_listed_open_and_taken_by_no_word(tmp_path):
    """A gate's hold made waiting, its line on its way: listed among the room's open holds (texting's bare-word guard reads
    them), taken by no word, the owner's word or a plain go-ahead, and never released; once shown, the word takes it."""
    import time
    led = Ledger(tmp_path / "ledger.db")
    try:
        h = led.hold_add("example-room", "gh-write", "a made-up comment", 1, "gh issue comment 3", "/w", waits=True)
        listed = [r["id"] for r in led.holds_open("example-room", 0)]
        word = led.approve("example-room", "owner", 600)
        go = led.go_ahead("example-room", "owner", 600, ("gh-write",), "m-1", time.time() + 1, None)
        released = led.release("example-room", "gh-write", "gh issue comment 3", "/w", 600)
        led.hold_shown(h)
        after = led.approve("example-room", "owner", 600)
    finally:
        led.close()
    assert listed == [h] and word is None and go == (None, 0) and released is None, (listed, word, go, released)
    assert after is not None and after["id"] == h, after


def test_f1_a_withheld_hold_is_closed_even_when_its_line_in_place_does_not_go_out(tmp_path, monkeypatch):
    """The room answers a person; the hold line is withheld, and the line in its place fails at its own send (the stand-in
    refuses it at the adapter's step before the send). The hold is closed all the same: no word can release it."""
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid = room_.rp.session_id
    real, seen = d._debug_pause, []

    async def pause(point):
        if point == "before-post":
            seen.append(1)
            if len(seen) == 2:                                  # the second send: the line in the hold line's place
                raise RuntimeError("a made-up refusal of the line in place")
        await real(point)
    monkeypatch.setattr(d, "_debug_pause", pause)
    try:
        joined(y, 41)
        with pytest.raises(RuntimeError, match="a made-up refusal"):
            _hooked(y, _gh(sid, f"{PLAN}: {CANARY}", cwd=_work(y)))
        held = _posted(client)
        left = y.ledger.holds_open("her-room", 0)
        got = y.ledger.approve("her-room", "owner", y.gates.window_s)
    finally:
        room_.shutdown()
    assert len(seen) == 2 and held == [], (seen, held)
    assert left == [] and got is None, (left, got)


def test_f1_a_hook_whose_token_was_checked_before_a_new_session_is_compared_as_its_own_session(tmp_path, monkeypatch):
    """The old process's call, its token checked while its row was the room's; then the room is given a person and a new
    session made for that: the call's line is compared as the session the token named (A), so none of it is posted."""
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    sid, token = room_.rp.session_id, room_.rp.spec.token
    try:
        auth = y.check()("/hook", token)                        # the token check, while the row is the old session's
        joined(y, 41)
        y.sessions.bind("her-room", "sid-made-for-b", "one", token="tok-made-for-b",
                        audience=audience("her-room", y.room_confs["her-room"]))
        _hooked(y, _gh(sid, f"{PLAN}: {CANARY}", cwd=_work(y)), auth)
        held = _posted(client)
    finally:
        room_.shutdown()
    assert not any(PLAN in p or "gh issue" in p for p in held), held
    assert held == [f"{words.WORKING} {words.HELD_OTHERS}"], held


# C5g-1b F2: a script job's output, its late output, its alert and the alert's edit meet the gate's comparison on the channel's
# loop right before the send, with the run's stamp; its delivery rows keep that stamp, so a restart compares it again
JOB = "made-up-nightly-job"                         # a job's name: never in a post once the room answers others


def _run(y, made, **kw):
    """A made-up script run of her-room, its row as jobs.run writes it at the run's making (its stamp `made`)."""
    import time
    return y.ledger.job_run_add(job=JOB, kind="script", room="her-room", unit=f"yerk-job-{JOB}", planned=time.time() - 60,
                                fired=time.time() - 60, made=made, deliver="announce", **kw)


def _family_with(y, *ids):
    """Who her-room would answer as a family room with these people: a stamp naming people (config.audience over a copy)."""
    return audience("her-room", {**y.room_confs["her-room"], "privacy": "family", "people": list(ids)})


def test_f2_a_script_jobs_output_cut_by_a_restart_is_not_sent_once_the_room_answers_a_person(tmp_path, monkeypatch):
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    made = audience("her-room", y.room_confs["her-room"])
    run = {"id": 7, "job": JOB, "room": "her-room", "made": made}
    try:
        _crashed(d, y.jobs.post(run, f"a made-up job output: {CANARY}", "job-7-out"))
        before = [(r["key"], r["state"], r["audience"]) for r in y.ledger.deliveries_of("her-room", "job-7-out")]
        joined(y, 41)                                      # while the daemon was down
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert before == [("job-7-out:0", "pending", made)], before
    assert [p for p in _posted(client) if CANARY in p] == [], _posted(client)
    assert [(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", "job-7-out")] == [("failed", words.POST_OTHERS)]


def test_f2_a_jobs_output_is_compared_right_before_its_send_never_only_before_the_rooms_lock(tmp_path, monkeypatch):
    from test_room_races import _added_at_a_post
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    rid = _run(y, audience("her-room", y.room_confs["her-room"]))
    seen = _added_at_a_post(y, d, monkeypatch)            # who the room answers changes at the adapter's step before the send
    try:
        out = asyncio.run(y.jobs.result({"run": rid, "exit": 0, "timed_out": False, "output": f"a made-up output: {CANARY}",
                                         "stderr_tail": ""}))
    finally:
        room_.shutdown()
    assert seen and [p for p in _posted(client) if CANARY in p] == [], _posted(client)
    assert out["delivery"] == words.JOB_HELD and y.ledger.job_run_get(rid)["delivery"] == words.JOB_HELD, out
    assert [(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", f"job-{rid}-out")] == [("failed", words.POST_OTHERS)]


def test_f2_a_job_output_made_for_people_cut_by_a_restart_where_the_room_now_answers_the_owner_alone_is_not_sent_again(
        tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _owners_send_room(tmp_path, monkeypatch)
    made = _family_with(y, 41)                            # the run's stamp names a person; her-room answers the owner alone
    run = {"id": 7, "job": JOB, "room": "her-room", "made": made}
    try:
        _crashed(d, y.jobs.post(run, f"a made-up job output: {CANARY}", "job-7-out"))
        before = [(r["key"], r["state"], r["audience"]) for r in y.ledger.deliveries_of("her-room", "job-7-out")]
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert before == [("job-7-out:0", "pending", made)], before
    assert [p for p in _posted(client) if CANARY in p] == [], _posted(client)
    assert [(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", "job-7-out")] == [("failed", words.POST_OTHERS)]


def test_f2_the_plain_road_a_jobs_output_cut_by_a_restart_is_sent_again_labelled_where_the_room_is_unchanged(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    run = {"id": 7, "job": JOB, "room": "her-room", "made": audience("her-room", y.room_confs["her-room"])}
    try:
        _crashed(d, y.jobs.post(run, f"a made-up job output: {CANARY}", "job-7-out"))
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert _posted(client) == [f"{REDELIVERED}\na made-up job output: {CANARY}"], _posted(client)


def test_f2_the_plain_road_a_job_made_for_people_posts_live_where_its_room_now_answers_the_owner_alone(tmp_path, monkeypatch):
    y, room_, d, client, _, _, _ = _owners_send_room(tmp_path, monkeypatch)
    run = {"id": 7, "job": JOB, "room": "her-room", "made": _family_with(y, 41)}
    try:
        ids = asyncio.run(y.jobs.post(run, f"a made-up job output: {CANARY}", "job-7-out"))
    finally:
        room_.shutdown()
    assert ids and _posted(client) == [f"a made-up job output: {CANARY}"], (ids, _posted(client))


def test_f2_a_jobs_alert_is_compared_right_before_its_send(tmp_path, monkeypatch):
    from test_room_races import _added_at_a_post
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    rid = _run(y, audience("her-room", y.room_confs["her-room"]))
    seen = _added_at_a_post(y, d, monkeypatch)
    try:
        ids = asyncio.run(y.jobs.alert(None, f"{words.NOT_DONE} {JOB} failed: exit 1", rid))
    finally:
        room_.shutdown()
    assert seen and not any(JOB in p for p in _posted(client)), _posted(client)
    assert _posted(client) == [f"{words.NOT_DONE} {words.POST_OTHERS}"] and len(ids) == 1, _posted(client)


def test_f2_a_jobs_streak_edit_is_compared_right_before_the_edit(tmp_path, monkeypatch):
    from test_audience import joined
    import test_discord
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    made = audience("her-room", y.room_confs["her-room"])
    first, rid = _run(y, made, message_ids="900", result="exit 1", delivery="alert"), _run(y, made)
    edits: list[tuple[int, str]] = []

    async def edit(self, content):                        # the stand-in's partial message, as discord.py's edits one
        edits.append((self.mid, content))
    monkeypatch.setattr(test_discord.Partial, "edit", edit, raising=False)
    real = d._channel

    async def channel(room):                              # on the loop, after the runner's gate and before the edit
        joined(y, 41)
        return await real(room)
    monkeypatch.setattr(d, "_channel", channel)
    try:
        ok = asyncio.run(y.jobs.edit(rid, [y.ledger.job_run_get(first)], f"{words.NOT_DONE} {JOB} failed again"))
    finally:
        room_.shutdown()
    assert ok is False and edits == [], edits


def test_f2_a_jobs_output_mains_code_planned_as_yerks_own_and_left_pending_is_not_sent_once_the_room_answers_a_person(
        tmp_path, monkeypatch):
    """A job's output row as main's code planned it (audience own: its run's stamp had not reached the rows), left pending
    at the deploy's stop; the room answers a person at the first start: compared as made for the owner alone, so none of
    it is sent and its row fails."""
    from test_audience import joined
    from yerk_ai.room import OWN
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    try:
        y.ledger.delivery_plan("job-7-out:0", "her-room", "send", f"a made-up job output: {CANARY}", "", audience=OWN)
        joined(y, 41)                                      # while the daemon was down
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert [p for p in _posted(client) if CANARY in p] == [], _posted(client)
    assert [(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", "job-7-out")] == [("failed", words.POST_OTHERS)]


def test_f2_the_plain_road_a_jobs_output_mains_code_planned_as_yerks_own_is_sent_again_where_the_room_answers_the_owner_alone(
        tmp_path, monkeypatch):
    from yerk_ai.room import OWN
    y, room_, d, client, _, _, _ = _owners_send_room(tmp_path, monkeypatch)
    try:
        y.ledger.delivery_plan("job-7-out:0", "her-room", "send", f"a made-up job output: {CANARY}", "", audience=OWN)
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert _posted(client) == [f"{REDELIVERED}\na made-up job output: {CANARY}"], _posted(client)
    assert [r["state"] for r in y.ledger.deliveries_of("her-room", "job-7-out")] == ["sent"]


# C5g-1b pins: six lines of the post roads, each held by a test that turns red where its line is undone
@pytest.mark.parametrize("room", ["answers a person", "answers the owner alone"])
def test_p1_a_send_from_a_session_row_with_no_audience_on_file_is_refused_where_the_room_answers_a_person_and_sent_where_it_answers_the_owner_alone(
        tmp_path, monkeypatch, room):
    """The calling session's row keeps no audience (its `audience` empty, as a row from before the field): a send over the
    tool server is compared as made for the owner alone (Room.fits_kept, never Room.fits, which lets an unstamped one by),
    so where the room answers a person it is refused and nothing of it posts, and where it answers the owner alone it posts."""
    from yerk_ai.config import OWNER_AUDIENCE
    y, room_, d, client, _, _, _ = (_send_room if room == "answers a person" else _owners_send_room)(tmp_path, monkeypatch)
    token = room_.rp.spec.token
    try:
        y.sessions.update("her-room", audience="")         # no audience on file for the calling session
        got = y.sessions.session_of_token(token)
        out = over_the_server(y, token, "send", {"room": "her-room", "text": f"a line: {CANARY}"}, lambda: None)
    finally:
        room_.shutdown()
    assert got is not None and got["audience"] == "", got
    if room == "answers a person":
        assert audience("her-room", y.room_confs["her-room"]) != OWNER_AUDIENCE
        assert _posted(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, (out, _posted(client))
    else:
        assert out["ok"] and _posted(client) == [f"a line: {CANARY}"], (out, _posted(client))


def test_p2_a_comparison_with_no_audience_of_its_own_plans_its_rows_null_and_is_never_sent_again_where_the_room_answers_a_person(
        tmp_path, monkeypatch):
    """A send whose registered comparison is a plain callable, naming no one audience (no `made`), cut by a restart: its row
    keeps no audience (NULL), read at the next start as made for the owner alone, so where the room answers a person none of
    it is sent again and its row fails POST_OTHERS."""
    from yerk_ai.config import OWNER_AUDIENCE
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    key = "x2p0made0up-s1"
    try:
        d.post_check("her-room", key, lambda: True)       # a comparison that names no audience of its own
        _crashed(d, d.send_text("her-room", f"a made-up line: {CANARY}", key=key))
        before = [(r["state"], r["audience"]) for r in y.ledger.deliveries_of("her-room", key)]
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert audience("her-room", y.room_confs["her-room"]) != OWNER_AUDIENCE      # her-room answers a person
    assert before == [("pending", None)], before
    assert [p for p in _posted(client) if CANARY in p] == [], _posted(client)
    assert [(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", key)] == [("failed", words.POST_OTHERS)]


def test_p3_a_post_of_several_parts_cut_after_its_first_part_went_out_has_the_rest_compared_when_sent_again(tmp_path, monkeypatch):
    """As t6, but the daemon dies at the second part's step right before its send: the first part went out, the rest is
    pending. A person is added while it is down; at the next start the rest is compared as its rows keep it, the sent part
    beside them changing nothing: none of it posted, each of those rows failed POST_OTHERS."""
    from test_audience import joined
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    made, key = room_.rp.spec.audience, "x3p0made0up-s1"
    text, steps = "\n".join(f"a made-up line {i} of the session's own: {CANARY}" for i in range(120)), []

    async def crash(point):                               # the second part's step right before its send
        if point == "before-post":
            steps.append(point)
            if len(steps) == 2:
                raise Crash()
    try:
        d.post_check("her-room", key, room_.fits(made))
        d._debug_pause = crash
        with pytest.raises(Crash):
            asyncio.run(d.send_text("her-room", text, key=key))
        first = _posted(client)
        cut = [r["state"] for r in sorted(y.ledger.deliveries_of("her-room", key), key=lambda r: int(r["key"].rsplit(":", 1)[1]))]
        joined(y, 41)                                     # while the daemon was down
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert len(cut) >= 3 and cut == ["sent"] + ["pending"] * (len(cut) - 1), cut
    assert len(first) == 1 and _posted(client) == first, _posted(client)
    rows = sorted(y.ledger.deliveries_of("her-room", key), key=lambda r: int(r["key"].rsplit(":", 1)[1]))
    assert rows[0]["state"] == "sent" and {(r["state"], r["error"]) for r in rows[1:]} == {("failed", words.POST_OTHERS)}, rows


def test_p4_a_link_at_a_folder_on_the_way_to_a_pictures_sidecar_is_never_followed_when_its_batch_ends(tmp_path):
    """As t10, but the link is at a folder on the way: the picture's folder moved aside and a link put at its name, to a
    folder of the owner's holding a file of the sidecar's name. The batch's end changes nothing the link names."""
    from test_pictures import Rec, Units, daemon, picture
    y = daemon(tmp_path, "example-room", "her-room")
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id"}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    ops = Rec()
    y.add_room("ops-room", ops)
    y.workers.launcher = Units()
    pic = picture(tmp_path, "example-room", "m-00", at=1_760_000_000.0)
    r = asyncio.run(y.control({"pictures": {"room": "example-room"}}))
    (owners := tmp_path / "owners-own-folder").mkdir()
    (theirs := owners / pictures.sidecar(pic).name).write_text("a made-up file of the owner's\n")
    theirs.chmod(0o644)
    pic.parent.rename(tmp_path / "moved-aside")           # the picture's folder moved aside
    os.symlink(owners, pic.parent)                        # and a shell's link at its name, on the way to the sidecar
    d = Path(r["staging"])
    (d / "TASKS.md").write_text((d / "TASKS.md").read_text().replace("- [ ]", "- [x]"))
    (d / "REPORT.md").write_text("0 filed\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert theirs.stat().st_mode & 0o777 == 0o644 and pic.parent.is_symlink()
    assert ops.lines == ["pictures backfill example-room: batch 1 of 1 finished clean, 0 of 1 filed; done"], ops.lines


def test_p5_a_turns_reply_cut_by_a_restart_in_a_room_whose_people_changed_is_not_sent_again(tmp_path, monkeypatch):
    """A turn's reply, the road `reply` takes (_finish, kind reply), its comparison registered as the room's guard registers
    it, cut by a restart: its rows keep who its session was made for, so with a person added while the daemon was down none
    of it is sent again, its rows failed POST_OTHERS."""
    from test_audience import joined
    from yerk_ai.channels.discord import DONE
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    made, key = room_.rp.spec.audience, "t5p0made0up"
    try:
        d.post_check("her-room", key, room_.fits(made))
        _crashed(d, d._finish("her-room", f"a made-up reply of the session's own: {CANARY}", [], DONE, key=key))
        before = [(r["kind"], r["state"], r["audience"]) for r in y.ledger.deliveries_of("her-room", key)]
        joined(y, 41)                                     # while the daemon was down
        _restarted(y, room_, client)
    finally:
        room_.shutdown()
    assert before == [("reply", "pending", made)], before
    assert [p for p in _posted(client) if CANARY in p] == [], _posted(client)
    assert [(r["state"], r["error"]) for r in y.ledger.deliveries_of("her-room", key)] == [("failed", words.POST_OTHERS)]


def test_p6_a_session_row_whose_audience_belongs_to_another_session_is_compared_as_unknown(tmp_path, monkeypatch):
    """The calling session's row keeps who the room answers now as its `audience`, but written for another session (its
    `audience_for` a made-up id): the token check reads it as no audience on file (made_for), so where the room answers a
    person its send is refused and nothing of it posts."""
    y, room_, d, client, _, _, _ = _send_room(tmp_path, monkeypatch)
    token = room_.rp.spec.token
    try:
        y.sessions.update("her-room", audience=audience("her-room", y.room_confs["her-room"]), audience_for="sid-of-another-session")
        got = y.sessions.session_of_token(token)
        out = over_the_server(y, token, "send", {"room": "her-room", "text": f"a line: {CANARY}"}, lambda: None)
    finally:
        room_.shutdown()
    assert got is not None and got["audience"] == "", got
    assert _posted(client) == [] and out == {"ok": False, "error": words.POST_OTHERS}, (out, _posted(client))
