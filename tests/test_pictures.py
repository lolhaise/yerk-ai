"""Checks that a picture sent to a room gets a text file beside it in the same turn, NAME.seen.txt, with the words on it and what it shows, so it can
be found later. The room writes it with the `seen` tool (the room's own read is the engine, the header and path are code); a person's room files its
own (person-room-parity); the index takes the sidecar as an inbox text kind in its room's class, and recall and read_memory show its lines behind
their mark, never as anyone's words; `yerk pictures backfill` files the older ones through Yerk workers, a batch of 20 at a time (pictures-seen,
2026-10-23). Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest
from test_logins import slash as login
from test_remember import daemon
from test_slash import FAKE, wire
from test_trusted_room import layout

from yerk_ai import abilities, card, cli, context, hooks, mcp_server, memory, pictures, shape, workers, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, audience, budgets
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound
from fake_channel import ConsoleChannel
from helpers import timed_from, whole

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
WORDS = "EX-42 TOTAL 1,250 sf\nPat: see you at 9\nRiley: works for me"


class Rec(ConsoleChannel):
    """A room that keeps what was posted to it: its lines and the rooms its worker cards went to."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []
        self.cards: list[str] = []

    async def notify(self, room: str, text: str) -> list[str]:
        self.lines.append(text)
        return [f"n{len(self.lines)}"]

    async def worker_card(self, room: str, key: str, text: str, message_id: str | None = None) -> str | None:
        self.cards.append(room)
        return "card-1"

    async def worker_settle(self, room: str, key: str, text: str, how: str, message_id: str | None = None) -> str | None:
        self.cards.append(room)
        return "card-1"


class Units(workers.Systemd):
    """systemd-run as Workers relies on it, recorded, nothing run; the rest is the launcher's own."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[dict] = []

    def start(self, unit, argv, env, cwd, out, err, cap, post) -> None:
        self.calls.append({"unit": unit, "cwd": Path(cwd), "env": dict(env)})

    def stop(self, unit) -> None:
        pass

    def running(self) -> set[str]:
        return {c["unit"] for c in self.calls}


def picture(state: Path, room: str, mid: str, name: str = "photo.png", at: float = 1_760_000_000.0) -> Path:
    (d := state / "rooms" / room / "work" / "inbox" / mid).mkdir(parents=True, exist_ok=True)
    (p := d / name).write_bytes(PNG)
    os.utime(p, (at, at))
    return p.resolve()


def test_a_room_files_a_picture_it_was_sent_a_persons_room_too_each_from_its_own_inbox_only(tmp_path):
    y = daemon(tmp_path, "example-room", "her-room")
    mine, hers = picture(tmp_path, "example-room", "m-1"), picture(tmp_path, "her-room", "m-2")
    r = asyncio.run(y.tool_seen("example-room", str(mine), WORDS, "a screenshot of a chat between Pat and Riley\n"))
    side = mine.with_name("photo.seen.txt")
    assert r == {"ok": True, "file": str(side), "next": words.FILED_NEXT.format(clause=words.FILED_AT_MOST)}
    lines = side.read_text().splitlines()
    assert lines[0] == pictures.header("example-room", mine, y.memory.tz) and lines[0].startswith("seen in example-room, message m-1, ")
    assert lines[0].endswith(": photo.png") and lines[1:4] == WORDS.splitlines()          # who said what, exactly as shown
    assert lines[4:] == ["what it shows: a screenshot of a chat between Pat and Riley"] and side.stat().st_mode & 0o777 == 0o600
    assert asyncio.run(y.tool_seen("example-room", str(mine), "", "a blank page"))["ok"]         # read again: the new reading
    assert mine.with_name("photo.seen.txt").read_text().splitlines()[1:] == [pictures.NONE, "what it shows: a blank page"]
    assert asyncio.run(y.tool_seen("her-room", str(hers), WORDS, "a chat"))["ok"]              # person-room-parity: hers, filed
    assert hers.with_name("photo.seen.txt").read_text().startswith("seen in her-room, message m-2, ")
    assert asyncio.run(y.tool_seen("her-room", str(mine), WORDS, "a chat")) == {               # its own inbox only
        "ok": False, "error": words.SEEN_NOT_HERE.format(name=mine.name)}
    (notes := mine.with_name("notes.txt")).write_text("example\n")
    loose = tmp_path / "rooms" / "example-room" / "work" / "loose.png"
    loose.write_bytes(PNG)
    for p in (hers, notes, loose):                                                          # not a picture sent to this room
        assert asyncio.run(y.tool_seen("example-room", str(p), WORDS, "x")) == {
            "ok": False, "error": words.SEEN_NOT_HERE.format(name=p.name)}
    assert asyncio.run(y.tool_seen("example-room", str(mine), WORDS, " ")) == {"ok": False, "error": words.SEEN_NO_SHOWS}
    assert "mcp__yerk__seen" in y.spec_for("example-room").settings["permissions"]["allow"]


def test_a_person_in_a_photo_the_owner_sends_in_his_own_room_is_the_owner_and_no_other_name_is_guessed(tmp_path):
    """A photo the owner sends in an owner room that shows a person shows the owner unless the picture's own text
    says otherwise, so its `shows` line says "the owner", never "a man"; anyone else is named only by the picture's text.
    The tool's own description and the backfill brief say it; the mechanics line, which said it too until 2026-12-17, sends a
    picture read to `seen`, where a room reads the rest."""
    text = context.MECHANICS.read_text().strip()
    line = next(x for x in text.splitlines() if "`seen`" in x)
    assert line.endswith("A picture you read is then filed with `seen`.") and "`shows`" not in text
    assert shape.offenses(line) == [] and context.chars(text) < budgets()["session_start"]["appended"]["mechanics"]
    y = daemon(tmp_path)
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    said = " ".join(str(tools["seen"].description).split())
    assert ('a person in it "the owner" (in a person\'s room "the sender") unless its own text says otherwise, anyone else named '
            'only by that text, else "a man"') in said
    brief = " ".join(pictures.brief("example-room", [], ZoneInfo("UTC"), 1, 1).split())
    assert ('A person in it is "the owner", since they sent it, unless the picture\'s own text says otherwise; anyone else is named '
            "only by a name the picture's own text gives them" in brief and "Never guess." in brief)


def test_a_picture_read_and_not_filed_bounces_once_in_every_room(tmp_path):
    y = daemon(tmp_path, "example-room", "her-room")
    for name, mid in (("example-room", "m-1"), ("her-room", "m-2")):
        p = str(picture(tmp_path, name, mid))
        room = y.rooms[name]
        room.to_open, room.rp, room.bounced = {p: "photo.png"}, NS(read_paths={p}), set()
    own, hers = y.rooms["example-room"], y.rooms["her-room"]
    reason = own.stop_check(active=False)
    assert reason and "photo.png" in reason and "Call seen on " in reason and "give your answer again" in reason
    assert own.stop_check(active=False) is None                              # once per result
    said = hers.stop_check(active=False) or ""
    assert "photo.png" in said and "Call seen on " in said and "owner" not in said             # a person's room too
    assert hers.stop_check(active=False) is None
    own.bounced = set()
    pictures.file("example-room", Path(next(iter(own.to_open))), WORDS, "a chat", y.memory.tz)
    assert own.stop_check(active=False) is None                              # filed: nothing to say


def in_a_process(tmp_path, name, *sent):
    """The room in a process of its own that has opened nothing yet, a message with the pictures `sent` written into it: before a restart, or as the next
    yerkd takes the turn up again on the same state. `room.reads(p)`: its Claude Code's own Read of one, as the engine notes it."""
    y = daemon(tmp_path, "example-room", "her-room")
    room = y.rooms[name]
    room.rp, room.y = NS(read_paths=set(), session_id="sid-1", send=lambda text: None), y
    room._write(Inbound("m-1", "owner", "what is on them?", files=[{"name": p.name, "type": "image/png", "size": 40, "path": str(p), "ok": True} for p in sent]))
    assert [*room.to_open] == [str(p) for p in sent]
    room.reads = lambda p: room.rp.read_paths.add(str(p))
    return room


@pytest.mark.parametrize("name", ["example-room", "her-room"])
def test_a_turn_a_restart_cut_is_not_sent_back_for_pictures_it_had_opened_and_filed(tmp_path, name):
    """What a process opened is in its own memory. The next one was told that it never opened four pictures it had read and filed: its finished reply was sent
    back, it opened them all again and wrote it twice."""
    four = [picture(tmp_path, name, "m-1", f"page-{n}.png") for n in range(4)]
    room = in_a_process(tmp_path, name, *four)
    for p in four:
        room.reads(p)
        assert asyncio.run(room.y.tool_seen(name, str(p), WORDS, "a page of a plan"))["ok"]
    assert room.stop_check(active=False) is None
    room = in_a_process(tmp_path, name, *four)                               # the restart
    assert room.unopened() == [] and room.stop_check(active=False) is None and not room.bounced


def test_a_picture_whose_twin_was_filed_is_asked_for_since_the_two_share_one_sidecar(tmp_path):
    png, jpg = (picture(tmp_path, "example-room", "m-1", f"plan.{x}") for x in ("png", "jpg"))
    room = in_a_process(tmp_path, "example-room", png, jpg)
    room.reads(png)
    assert asyncio.run(room.y.tool_seen("example-room", str(png), WORDS, "a plan"))["ok"] and pictures.sidecar(png) == pictures.sidecar(jpg)
    for room in (room, in_a_process(tmp_path, "example-room", png, jpg)):
        assert room.unopened() == [("plan.jpg", str(jpg))]


def test_a_picture_never_opened_is_asked_for_before_a_restart_and_after_it_and_one_read_and_not_filed_as_ever(tmp_path):
    filed, never, read = (picture(tmp_path, "example-room", "m-1", f"{n}.png") for n in ("filed", "never", "read"))
    asks = "You were sent {} and have not opened it. Read {} with the Read tool, then answer with what it shows."
    room = in_a_process(tmp_path, "example-room", filed, never, read)
    for p in (filed, read):
        room.reads(p)
    assert asyncio.run(room.y.tool_seen("example-room", str(filed), WORDS, "a page"))["ok"]
    assert room.stop_check(active=False) == f"{asks.format('never.png', never)} {words.UNSEEN.format(names='read.png', paths=read)}"
    room = in_a_process(tmp_path, "example-room", filed, never, read)         # the restart: of one read and not filed nothing on file says that it was
    assert room.stop_check(active=False) == asks.format("never.png, read.png", f"{never} {read}")
    assert room.stop_check(active=False) is None                              # once per result
    room.reads(read)
    room.bounced.clear()
    assert room.stop_check(active=False) == f"{asks.format('never.png', never)} {words.UNSEEN.format(names='read.png', paths=read)}"


def test_a_picture_read_outside_what_was_sent_never_bounces_the_hands_screenshots_included(tmp_path):
    """Cold read, 2026-10-23: an owner room Read eleven of the hands plug-in's desktop screenshots under work/hands-shots/
    in one turn. The rule counts only a picture sent to the room in this result (to_open: the inbox, from the message's
    staged files), so a Read of any other picture, filed or not, never bounces it."""
    y = daemon(tmp_path, "example-room", "her-room")
    work = tmp_path / "rooms" / "example-room" / "work"
    (shots := work / "hands-shots").mkdir(parents=True)
    hands = [shots / f"desktop-20261023-1329{i:02}.png" for i in range(11)]
    for p in [*hands, work / "loose.png", tmp_path / "elsewhere.jpg"]:
        p.write_bytes(PNG)
    older = picture(tmp_path, "example-room", "m-0")                          # an earlier message's picture, read again
    others = [str(p.resolve()) for p in [*hands, work / "loose.png", tmp_path / "elsewhere.jpg", older]]
    own = y.rooms["example-room"]
    own.to_open, own.rp, own.bounced = {}, NS(read_paths=set(others)), set()
    assert own.unfiled() == [] and own.stop_check(active=False) is None and not own.bounced
    sent = str(picture(tmp_path, "example-room", "m-1"))                      # with a picture the owner sent in the same result
    own.to_open, own.rp = {sent: "photo.png"}, NS(read_paths={*others, sent})
    assert own.unfiled() == [("photo.png", sent)]
    reason = own.stop_check(active=False)
    assert reason and sent in reason and not any(p in reason for p in others)
    own.bounced = set()
    pictures.file("example-room", Path(sent), WORDS, "a chat", y.memory.tz)
    assert own.stop_check(active=False) is None and not any(pictures.sidecar(Path(p)).exists() for p in others)


def test_in_a_persons_room_too_only_a_picture_sent_in_this_result_bounces(tmp_path):
    """person-room-parity cold read: the proof above in a person's room, which now files its pictures: an earlier message's
    picture and a loose one, read again and never filed, never bounce it; the one sent in this result does, once."""
    y = daemon(tmp_path, "example-room", "her-room")
    older = picture(tmp_path, "her-room", "m-0")
    (loose := tmp_path / "rooms" / "her-room" / "work" / "loose.png").write_bytes(PNG)
    others = [str(older), str(loose.resolve())]
    hers = y.rooms["her-room"]
    hers.to_open, hers.rp, hers.bounced = {}, NS(read_paths=set(others)), set()
    assert hers.unfiled() == [] and hers.stop_check(active=False) is None and not hers.bounced
    sent = str(picture(tmp_path, "her-room", "m-1"))
    hers.to_open, hers.rp = {sent: "photo.png"}, NS(read_paths={*others, sent})
    reason = hers.stop_check(active=False)
    assert hers.unfiled() == [("photo.png", sent)] and reason and sent in reason and not any(p in reason for p in others)
    assert hers.stop_check(active=False) is None                             # once per result

def test_the_index_takes_a_sidecar_as_an_inbox_text_kind_an_owner_rooms_private_a_persons_class_room_hers(tmp_path):
    (priv := tmp_path / "private").mkdir()
    (priv / "yerkd.toml").write_text('[memory]\nroot = "memory"\n')
    (priv / "rooms.toml").write_text('[rooms.own-room]\nchannel = "console:own"\n\n'
                                     '[rooms.her-room]\nchannel = "console:her"\nprivacy = "family"\npeople = [1001]\n')
    state = tmp_path / "state"
    own, hers = picture(state, "own-room", "m-1"), picture(state, "her-room", "m-2")
    s = memory.settings(priv, state)
    side = pictures.file("own-room", own, "---\nclass: shared\n---\nEX-42", "a page", s.tz)     # front matter on a picture
    (theirs := hers.with_name("photo.seen.txt")).write_text("example of hers\n")
    files = sorted(p.split("/work/inbox/")[1] for p in s.scope.files() if "/work/inbox/" in p)
    assert files == ["m-1/photo.seen.txt", "m-2/photo.seen.txt"] and s.scope.contains(side) and s.scope.contains(theirs)
    assert memory.cite(s, theirs) == "her-room/work/inbox/m-2/photo.seen.txt" and memory.file_class(theirs) == ("room", "console:her")
    assert memory.cite(s, side) == "own-room/work/inbox/m-1/photo.seen.txt"
    assert memory.file_class(side) == ("private", "")          # its header comes first: no front matter can make it shared
    her = memory.Reader(name="her-room", rid="console:her", owner=False)
    assert not memory.read(s, "own-room/work/inbox/m-1/photo.seen.txt", reader=her)["ok"]
    assert memory.read(s, "her-room/work/inbox/m-2/photo.seen.txt", reader=her)["ok"]                # hers, in her room
    assert memory.read(s, str(theirs), reader=memory.Reader(name="own-room", rid="console:own", owner=True))["ok"]   # decision 44


def test_recall_and_read_memory_show_a_sidecar_line_behind_its_mark_never_as_anyones_words(tmp_path):
    (priv := tmp_path / "private").mkdir()
    (priv / "yerkd.toml").write_text('[memory]\nroot = "memory"\n')
    (priv / "rooms.toml").write_text('[rooms.own-room]\nchannel = "console:own"\n')
    state = tmp_path / "state"
    own = picture(state, "own-room", "m-1")
    s = memory.settings(priv, state)
    side = pictures.file("own-room", own, WORDS, "a screenshot of a chat", s.tz)
    (talk := own.with_name("talk.transcript.txt")).write_text("[00:00:01] Pat: see you at 9\n")
    text = memory.read(s, "own-room/work/inbox/m-1/photo.seen.txt")["text"].splitlines()
    assert len(text) == 5 and all(x.startswith(f"{memory.SEEN_MARK} ") for x in text)
    assert text[2] == f"{memory.SEEN_MARK} Pat: see you at 9"                    # a person's line on it, the room's reading
    hit = {"cite": "own-room/work/inbox/m-1/photo.seen.txt:2", "path": str(side), "line": 2, "text": "\n".join(WORDS.splitlines())}
    assert all(x.startswith(memory.SEEN_MARK) for x in memory.snippets([hit], {}, 900)[0]["text"].splitlines() if x.strip())
    assert memory.read(s, str(talk))["text"] == "[00:00:01] Pat: see you at 9"   # a transcript is not a picture's sidecar
    assert memory.is_seen(side) and not memory.is_seen(talk) and not memory.is_seen(tmp_path / "work" / "x.seen.txt")


def test_a_long_sidecar_line_keeps_its_mark_when_recall_or_deep_recall_cuts_it(tmp_path):
    """Cold read, 2026-10-23: the five real sidecars of the backfill proof each hold a "what it shows:" line of 249 to 410
    characters, over deep recall's 280 with the mark; _cut kept the window around the match and dropped the mark in front."""
    from yerk_ai import memindex
    (priv := tmp_path / "private").mkdir()
    (priv / "yerkd.toml").write_text('[memory]\nroot = "memory"\n')
    (priv / "rooms.toml").write_text('[rooms.own-room]\nchannel = "console:own"\n')
    state = tmp_path / "state"
    s = memory.settings(priv, state)
    shows = "a screenshot of an example sheet, " + "four columns of example figures, " * 8 + "the example label exquux at the end"
    side = pictures.file("own-room", picture(state, "own-room", "m-1"), WORDS, shows, s.tz)
    memindex.Index(s.index_db, s.scope).sync()
    deep = memory.lines_on(s, "exquux")
    assert [x["cite"] for x in deep] == ["own-room/work/inbox/m-1/photo.seen.txt:5"] and "exquux" in deep[0]["text"]
    assert deep[0]["text"].startswith(f"{memory.SEEN_MARK} …") and len(deep[0]["text"]) <= memory.ITEM_CHARS
    hit = {"cite": "own-room/work/inbox/m-1/photo.seen.txt:1", "path": str(side), "line": 1, "text": side.read_text()}
    pad = [{"cite": f"x{i}.md:1", "path": f"/x/x{i}.md", "line": 1, "text": "exquux example"} for i in range(memory.RECALL_HITS)]
    for got in (memory.snippets(pad + [hit], {"exquux": 1.0}, 4500)[-1]["text"], memory.snippets([hit], {"exquux": 1.0}, 300)[0]["text"]):
        assert got and all(x.startswith(memory.SEEN_MARK) for x in got.splitlines() if x.strip() and x != "…"), got


def test_backfill_skips_a_picture_that_has_one_and_dry_run_starts_nothing(tmp_path, monkeypatch, capsys):
    (priv := tmp_path / "private").mkdir()
    (priv / "rooms.toml").write_text('[rooms.own-room]\nchannel = "console:own"\n\n'
                                     '[rooms.her-room]\nchannel = "console:her"\nprivacy = "family"\npeople = [1001]\n')
    state = tmp_path / "state"
    old, new = picture(state, "own-room", "m-1", at=1_760_000_000.0), picture(state, "own-room", "m-3", "b.JPG", at=1_760_000_900.0)
    done = picture(state, "own-room", "m-2", at=1_760_000_500.0)
    pictures.file("own-room", done, "EX-42", "a page", ZoneInfo("UTC"))
    (old.parent / "scan.pdf").write_bytes(b"%PDF")
    picture(state, "own-room", ".transcribe-x")                                   # a tool's own temp folder
    assert pictures.pending(state / "rooms" / "own-room" / "work" / "inbox") == [old, new]   # oldest first, the filed one skipped
    monkeypatch.setattr(cli, "_control", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a dry run started something")))
    base = ["--private", str(priv), "--state", str(state)]
    assert cli.main(["pictures", "backfill", "own-room", "--dry-run", *base]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [str(old.with_name("photo.seen.txt")), str(new.with_name("b.seen.txt")),
                   "2 picture(s) in own-room with no sidecar, 1 batch(es) of 20; nothing started (--dry-run)"]
    assert cli.main(["pictures", "backfill", "own-room", "--dry-run", "--limit", "1", *base]) == 0
    assert capsys.readouterr().out.splitlines()[0] == str(old.with_name("photo.seen.txt"))
    assert not new.with_name("b.seen.txt").exists() and not old.with_name("photo.seen.txt").exists()
    assert cli.main(["pictures", "backfill", "her-room", "--dry-run", *base]) == 2
    assert capsys.readouterr().err.strip() == words.PICTURES_PERSON.format(room="her-room")


def test_backfill_runs_a_batch_at_a_time_on_the_rooms_account_its_card_and_line_in_the_machine_room(tmp_path):
    y = daemon(tmp_path, "example-room", "her-room")
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id"}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    ops = Rec()
    y.add_room("ops-room", ops)
    y.workers.launcher = units = Units()
    pics = [picture(tmp_path, "example-room", f"m-{i:02}", at=1_760_000_000.0 + i) for i in range(25)]
    pictures.file("example-room", picture(tmp_path, "example-room", "m-99", at=1_760_001_000.0), "", "a page", y.memory.tz)
    assert asyncio.run(y.control({"pictures": {"room": "her-room"}})) == {
        "ok": False, "error": words.PICTURES_PERSON.format(room="her-room")}
    r = asyncio.run(y.control({"pictures": {"room": "example-room"}}))
    assert r["ok"] and r["room"] == "ops-room" and (r["pictures"], r["batches"]) == (25, 2) and len(units.calls) == 1
    assert asyncio.run(y.control({"pictures": {"room": "example-room"}})) == {             # one chain a room at a time
        "ok": False, "error": words.PICTURES_RUNNING.format(room="example-room")}
    own = y.rooms["example-room"]._account()
    d = Path(r["staging"])
    spec = json.loads((d / "worker.json").read_text())
    assert (spec["room"], spec["bind"], spec["account"]) == ("ops-room", "example-room", own.name) and spec["id"] == r["id"] and "writes" not in spec
    assert spec["pictures"] == {"room": "example-room", "n": 1, "of": 2, "rest": [[str(p) for p in pics[:20]], [str(p) for p in pics[20:]]]}
    brief = (d / "BRIEF.md").read_text()
    assert all(f"Read {p}\n   Write {p.with_name('photo.seen.txt')}\n   its first line exactly: "
               f"{pictures.header('example-room', p, y.memory.tz)}" in brief for p in pics[:20]) and str(pics[20]) not in brief
    assert (d / "TASKS.md").read_text().splitlines()[0] == "- [ ] m-00/photo.png" and set(ops.cards) == {"ops-room"}
    props = workers.Systemd(y.state, (y.state / "rooms",)).sandbox(d, {"CLAUDE_CONFIG_DIR": str(d)})
    assert f"BindPaths=-{y.state / 'rooms' / 'example-room' / 'work'}" in props                 # the owner room's pictures
    assert not any(p.startswith("BindPaths=") and "ops-room" in p for p in props)

    def finish(folder: Path, filed: list[Path]) -> None:
        for p in filed:
            pictures.file("example-room", p, "EX-42", "a page", y.memory.tz).chmod(0o664)     # as a worker's Write leaves it
        (folder / "TASKS.md").write_text((folder / "TASKS.md").read_text().replace("- [ ]", "- [x]"))
        (folder / "REPORT.md").write_text(f"{len(filed)} filed\n")
        (folder / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    finish(d, pics[:20])
    asyncio.run(y.workers.complete(r["id"]))
    assert ops.lines == ["pictures backfill example-room: batch 1 of 2 finished clean, 20 of 20 filed; batch 2 started"]
    assert len(units.calls) == 2 and y.ledger.worker_get(r["id"])["relay"] == "skipped"       # no relay turn in any room
    assert {pictures.sidecar(p).stat().st_mode & 0o777 for p in pics[:20]} == {0o600}
    d2 = units.calls[1]["cwd"]
    assert json.loads((d2 / "worker.json").read_text())["pictures"]["n"] == 2
    finish(d2, pics[20:24])
    asyncio.run(y.workers.complete(d2.name))
    assert ops.lines[1] == "pictures backfill example-room: batch 2 of 2 finished clean, 4 of 5 filed; done"
    assert [p.name for p in pictures.pending(tmp_path / "rooms" / "example-room" / "work" / "inbox")] == ["photo.png"]
    assert y.ledger.worker_get(d2.name)["relay_note"] == "pictures backfill: its line went to the machine room"


def test_a_backfill_line_that_cannot_be_posted_is_said_so_on_the_workers_row(tmp_path):
    y = daemon(tmp_path, "example-room", "her-room")
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id"}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    ops = Rec()
    y.add_room("ops-room", ops)
    y.workers.launcher = Units()
    picture(tmp_path, "example-room", "m-00", at=1_760_000_000.0)
    r = asyncio.run(y.control({"pictures": {"room": "example-room"}}))

    async def down(room: str, text: str) -> list[str]:
        raise OSError("the channel is down")
    ops.notify = down
    d = Path(r["staging"])
    (d / "REPORT.md").write_text("0 filed\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert y.ledger.worker_get(r["id"])["relay_note"] == "pictures backfill: its line could not be posted: the channel is down"


def root_pictures(root: Path) -> list[Path]:
    """Three pictures under a folder (one in a subfolder), oldest first, beside a dot folder's picture, a film and a link."""
    (root / "sub").mkdir()
    (root / ".kept").mkdir()
    pics = []
    for i, rel in enumerate(("front.jpg", "flex.PNG", "sub/side.jpeg")):
        (p := root / rel).write_bytes(PNG)
        os.utime(p, (1_760_000_000.0 + i, 1_760_000_000.0 + i))
        pics.append(p.resolve())
    (root / ".kept" / "old.png").write_bytes(PNG)
    (root / "clip.mov").write_bytes(b"\0")
    (root / "link.png").symlink_to(pics[0])
    return pics


def test_backfill_over_a_folder_the_room_lists_is_cited_and_indexed_under_it_and_any_other_folder_is_refused(tmp_path, tmp_path_factory, capsys):
    """The owner, 2026-10-23: `yerk pictures backfill ROOM --root FOLDER` over a folder the room lists in rooms.toml (`read` or
    `also`; the case: a room's `also` carrying an older room's photos). --dry-run lists what it
    would file; a folder it does not list, one inside a listed one, or one of Yerk's own is refused; a sidecar there is cited
    under that root, indexed with its class (a file with no front matter there is private) and read behind the mark."""
    root, seen_by_read = tmp_path_factory.mktemp("gym"), tmp_path_factory.mktemp("shots")
    pics = root_pictures(root)
    (seen_by_read / "d.png").write_bytes(PNG)
    assert pictures.pending(root, root=True) == pics                       # no dot folder, film or link; oldest first
    (priv := tmp_path / "private").mkdir()
    state = tmp_path / "state"
    (state / "rooms").mkdir(parents=True)
    (priv / "rooms.toml").write_text(f'[rooms.own-room]\nchannel = "console:own"\nalso = ["{root}"]\n'
                                     f'read = ["{seen_by_read}", "{state / "rooms"}"]\n')
    (priv / "yerkd.toml").write_text(f'[memory]\nroot = "memory"\nalso = ["{root}"]\n')
    base = ["--private", str(priv), "--state", str(state)]
    assert cli.main(["pictures", "backfill", "own-room", "--root", str(root), "--dry-run", *base]) == 0
    assert capsys.readouterr().out.splitlines() == [str(pictures.sidecar(p)) for p in pics] + [
        f"3 picture(s) in {root} with no sidecar, 1 batch(es) of 20; nothing started (--dry-run)"]
    assert cli.main(["pictures", "backfill", "own-room", "--root", str(seen_by_read), "--dry-run", *base]) == 0
    assert capsys.readouterr().out.splitlines()[0] == str(seen_by_read / "d.seen.txt")
    for bad in (tmp_path_factory.mktemp("unlisted"), root / "sub", state / "rooms"):
        assert cli.main(["pictures", "backfill", "own-room", "--root", str(bad), "--dry-run", *base]) == 2
        assert capsys.readouterr().err.strip() == words.PICTURES_NOT_LISTED.format(room="own-room", folder=bad)
    assert not any(pictures.sidecar(p).exists() for p in pics)
    s = memory.settings(priv, state)
    side = pictures.file("own-room", pics[0], "EX-42 TOTAL", "the owner in front of an example mirror", s.tz)
    assert side.read_text().splitlines()[0] == f"seen in own-room, folder {root}, {pictures.header('own-room', pics[0], s.tz).split(', ', 2)[2]}"
    from yerk_ai import memindex
    memindex.Index(s.index_db, s.scope).sync()
    cite = memory.cite(s, side)
    assert cite == f"{root.name}/front.seen.txt" and str(side) in s.scope.files() and memory.file_class(side) == ("private", "")
    assert all(x.startswith(memory.SEEN_MARK) for x in memory.read(s, cite)["text"].splitlines())
    hit = next(h for h in memory.recall(s, "example mirror", 6)["hits"] if h["cite"].startswith(cite))
    assert all(x.startswith(memory.SEEN_MARK) for x in hit["text"].splitlines() if x.strip())
    assert not memory.read(s, cite, reader=memory.Reader(name="her-room", rid="her-room", owner=False))["ok"]
    (root / "notes.seen.txt").write_text("a note that is no sidecar\n")
    assert memory.is_seen(side) and not memory.is_seen(root / "notes.seen.txt")


def test_backfill_over_a_listed_root_runs_the_same_worker_path_with_no_room_folder_bound(tmp_path, tmp_path_factory):
    y = daemon(tmp_path, "example-room", "her-room")
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id"}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    ops = Rec()
    y.add_room("ops-room", ops)
    y.workers.launcher = units = Units()
    root = tmp_path_factory.mktemp("gym")
    pics = root_pictures(root)
    y.room_confs["example-room"]["also"] = [str(root)]
    other = str(tmp_path_factory.mktemp("unlisted"))
    assert asyncio.run(y.control({"pictures": {"room": "example-room", "root": other}})) == {
        "ok": False, "error": words.PICTURES_NOT_LISTED.format(room="example-room", folder=other)}
    r = asyncio.run(y.control({"pictures": {"room": "example-room", "root": str(root)}}))
    assert r["ok"] and r["room"] == "ops-room" and (r["pictures"], r["batches"]) == (3, 1) and len(units.calls) == 1
    d = Path(r["staging"])
    spec = json.loads((d / "worker.json").read_text())
    assert spec["pictures"] == {"room": "example-room", "n": 1, "of": 1, "rest": [[str(p) for p in pics]], "root": str(root)}
    assert "bind" not in spec and spec["account"] == y.rooms["example-room"]._account().name
    assert spec["writes"] == [str(root)]                       # where its sidecars go: all it may write of a closed folder (test_closed_folders.py)
    props = workers.Systemd(y.state, (y.state / "rooms",)).sandbox(d, {"CLAUDE_CONFIG_DIR": str(d)})
    assert not any(p.startswith("BindPaths=") and "example-room" in p for p in props)        # no room folder of the owner's
    brief = (d / "BRIEF.md").read_text()
    assert f"3 pictures in {root}, a folder the room reads" in brief and all(
        f"Read {p}\n   Write {pictures.sidecar(p)}\n   its first line exactly: seen in example-room, folder {p.parent}, " in brief for p in pics)
    for p in pics:
        pictures.file("example-room", p, "EX-42", "a page", y.memory.tz).chmod(0o664)          # as a worker's Write leaves it
    (d / "TASKS.md").write_text((d / "TASKS.md").read_text().replace("- [ ]", "- [x]"))
    (d / "REPORT.md").write_text("3 of 3 filed\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert ops.lines == ["pictures backfill example-room: batch 1 of 1 finished clean, 3 of 3 filed; done"]
    assert {pictures.sidecar(p).stat().st_mode & 0o777 for p in pics} == {0o600}
    assert asyncio.run(y.control({"pictures": {"room": "example-room", "root": str(root)}})) == {
        "ok": True, "room": "example-room", "pictures": 0, "line": words.PICTURES_NONE.format(room="example-room", where=root)}


MODELS = {"quick": "claude-quick-0-1", "deep": "claude-deep-0-2"}         # the install's list, made up
OWN = ("one", "claude-fable-5-1", "low")       # a batch named nothing: the room's account and model, the machine room's level


def machine(state: Path) -> tuple[Yerkd, Rec, Units]:
    """An owner room, a person's room and the machine room the cards and lines go to (a model and a level of its own), systemd
    recorded, MODELS the list. Account `one` is the room's own and rests for MODELS["deep"] alone: `two` is the one it would
    use for that model."""
    state.mkdir(exist_ok=True)
    y = daemon(state, "example-room", "her-room")
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id", "model": "claude-ops-0-3",
                                "effort": OWN[2]}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    y.add_room("ops-room", ops := Rec())
    y.workers.launcher = units = Units()
    y.models.clear()
    y.models.update(MODELS)
    y.cooldowns.fail("one", "rate_limit", lambda r: 3600.0, model=MODELS["deep"])
    return y, ops, units


def ran(folder: Path) -> tuple[tuple[str, str, str], dict]:
    """What a batch's worker runs on (account, model, level) and its job, from the worker.json the daemon wrote."""
    spec = json.loads((folder / "worker.json").read_text())
    return (spec["account"], spec["model"], spec["effort"]), spec["pictures"]


def settle(y: Yerkd, folder: Path, filed: list[Path]) -> None:
    """A batch's worker ends clean having filed `filed`, as its unit leaves it, and the daemon settles it (its hooks run)."""
    for p in filed:
        pictures.file("example-room", p, "EX-42", "a page", y.memory.tz)
    (folder / "TASKS.md").write_text((folder / "TASKS.md").read_text().replace("- [ ]", "- [x]"))
    (folder / "REPORT.md").write_text(f"{len(filed)} filed\n")
    (folder / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(folder.name))


def test_the_backfill_command_sends_each_name_it_is_given_and_todays_payload_when_none(tmp_path, monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60: sent.append(payload) or {"ok": True})
    base = ["--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]
    for named in ([], ["--account", "two", "--model", "deep", "--effort", "high"], ["--account", "two"], ["--model", " deep "],
                  ["--effort", "high"], ["--limit", "3", "--effort", ""]):
        assert cli.main(["pictures", "backfill", "example-room", *named, *base]) == 0
    assert json.dumps(sent[0]) == '{"pictures": {"room": "example-room", "limit": 0}}'                  # as before, byte for byte
    assert sent[1:] == [{"pictures": {"room": "example-room", "limit": 0, "account": "two", "model": "deep", "effort": "high"}},
                        {"pictures": {"room": "example-room", "limit": 0, "account": "two"}},
                        {"pictures": {"room": "example-room", "limit": 0, "model": "deep"}},
                        {"pictures": {"room": "example-room", "limit": 0, "effort": "high"}},
                        {"pictures": {"room": "example-room", "limit": 3}}]
    sub = next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction))
    said = {a.dest: a.help for a in sub.choices["pictures"]._actions}
    assert (said["account"], said["model"], said["effort"]) == (
        "the account its workers run on (default: the one the room would use for the model)",
        "the model its workers run on, an alias or full id on the install's list (default: the room's own)",
        "the thinking level its workers run at, one of low, medium, high, xhigh, max (default [workers], else the machine room's)")
    top = next(a.help for a in sub._choices_actions if a.dest == "pictures")
    assert top.startswith("backfill: every picture in an owner room's inbox with no NAME.seen.txt gets one, read by Yerk workers on "
                          "the room's own account and model unless it names others, 20 a batch,") and top.endswith("(needs a running yerkd)")


def test_the_names_change_nothing_for_a_persons_room_or_a_dry_run(tmp_path, monkeypatch, capsys):
    (priv := tmp_path / "private").mkdir()
    (priv / "rooms.toml").write_text('[rooms.own-room]\nchannel = "console:own"\n\n'
                                     '[rooms.her-room]\nchannel = "console:her"\nprivacy = "family"\npeople = [1001]\n')
    state = tmp_path / "state"
    pic = picture(state, "own-room", "m-1")
    monkeypatch.setattr(cli, "_control", lambda *a, **k: (_ for _ in ()).throw(AssertionError("it started something")))
    base, named = ["--private", str(priv), "--state", str(state)], ["--account", "two", "--model", "deep", "--effort", "high"]
    assert cli.main(["pictures", "backfill", "her-room", "--account", "two", *base]) == 2
    assert capsys.readouterr().err.strip() == words.PICTURES_PERSON.format(room="her-room")
    assert cli.main(["pictures", "backfill", "own-room", "--dry-run", *named, *base]) == 0
    assert capsys.readouterr().out.splitlines() == [
        str(pictures.sidecar(pic)), "1 picture(s) in own-room with no sidecar, 1 batch(es) of 20; nothing started (--dry-run)"]
    assert not pictures.sidecar(pic).exists()
    y, ops, units = machine(tmp_path / "d")
    picture(y.state, "her-room", "m-1")
    assert asyncio.run(y.control({"pictures": {"room": "her-room", "account": "two"}})) == {
        "ok": False, "error": words.PICTURES_PERSON.format(room="her-room")}
    assert units.calls == [] and ops.lines == ops.cards == [] and y.ledger.workers() == []


def test_a_backfill_given_an_account_a_model_and_a_level_runs_its_next_batch_on_the_same_three(tmp_path):
    y, ops, units = machine(tmp_path)
    pics = [picture(tmp_path, "example-room", f"m-{i:02}", at=1_760_000_000.0 + i) for i in range(25)]
    r = asyncio.run(y.control({"pictures": {"room": "example-room", "account": "two", "model": "Deep", "effort": "max"}}))
    given = {"account": "two", "model": MODELS["deep"], "effort": "max"}                  # an alias made its full id, as a job's
    assert r["ok"] and (r["account"], r["model"], r["effort"]) == ("two", MODELS["deep"], "max")
    assert ran(Path(r["staging"])) == (("two", MODELS["deep"], "max"), {
        "room": "example-room", "n": 1, "of": 2, "rest": [[str(p) for p in pics[:20]], [str(p) for p in pics[20:]]], **given})
    settle(y, Path(r["staging"]), pics[:20])
    assert ops.lines == ["pictures backfill example-room: batch 1 of 2 finished clean, 20 of 20 filed; batch 2 started"]
    assert len(units.calls) == 2 and ran(units.calls[1]["cwd"]) == (("two", MODELS["deep"], "max"), {
        "room": "example-room", "n": 2, "of": 2, "rest": [[str(p) for p in pics[20:]]], **given})


def test_each_name_alone_moves_its_own_value_only_and_none_starts_and_files_the_job_as_before(tmp_path):
    for i, (named, runs, kept) in enumerate((
            ({"account": "two"}, ("two", OWN[1], OWN[2]), {"account": "two"}),                  # the room's own model
            ({"model": "deep"}, ("two", MODELS["deep"], OWN[2]), {"model": MODELS["deep"]}),     # the account the room uses for it
            ({"model": MODELS["quick"]}, ("one", MODELS["quick"], OWN[2]), {"model": MODELS["quick"]}),   # a full id as it is
            ({"effort": "max"}, ("one", OWN[1], "max"), {"effort": "max"}),
            ({}, OWN, {}))):
        y, ops, units = machine(tmp_path / str(i))
        pic = picture(y.state, "example-room", "m-1")
        assert (y.rooms["example-room"]._account(OWN[1]).name, y.rooms["example-room"]._account(MODELS["deep"]).name) == ("one", "two")
        r = asyncio.run(y.control({"pictures": {"room": "example-room", **named}}))
        assert r["ok"] and ran(Path(r["staging"])) == (runs, {"room": "example-room", "n": 1, "of": 1, "rest": [[str(pic)]], **kept})
        assert list(ran(Path(r["staging"]))[1]) == ["room", "n", "of", "rest", *kept] and len(units.calls) == 1


def test_a_job_an_older_daemon_wrote_with_none_of_the_three_goes_on_on_the_rooms_own_account_and_model(tmp_path):
    y, ops, units = machine(tmp_path)
    pics = [picture(tmp_path, "example-room", f"m-{i:02}", at=1_760_000_000.0 + i) for i in range(21)]
    r = asyncio.run(y.control({"pictures": {"room": "example-room", "account": "two", "model": "deep", "effort": "max"}}))
    assert ran(Path(r["staging"]))[0] == ("two", MODELS["deep"], "max")
    spec = json.loads((d := Path(r["staging"]) / "worker.json").read_text())
    spec["pictures"] = {k: v for k, v in spec["pictures"].items() if k not in ("account", "model", "effort")}   # as one wrote it
    d.write_text(json.dumps(spec, indent=1))
    settle(y, d.parent, pics[:20])
    assert ops.lines == ["pictures backfill example-room: batch 1 of 2 finished clean, 20 of 20 filed; batch 2 started"]
    assert ran(units.calls[1]["cwd"]) == (OWN, {"room": "example-room", "n": 2, "of": 2, "rest": [[str(pics[20])]]})


def test_an_account_a_model_or_a_level_that_is_not_there_is_refused_with_the_list_and_nothing_starts_or_is_posted(
        tmp_path, monkeypatch, capsys):
    refused = {"account": "no account 'nosuch'; accounts: one, two",
               "model": "not on the list: nosuch\nthe list: quick (Quick 0.1), deep (Deep 0.2)",
               "effort": "no effort level 'nosuch'; levels: low, medium, high, xhigh, max"}
    for kind, good in (("account", "two"), ("model", "deep"), ("effort", "high")):
        error = refused[kind]
        y, ops, units = machine(tmp_path / kind)
        picture(y.state, "example-room", "m-1")
        monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60, y=y: asyncio.run(y.control(payload)))
        base = ["pictures", "backfill", "example-room", "--private", str(EXAMPLE_PRIVATE), "--state", str(y.state)]
        assert cli.main([*base, f"--{kind}", "nosuch"]) == 1
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is False and out["error"] == error
        assert y.ledger.workers() == [] and y.workers.live == {} and units.calls == [] and ops.lines == ops.cards == []
        assert cli.main([*base, f"--{kind}", good]) == 0 and len(units.calls) == 1     # no chain was left: it starts at once
        assert json.loads(capsys.readouterr().out)[kind] == MODELS.get(good, good)
    assert asyncio.run(y.tool_settings("example-room", "nosuch", ""))["line"] == refused["model"]     # as the model command says it


def test_a_run_of_three_batches_is_on_what_its_first_was_given_at_every_batch(tmp_path):
    y, ops, units = machine(tmp_path)
    pics = [picture(tmp_path, "example-room", f"m-{i:02}", at=1_760_000_000.0 + i) for i in range(45)]
    r = asyncio.run(y.control({"pictures": {"room": "example-room", "account": "two", "model": "quick", "effort": "max"}}))
    given = {"account": "two", "model": MODELS["quick"], "effort": "max"}          # none of the three is the room's own
    settle(y, Path(r["staging"]), pics[:20])
    settle(y, Path(units.calls[1]["cwd"]), pics[20:40])
    assert ops.lines == ["pictures backfill example-room: batch 1 of 3 finished clean, 20 of 20 filed; batch 2 started",
                         "pictures backfill example-room: batch 2 of 3 finished clean, 20 of 20 filed; batch 3 started"]
    assert len(units.calls) == 3
    for n, call in enumerate(units.calls, 1):          # the third is started by the second's end, from the second's own job
        assert ran(Path(call["cwd"])) == (("two", MODELS["quick"], "max"), {
            "room": "example-room", "n": n, "of": 3, "rest": [[str(p) for p in pics[a:a + 20]] for a in range(20 * (n - 1), 45, 20)],
            **given})


def test_a_name_given_alone_holds_at_the_next_batch_and_a_blank_one_names_nothing(tmp_path):
    for i, (named, runs, kept) in enumerate((
            ({"account": "two"}, ("two", OWN[1], OWN[2]), {"account": "two"}),
            ({"model": "quick"}, ("one", MODELS["quick"], OWN[2]), {"model": MODELS["quick"]}),
            ({"effort": "max"}, ("one", OWN[1], "max"), {"effort": "max"}),
            ({"account": " ", "model": "", "effort": "  "}, OWN, {}))):          # as a hand-made request might send them
        y, ops, units = machine(tmp_path / str(i))
        pics = [picture(y.state, "example-room", f"m-{j:02}", at=1_760_000_000.0 + j) for j in range(21)]
        r = asyncio.run(y.control({"pictures": {"room": "example-room", **named}}))
        assert r["ok"] and ran(Path(r["staging"])) == (runs, {
            "room": "example-room", "n": 1, "of": 2, "rest": [[str(p) for p in pics[:20]], [str(pics[20])]], **kept})
        settle(y, Path(r["staging"]), pics[:20])
        assert len(units.calls) == 2 and ran(Path(units.calls[1]["cwd"])) == (runs, {
            "room": "example-room", "n": 2, "of": 2, "rest": [[str(pics[20])]], **kept})


def test_a_named_account_that_rests_for_the_model_is_still_the_one_its_batch_runs_on(tmp_path):
    y, ops, units = machine(tmp_path)
    pic = picture(y.state, "example-room", "m-1")
    assert y.rooms["example-room"]._account(MODELS["deep"]).name == "two"       # `one` rests for it: the room itself would move
    r = asyncio.run(y.control({"pictures": {"room": "example-room", "account": "one", "model": "deep"}}))
    assert r["ok"] and ran(Path(r["staging"])) == (("one", MODELS["deep"], OWN[2]), {
        "room": "example-room", "n": 1, "of": 1, "rest": [[str(pic)]], "account": "one", "model": MODELS["deep"]})
    assert len(units.calls) == 1          # it starts where it was told, and fails there if the account cannot run it: never moved


def test_a_moved_rooms_own_saved_files_are_the_one_root_the_private_layer_lends(tmp_path, capsys):
    """attachments-root (2026-10-24): `--root` takes <layer>/NAME-attachments, where `yerk room add NAME` saved the old chat's
    files, for the room NAME-on-yerk when its `also` lists it; never unlisted, never another room's from the same `also`,
    and no other folder of the private layer or the state (the memory root, its day logs, the state, a layer kept in it)."""
    priv, state = tmp_path / "private", tmp_path / "state"
    for d in (priv / "desk" / "sports-attachments", priv / "desk" / "chess-attachments", priv / "memory" / "daily",
              kept := state / "kept" / "kept-attachments"):
        d.mkdir(parents=True)
    own, other = (priv / "desk" / "sports-attachments").resolve(), (priv / "desk" / "chess-attachments").resolve()
    (own / "1003-photo.png").write_bytes(PNG)
    conf = {"privacy": "owner", "layer": "desk", "also": [str(own), str(other), "memory", "memory/daily", str(state)]}
    assert pictures.root_of(priv, state, "sports-on-yerk", conf, str(own)) == own
    assert pictures.root_of(priv, state, "chess-on-yerk", conf, str(other)) == other              # its own, from the same also
    for bad in (other, priv / "memory", priv / "memory" / "daily", state):
        assert pictures.root_of(priv, state, "sports-on-yerk", conf, str(bad)) is None
    assert pictures.root_of(priv, state, "sports-on-yerk", {**conf, "also": [str(other)]}, str(own)) is None      # not listed
    assert pictures.root_of(priv, state, "kept-on-yerk", {"layer": str(state / "kept"), "also": [str(kept)]}, str(kept)) is None
    (priv / "rooms.toml").write_text(f'[rooms.sports-on-yerk]\nchannel = "console:sports"\nlayer = "desk"\nalso = ["{own}", "{other}"]\n')
    base = ["--private", str(priv), "--state", str(state), "--dry-run"]
    assert cli.main(["pictures", "backfill", "sports-on-yerk", "--root", str(own), *base]) == 0
    assert capsys.readouterr().out.splitlines() == [str(pictures.sidecar(own / "1003-photo.png")),
                                                   f"1 picture(s) in {own} with no sidecar, 1 batch(es) of 20; nothing started (--dry-run)"]
    for cmd in ("pictures", "files"):                           # the same one line as any folder it does not list
        assert cli.main([cmd, "backfill", "sports-on-yerk", "--root", str(other), *base]) == 2
        assert capsys.readouterr().err.strip() == words.PICTURES_NOT_LISTED.format(room="sports-on-yerk", folder=other)


def test_a_recordings_transcript_in_a_listed_folder_is_indexed_and_the_recording_is_not(tmp_path):
    """attachments-root (2026-10-24): NAME.transcript.txt, what transcribe.py writes beside a recording, is a sidecar kind of a
    listed folder as a picture's seen file is, so a recording a moved room brought is recalled once it is transcribed; the
    recording itself is never indexed."""
    from yerk_ai import memindex
    (root := tmp_path / "sports-attachments").mkdir()
    (ogg := root / "1004-voice.ogg").write_bytes(b"OggS" + b"\0" * 32)
    (said := root / "1004-voice.transcript.txt").write_text("1004-voice.ogg, 0.2 min, checked\nthe example drill runs at nine\n")
    (priv := tmp_path / "private").mkdir()
    (priv / "yerkd.toml").write_text(f'[memory]\nroot = "memory"\nalso = ["{root}"]\n')
    s = memory.settings(priv, tmp_path / "state")
    assert str(said) in s.scope.files() and str(ogg) not in s.scope.files()
    memindex.Index(s.index_db, s.scope).sync()
    assert any(h["cite"].startswith(f"{root.name}/1004-voice.transcript.txt") for h in memory.recall(s, "example drill nine", 6)["hits"])


# logins-notes-doctor (2026-11-20, need 127's deeper check): the owner sent a room a login as screenshots, and `seen` told
# it to file every word on a picture verbatim, a password too. Each value is a placeholder (decision 22), a key built here.
SAVED = "pw-Fake-9-Qx7Zk2Wd"                       # a saved login's password: 18 characters, digits and symbols in it
SHORT, PLAIN = "Fake7pw", "Placeholdr"             # saved too: 7 characters with a digit, 10 letters
SHAPED = {"password line": "the example wifi password is Exa-mple9!", "key": "the example key sk-ant-" + "Exampl3Key" * 3,
          "token line": "token: " + "abcd1234" * 3}
LEFT = {k: line.rsplit(" ", 1)[0] + " " + words.LEFT_OUT for k, line in SHAPED.items()}
CODE = "your verification code is 482913"


def filed(y, pic: Path, calls: list[tuple[str, str]]) -> list[tuple[dict, str | None]]:
    """Each (text, shows) through `seen` in turn, with the picture's note as it stands after it (None while there is none)."""
    side, out = pictures.sidecar(pic), list[tuple[dict, str | None]]()
    for text, shows in calls:
        out.append((asyncio.run(y.tool_seen("example-room", str(pic), text, shows)), side.read_text() if side.exists() else None))
    return out


def y2_run(y, pic: Path) -> list[tuple[dict, str | None]]:
    """Y2's calls: each shape on line 2 of `text`, a password line on line 2 of `shows`, each shape again with [left out] in
    the value's place, then a one-time code."""
    return filed(y, pic, [(f"EX-42 TOTAL 1,250 sf\n{line}\nRiley: works for me", "a sign-in page") for line in SHAPED.values()]
                 + [("EX-42", f"a sign-in page\n{SHAPED['password line']}")]
                 + [(f"EX-42 TOTAL 1,250 sf\n{line}\nRiley: works for me", "a sign-in page") for line in LEFT.values()]
                 + [(f"EX-42\n{CODE}", "a text message")])


def signed(tmp_path: Path, monkeypatch, *passwords: str) -> tuple[Yerkd, list]:
    """test_logins' daemon, its private folder in the test's own, each password saved by the owner's /login as example-N."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    y.private = tmp_path / "private"
    dc, _, _ = wire(y)
    return y, [login(dc, "login", name=f"example-{i}", site="example.com", user="example-user", password=pw)
               for i, pw in enumerate(passwords)]


def y3_run(y, pic: Path) -> list[tuple[dict, str | None]]:
    """Y3's calls: the saved password glued into a line of `text`, then into a line of `shows`, no shape around it; then
    each short or plain saved password on a line of `text`."""
    return filed(y, pic, [(f"EX-42\nsigned in as example-user with{SAVED}today", "a sign-in page"),
                          ("EX-42", f"a sign-in page\nits field shows ab{SAVED}cd")]
                 + [(f"EX-42\nthe sign reads {weak}", "a sign") for weak in (SHORT, PLAIN)])


def test_y1_the_seen_tools_description_and_the_backfill_rule_carry_the_same_left_out_clause(tmp_path):
    """Y1: a room filing a picture's words was told to keep every word verbatim, in the tool's description and in the
    backfill's rule; both now carry one clause, the same words, and the module says it too."""
    clause = "except a password, a passphrase, a key or a token it shows, which is written [left out] in its place, never its value"
    assert words.SEEN_LEFT_OUT == clause and words.LEFT_OUT == "[left out]"
    y = daemon(tmp_path)
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    said = " ".join(str(tools["seen"].description).split())
    brief = " ".join(pictures.brief("example-room", [], ZoneInfo("UTC"), 1, 1).split())
    assert ("`text` every word on it, verbatim, in reading order (a chat screenshot keeps who said what as shown), " + clause + ";") in said
    assert ("every word visible on the picture, verbatim, in reading order, its line breaks kept, " + clause + ";") in brief
    assert "SEEN_LEFT_OUT" not in said and "is written [left out] in its place, never" in " ".join(str(pictures.__doc__).split())


def test_y2_seen_refuses_a_password_line_a_key_or_a_token_line_by_its_number_and_files_it_with_left_out_in_its_place(tmp_path):
    """Y2: a line of `text` or `shows` holding a password line, a key's shape or a token line (doctor.SECRETS) is refused
    before anything is written, the answer naming the line's number, its kind and [left out]; the same words with [left
    out] in the value's place are filed, and a one-time code is filed as it is (it works once; the doctor says it apart)."""
    y = daemon(tmp_path)
    got = y2_run(y, picture(tmp_path, "example-room", "m-1"))
    kinds = [*SHAPED, "password line"]
    assert [r for r, _ in got[:4]] == [{"ok": False, "error": words.SEEN_SECRET.format(n=2, part=part, kind=k)}
                                       for k, part in zip(kinds, ("text", "text", "text", "shows"))]
    assert all("line 2 of" in r["error"] and f"({k})" in r["error"] and "[left out]" in r["error"] for (r, _), k in zip(got, kinds))
    assert [note for _, note in got[:4]] == [None] * 4                        # refused before anything is written
    for (r, note), line in zip(got[4:7], LEFT.values()):
        assert r["ok"] and note is not None and note.splitlines()[1:4] == ["EX-42 TOTAL 1,250 sf", line, "Riley: works for me"]
    r, note = got[7]
    assert r["ok"] and note is not None and note.splitlines()[1:3] == ["EX-42", CODE]


def test_y3_a_saved_logins_password_anywhere_on_a_line_of_text_or_shows_is_refused_and_a_short_or_plain_one_is_not_looked_for(
        tmp_path, monkeypatch):
    """Y3: with logins saved through /login in the test's own daemon, a line of `text` or of `shows` holding one's password,
    no shape around it, is refused as a shape is. A saved password of 7 characters with a digit, and one of 10 letters,
    are not looked for: a short or plain word would be found in ordinary text (a name, a word on a sign) and refuse a
    picture that holds no secret, so a note holding either is filed."""
    y, said = signed(tmp_path, monkeypatch, SAVED, SHORT, PLAIN)
    assert [s[0][1].startswith(words.DONE) for s in said] == [True] * 3
    got = y3_run(y, picture(tmp_path, "example-room", "m-1"))
    assert [r for r, _ in got[:2]] == [{"ok": False, "error": words.SEEN_SECRET.format(n=2, part=part, kind="saved password")}
                                       for part in ("text", "shows")]
    assert [note for _, note in got[:2]] == [None, None]
    for (r, note), weak in zip(got[2:], (SHORT, PLAIN)):
        assert r["ok"] and note is not None and f"the sign reads {weak}" in note


# The picture tool (pictures-lend): a picture made from words, or one of a room's edited, by the box's own image tool, which
# the daemon runs and lends. Every call here runs a FAKE `openclaw`, named by YERK_OPENCLAW or first on PATH: never the real one.
LENT = "mcp__yerk__picture"
ASKED = "a red kite over a quiet beach"               # a made-up prompt
MADE = b"\x89PNG\r\n\x1a\n" + b"lent picture"           # what the fake writes at its --output
NO_SHELL = 'tools = ["Read", "Grep", "Glob"]\n'         # a person's room as one is made: no shell
OPENCLAW_FAKE = """import json, os, sys, time
from pathlib import Path
a = sys.argv[1:]
def opt(k):
    return a[a.index(k) + 1] if k in a else None
src = opt("--file")
with Path(__file__).with_name("calls.jsonl").open("a") as f:
    f.write(json.dumps({"argv": a, "file": Path(src).read_bytes().hex() if src else None}) + "\\n")
how, (provider, _, model) = os.environ.get("FAKE_PICTURE", "ok"), opt("--model").partition("/")
if how == "slow":
    time.sleep(8)
if how == "fail":
    print(json.dumps({"ok": False, "capability": "image." + a[2], "provider": provider, "model": model,
                      "error": "quota exceeded for this key\\nthe rest of its trace"}))
    sys.exit(1)
out = Path(opt("--output"))
out.write_bytes(bytes.fromhex("MADE_HEX"))
env = {"ok": True, "capability": "image." + a[2], "transport": "local", "provider": provider, "model": model, "attempts": [],
       "outputs": [{"path": str(out), "mimeType": "image/png", "size": out.stat().st_size}]}
if how == "priced":
    env["usd"] = 0.039
print(json.dumps(env))
"""


class Kept(ConsoleChannel):
    """A room that keeps what Yerk posted in it: each file sent, with its bytes as they were sent, and each notice line."""

    def __init__(self) -> None:
        super().__init__()
        self.files: list[tuple[Path, bytes]] = []
        self.lines: list[str] = []

    async def send_file(self, room: str, path: Path, caption: str = "", key: str | None = None, inbound: str = "") -> list[str]:
        self.files.append((path.resolve(), path.read_bytes()))
        return await super().send_file(room, path, caption, key, inbound)

    async def notify(self, room: str, text: str) -> list[str]:
        self.lines.append(text)
        return await super().notify(room, text)


def lent_fake(tmp_path: Path, monkeypatch, how: str = "ok", on_path: bool = False) -> Path:
    """The fake `openclaw`, a Python script: YERK_OPENCLAW names it, or (`on_path`) it is the `openclaw` first on PATH.
    Each run's argv and the bytes of its --file go into calls.jsonl beside it, the file returned; FAKE_PICTURE says how it
    answers (ok, priced, fail, slow)."""
    (d := tmp_path / "fakebin").mkdir(exist_ok=True)
    (exe := d / "openclaw").write_text(f"#!{sys.executable}\n" + OPENCLAW_FAKE.replace("MADE_HEX", MADE.hex()))
    exe.chmod(0o755)
    if on_path:
        monkeypatch.delenv(pictures.OPENCLAW, raising=False)
        monkeypatch.setenv("PATH", f"{d}{os.pathsep}{os.environ.get('PATH', '')}")
    else:
        monkeypatch.setenv(pictures.OPENCLAW, str(exe))
    monkeypatch.setenv("FAKE_PICTURE", how)
    return d / "calls.jsonl"


def calls(log: Path) -> list[dict]:
    return whole(log)


def lent_room(y: Yerkd, room: str) -> Kept:
    y.add_room(room, ch := Kept()).inflight = [Inbound("m-1", "owner", "a placeholder message")]
    return ch


def lent(y: Yerkd, room: str, prompt: str, file: str = "", model: str = "") -> dict:
    """A call of the room's own session, made for who the room answers (the token check's audience)."""
    return asyncio.run(y.tool_picture(room, prompt, file, model, made=audience(room, y.room_confs[room])))


def rows(y: Yerkd) -> list[dict]:
    return y.ledger._select("SELECT room, tool, engine, usd, note FROM spend ORDER BY id", ())


def not_made(why: str, model: str = pictures.MODEL if hasattr(pictures, "MODEL") else "") -> str:
    return f"{words.NOT_DONE} {words.PICTURE_NOT_MADE.format(model=model, why=why)}"


def test_t1_a_picture_asked_for_runs_the_box_image_tool_into_the_rooms_own_folder_and_is_posted_in_the_room(tmp_path, monkeypatch):
    """T1: a generate call runs the box's image tool (the fake) from the daemon with the room's prompt, the default model,
    --json and an --output inside the room's own folder (a scratch folder there, never its work folder by path), and the
    picture is posted in the room by the send tool's own path from its work/pictures/; YERK_OPENCLAW names the program, and
    with none, `openclaw` on PATH runs."""
    log = lent_fake(tmp_path, monkeypatch)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    ch, own = lent_room(y, "example-room"), (tmp_path / "rooms" / "example-room").resolve()
    r = lent(y, "example-room", ASKED)
    [call] = calls(log)
    a = call["argv"]
    assert a[:3] == ["infer", "image", "generate"] and a[a.index("--prompt") + 1] == ASKED and a[-1] == "--json" and "--file" not in a
    assert a[a.index("--model") + 1] == pictures.MODEL == "google/gemini-3.1-flash-image"
    out = Path(a[a.index("--output") + 1])
    assert out.is_relative_to(own) and not out.is_relative_to(own / "work") and out.suffix == ".png" and not out.parent.exists()
    [(sent, data)] = ch.files
    assert sent.parent == own / "work" / pictures.MADE and sent.name == out.name and data == MADE and ch.lines == []
    assert r == {"ok": True, "file": str(tmp_path / "rooms" / "example-room" / "work" / pictures.MADE / out.name), "model": pictures.MODEL,
                 "message_ids": r["message_ids"], "next": words.PICTURE_POSTED.format(model=pictures.MODEL)} and len(r["message_ids"]) == 1
    lent_fake(tmp_path, monkeypatch, on_path=True)          # no YERK_OPENCLAW: `openclaw` on PATH
    assert lent(y, "example-room", ASKED)["ok"] and len(calls(log)) == 2 and len(ch.files) == 2


def test_t2_an_edit_sends_a_copy_of_the_rooms_own_picture_and_refuses_a_path_outside_its_work_folder(tmp_path, monkeypatch):
    """T2: an edit runs `image edit` with --file of the room's picture, read through its held folder and copied into the
    scratch folder in the room's own folder, so the tool never reads the room's work folder by path; a picture outside the
    room's work folder (elsewhere, another room's, a link in it to elsewhere) is refused, nothing run, paid or written."""
    log = lent_fake(tmp_path, monkeypatch)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    ch, own = lent_room(y, "example-room"), (tmp_path / "rooms" / "example-room").resolve()
    mine = picture(tmp_path, "example-room", "m-7")
    r = lent(y, "example-room", "make the sky purple", str(mine))
    [call] = calls(log)
    a = call["argv"]
    src = Path(a[a.index("--file") + 1])
    assert a[:3] == ["infer", "image", "edit"] and a[a.index("--prompt") + 1] == "make the sky purple" and a[-1] == "--json"
    assert src.name == "photo.png" and src.is_relative_to(own) and not src.is_relative_to(own / "work") and bytes.fromhex(call["file"]) == PNG
    assert r["ok"] and [d for _, d in ch.files] == [MADE] and mine.read_bytes() == PNG
    (elsewhere := tmp_path / "elsewhere.png").write_bytes(PNG)
    (link := own / "work" / "inbox" / "m-9" / "link.png").parent.mkdir(parents=True)
    link.symlink_to(elsewhere)
    for bad in (elsewhere, picture(tmp_path, "other-room", "m-8"), link):
        got = lent(y, "example-room", "make the sky purple", str(bad))
        assert got == {"ok": False, "error": words.PICTURE_NOT_HERE.format(name=bad.resolve().name)}, bad
    assert len(calls(log)) == 1 and len(ch.files) == 1 and len(rows(y)) == 1 and ch.lines == []


def test_t3_a_room_with_people_and_no_pictures_switch_has_no_picture_tool_and_the_daemon_refuses_it(tmp_path, monkeypatch):
    """T3: a room with people whose rooms.toml says nothing of pictures: the tool is off its allow, and its call is refused
    by the daemon itself, nothing run, paid, written or posted."""
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL)
    y = Yerkd(private, state)
    assert LENT not in y.spec_for("family-room").settings["permissions"]["allow"]
    log, ch = lent_fake(tmp_path, monkeypatch), lent_room(y, "family-room")
    assert lent(y, "family-room", ASKED) == {"ok": False, "error": words.PICTURE_OFF}
    assert calls(log) == [] and ch.files == [] and ch.lines == [] and rows(y) == []


def test_t4_pictures_true_on_a_room_with_people_turns_the_tool_on(tmp_path, monkeypatch):
    """T4: `pictures = true` on that room: the tool is on its allow, and a call runs and posts the picture there."""
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + "pictures = true\n")
    y = Yerkd(private, state)
    assert LENT in y.spec_for("family-room").settings["permissions"]["allow"]
    log, ch = lent_fake(tmp_path, monkeypatch), lent_room(y, "family-room")
    assert lent(y, "family-room", ASKED)["ok"] and len(calls(log)) == 1 and [d for _, d in ch.files] == [MADE]


def test_t5_an_owner_room_with_no_switch_has_the_tool_and_pictures_false_takes_it_off(tmp_path, monkeypatch):
    """T5: an owner room whose rooms.toml says nothing of pictures has the tool on its allow and its call runs; the same
    room with `pictures = false` has it off its allow and refused at the call."""
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL)
    y = Yerkd(private, state)
    assert LENT in y.spec_for("work-room").settings["permissions"]["allow"]
    log, ch = lent_fake(tmp_path, monkeypatch), lent_room(y, "work-room")
    assert lent(y, "work-room", ASKED)["ok"] and len(calls(log)) == 1 and len(ch.files) == 1
    y.room_confs["work-room"]["pictures"] = False
    assert LENT not in y.spec_for("work-room").settings["permissions"]["allow"]
    assert lent(y, "work-room", ASKED) == {"ok": False, "error": words.PICTURE_OFF} and len(calls(log)) == 1


def test_t6_every_run_writes_its_spend_row_first_and_a_row_that_cannot_be_written_stops_the_run_before_it_starts(tmp_path, monkeypatch):
    """T6: each run's spend row is written before the tool runs and set after to what came back (the room, the provider
    and model as it ran, generate or edit, the bytes back, ok, the price the envelope states or `price not stated`); a ledger
    that cannot write the row stops the call before the tool runs, and the room is told in one line. The room's card row
    for the call names the model, its own id whole at phone width."""
    log = lent_fake(tmp_path, monkeypatch)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    ch, seen, real = lent_room(y, "example-room"), [], y.ledger.spend

    def spy(row_id: int = 0, **row) -> int:               # each write, with how many runs the tool had made by then
        seen.append((bool(row_id), len(calls(log))))
        return real(row_id, **row)
    monkeypatch.setattr(y.ledger, "spend", spy)
    assert lent(y, "example-room", ASKED)["ok"]
    monkeypatch.setenv("FAKE_PICTURE", "priced")
    assert lent(y, "example-room", "make the sky purple", str(picture(tmp_path, "example-room", "m-7")), "openai/gpt-image-2")["ok"]
    assert seen == [(False, 0), (True, 1), (False, 1), (True, 2)]
    assert rows(y) == [{"room": "example-room", "tool": "picture", "engine": "google/gemini-3.1-flash-image", "usd": None,
                        "note": f"generate, {len(MADE)} bytes, ok, price not stated"},
                       {"room": "example-room", "tool": "picture", "engine": "openai/gpt-image-2", "usd": 0.039,
                        "note": f"edit, {len(MADE)} bytes, ok, US$0.0390"}]

    def broken(row_id: int = 0, **row) -> int:
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(y.ledger, "spend", broken)
    for args, row in (({"prompt": ASKED}, "drawing with gemini-3.1-flash-image"),
                      ({"prompt": "make the sky purple", "file": "/x/photo.png", "model": "openai/gpt-image-2"}, "editing with gpt-image-2")):
        assert card.Row(LENT, card.step(LENT, args)).line() == f"{words.WORKING} {row}"
    line = not_made(words.PICTURE_NO_ROW)
    assert line == ("\N{LARGE RED CIRCLE} the picture was not made with google/gemini-3.1-flash-image: its row in the ledger "
                    "could not be written, so nothing was asked for")
    assert lent(y, "example-room", ASKED) == {"ok": False, "error": line, "told": True}
    assert len(calls(log)) == 2 and len(ch.files) == 2 and ch.lines == [line] and len(rows(y)) == 2


def test_t7_a_run_that_fails_or_times_out_says_one_plain_line_in_the_room_and_its_row_holds_the_error(tmp_path, monkeypatch):
    """T7: the tool failing (its envelope's error, first line), running past the limit (stopped there), or not on the
    machine at all: one plain line in the room naming the model and why, the same in the tool's answer, nothing posted,
    and the run's spend row holding the error."""
    log = lent_fake(tmp_path, monkeypatch, "fail")
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    ch = lent_room(y, "example-room")
    failed = not_made("quota exceeded for this key")
    assert failed == "\N{LARGE RED CIRCLE} the picture was not made with google/gemini-3.1-flash-image: quota exceeded for this key"
    assert lent(y, "example-room", ASKED) == {"ok": False, "error": failed, "told": True} and ch.lines == [failed]
    monkeypatch.setenv("FAKE_PICTURE", "slow")
    monkeypatch.setattr(pictures, "SECONDS", 1)
    began: list[float] = []                                                # the run's second, from the call's own line on
    timed_from(monkeypatch, lambda p: len(calls(log)) > 1 and not began.append(time.monotonic()))
    got = lent(y, "example-room", ASKED)
    slow = not_made(words.PICTURE_SLOW.format(seconds=1))
    assert slow == "\N{LARGE RED CIRCLE} the picture was not made with google/gemini-3.1-flash-image: the image tool did not answer in 1 s, so it was stopped"
    assert time.monotonic() - began[0] < 6 and got == {"ok": False, "error": slow, "told": True} and ch.lines == [failed, slow]
    monkeypatch.setenv(pictures.OPENCLAW, str(tmp_path / "no-such-program"))
    gone = not_made(words.PICTURE_NO_TOOL.format(program="no-such-program"))
    assert lent(y, "example-room", ASKED) == {"ok": False, "error": gone, "told": True} and ch.lines == [failed, slow, gone]
    assert len(calls(log)) == 2 and ch.files == []
    assert [x["note"] for x in rows(y)] == ["generate, 0 bytes, quota exceeded for this key, price not stated",
                                            "generate, 0 bytes, the image tool did not answer in 1 s, so it was stopped, price not stated",
                                            "generate, 0 bytes, the box's image tool (no-such-program) is not on this machine, price not stated"]


def test_t8_a_room_asked_for_a_picture_hears_the_pictures_entry_on_where_the_box_has_its_image_tool(tmp_path, monkeypatch):
    """T8: a room message asking for a picture gets the pictures entry (built, tier key, its key OpenClaw's own config), on
    where OpenClaw is set up (its config file, looked at, never read) and `openclaw` is on the daemon's PATH (the stand-in
    every test has), whole under the recall cap; with no OpenClaw config it needs OpenClaw, and with no program either it
    says the program is not on this machine. A room asked for a photo edit hears that pictures ships part of it."""
    (setup := tmp_path / "openclaw.json").write_text("{}\n")
    monkeypatch.setenv("OPENCLAW_CONFIG_PATH", str(setup))
    y, tab = Yerkd(EXAMPLE_PRIVATE, tmp_path), abilities.manifest()
    found = abilities.asked("can you make me a picture", y.memory, tab)
    ab = tab["pictures"]
    assert [e["key"] for e in found] == ["pictures"] and ab["state"] == "built" and ab["tier"] == "key"
    assert ab["keys"] == ab["programs"] == ["openclaw"] and found[0]["cite"] == "yerk explain pictures"
    assert found[0]["text"].startswith(f"pictures, a Yerk AI ability (on): {ab['what']}")
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    for ask in ("edit this photo so the sky is purple", "generate an image of a lighthouse", "draw me a cat", "make a picture of the bay"):
        assert "pictures" in [e["key"] for e in abilities.asked(ask, y.memory, tab)], ask
    edits = {e["key"]: e["text"] for e in abilities.asked("is a photo edit possible?", y.memory, tab)}
    assert "Built part: pictures." in edits["photo-edit"]
    monkeypatch.setenv("OPENCLAW_CONFIG_PATH", str(tmp_path / "none.json"))
    assert abilities.state("pictures", ab, tab, y.memory)[1] == "needs OpenClaw"
    (none := tmp_path / "no-programs").mkdir()
    monkeypatch.setattr(abilities, "daemon_path", lambda state: str(none))
    assert abilities.state("pictures", ab, tab, y.memory)[1] == "needs OpenClaw; openclaw not on this machine"


ROOT_BOOL, ROOT_VALUE = ("--dev", "--no-color"), ("--profile", "--log-level", "--container")


def root_flags(argv: list[str]) -> list[str]:
    """The tokens the box's image tool (OpenClaw 2026.9.3) takes as its own root options at ANY place before `--`, before its
    parser runs: `--dev` and `--no-color`, and `--profile`, `--log-level` and `--container`, bare or with `=` (its root-option
    scan, which takes the profile and container ones out of argv, and its program's own options, which its parser takes
    anywhere)."""
    got = []
    for a in argv:
        if a == "--":
            break
        if a in ROOT_BOOL or a in ROOT_VALUE or a.startswith(tuple(f"{f}=" for f in ROOT_VALUE)):
            got.append(a)
    return got


@pytest.mark.parametrize("prompt,model", [(ASKED, "--dev"), (ASKED, "--profile=x"), (ASKED, "--container=x"), (ASKED, "--log-level=debug"),
                                          (ASKED, "--no-color"), ("--dev", ""), ("--profile=x", ""), ("--dev", "--no-color")])
def test_no_value_of_a_room_reaches_the_image_tool_as_one_of_its_own_flags(tmp_path, monkeypatch, prompt, model):
    """The box's image tool reads every argv token as one of its own root options wherever it stands (a profile, a container,
    a log level) before its parser runs, so a room's `model` or `prompt` starting with a dash would be read as one, and two
    of them together parse: a paid picture made under another profile or inside a container the room names, on a model Yerk
    did not choose. A model not of the box's provider/model form, or a prompt starting with a dash, is refused before the
    call: the tool never run, no spend row, nothing posted or said in the room."""
    log = lent_fake(tmp_path, monkeypatch)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    ch = lent_room(y, "example-room")
    r = lent(y, "example-room", prompt, "", model)
    got = calls(log)
    taken = root_flags(got[0]["argv"][3:]) if got else []
    assert taken == [], f"the image tool would take {taken} as its own"
    assert words.PICTURE_BAD_VALUE == ("picture takes `model` as provider/model, or none for the default, and a `prompt` that does not "
                                       "start with a dash; nothing was made")
    assert r == {"ok": False, "error": words.PICTURE_BAD_VALUE}
    assert got == [] and rows(y) == [] and ch.files == [] and ch.lines == []


def test_a_model_of_the_boxs_own_form_and_a_prompt_with_a_dash_inside_it_still_run_one_row_each(tmp_path, monkeypatch):
    """A model named as the box names its image models (provider/model) and a prompt with a dash inside it run as before:
    each its own run with its values as given, one spend row each, the picture posted."""
    log = lent_fake(tmp_path, monkeypatch)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    ch = lent_room(y, "example-room")
    asked = ((ASKED, "google/gemini-3.1-flash-image"), (ASKED, "openai/gpt-image-2"), ("a cat - in a hat", ""))
    for prompt, model in asked:
        assert lent(y, "example-room", prompt, "", model)["ok"], (prompt, model)
    ran = [(a[a.index("--prompt") + 1], a[a.index("--model") + 1]) for a in (c["argv"] for c in calls(log))]
    assert ran == [(ASKED, "google/gemini-3.1-flash-image"), (ASKED, "openai/gpt-image-2"), ("a cat - in a hat", pictures.MODEL)]
    assert [(x["engine"], x["note"]) for x in rows(y)] == [(m, f"generate, {len(MADE)} bytes, ok, price not stated") for _, m in ran]
    assert [d for _, d in ch.files] == [MADE] * 3 and ch.lines == []
