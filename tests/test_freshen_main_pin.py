"""Pins what a room that never asked for a move writes, to the character, against texts main's own code made before
`yerk room freshen` existed (fixtures/freshen-main-pin.json, made by this file's own drives on main with
YERK_PIN_WRITE=1). The take of a room neither asked nor owed anything (its row's note, its `copy-tail`, its `pack-owed`, its binding) and a fresh
session's first text (its recap, its pack, its kept `.pack`, its record) must stay what they were."""
import json
import os
import time
from pathlib import Path

import pytest

from fake_channel import Guarded
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, SessionTable, Turn
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
PIN = Path(__file__).with_name("fixtures") / "freshen-main-pin.json"
ROOM = "example-room"
T = 1764600000.0                                  # a fixed clock: the take's seconds and the tail's times are its own
ORIGIN, COPY = "aaaaaaaa-0000-4000-8000-000000000001", "bbbbbbbb-0000-4000-8000-000000000002"
PACK = "[recall pack] Filed items, newest first:\n- a line filed for the pin"


class Chan(Guarded):
    def __init__(self):
        self.replies = []

    def open_card(self, room, text, kind="turn"):
        pass

    def taken(self, room, message_id):
        pass

    def waiting(self, room, message_id):
        pass

    def unwait(self, room, message_id):
        pass

    def progress(self, room, text):
        pass

    def reply(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return [f"m{len(self.replies)}"]

    def notice(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return ["n1"]


def unmarked_take(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """A compacted copy taken by a room with no mark, nothing changed since its start: two turns overtook it, its kept start one without a pack."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    monkeypatch.setattr(time, "time", lambda: T)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    room = y.add_room(ROOM, Chan())
    room.cite = None
    spec, starts = room.spec(), tmp_path / "rooms" / ROOM / "starts"
    texts = json.loads((starts.parent / "rules-seen.json").read_text())["start"]
    starts.mkdir(parents=True, exist_ok=True)
    for sid, sizes in ((ORIGIN, {"mechanics": 5, "recall_pack": 7}), (COPY, {"mechanics": 5})):
        (starts / f"{sid}.md").write_text("start")
        (starts / f"{sid}.json").write_text(json.dumps({**texts, "built": T - 900, "sizes": sizes}))
    SessionTable(tmp_path / "sessions.json").bind(ROOM, ORIGIN, "one", "tok")
    rp = RoomProcess(spec, y.accounts[0], tmp_path, ledger=y.ledger)
    rp.session_id, rp.fork_of = COPY, ORIGIN
    rp.projects.mkdir(parents=True, exist_ok=True)
    (rp.projects / f"{COPY}.jsonl").write_text((Path(__file__).with_name("fixtures") / "copy-rows.jsonl").read_text())   # a summary in it
    room.tail = [{"messages": [("1", "owner", T - 60, "first while it compacted")], "at": T - 50, "reply": "one", "ran": False},
                 {"messages": [("2", "owner", T - 40, "second")], "at": T - 30, "reply": "two", "ran": False}]
    room.overtook = 2
    t = Turn(started=T - 100)
    t.ended, t.context, t.compacted, t.outcome = T - 10, 20000, {"post_tokens": 20000}, "ok"
    with room.lock:
        took = room._take(rp, t, T - 100)
    room._took(*took)
    folder = tmp_path / "rooms" / ROOM
    row = y.ledger.rows(1)[0]
    bound = SessionTable(tmp_path / "sessions.json").get(ROOM) or {}
    return {"note": row["note"], "outcome": row["outcome"], "session_id": row["session_id"],
            "copy_tail": (folder / "copy-tail").read_text(), "pack_owed": (folder / "pack-owed").read_text(),
            "bound": bound.get("session_id"), "transcript": Path(str(bound.get("transcript"))).name,
            "files": sorted(p.name for p in folder.iterdir() if p.is_file() and p.name not in ("assembled.jsonl",))}


def fresh_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """/new, then a message: a fresh session's first text, its recap and its pack ahead of the message, as the stand-in
    echoes it; the kept .pack and the record of the first message."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    y.budgets["session"]["precompact_within"] = 0
    room = y.add_room(ROOM, chan := Chan())
    room.pack = lambda: PACK
    room.renew()
    y.ledger.inbound_add("1", ROOM, "console", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))
    end = time.time() + 20
    while (room.busy or room.queue or not chan.replies) and time.time() < end:
        time.sleep(0.05)
    sid = room.rp.session_id
    folder = tmp_path / "rooms" / ROOM
    rec = [json.loads(x) for x in (folder / "assembled.jsonl").read_text().splitlines()]
    first = [{k: v for k, v in r.items() if k not in ("t", "session_id")} for r in rec if r["event"] == "first_message"]
    out = {"first": chan.replies[0], "kept_pack": (folder / "starts" / f"{sid}.pack").read_bytes().decode(),
           "mode": oct((folder / "starts" / f"{sid}.pack").stat().st_mode & 0o777), "record": first,
           "pack_owed": (folder / "pack-owed").exists(), "fresh_next": (folder / "fresh-next").exists()}
    room.rp.close()
    return out


def made(name: str, got: dict) -> dict:
    if os.environ.get("YERK_PIN_WRITE") == "1":   # main's own code writes the fixture, never this branch's
        pinned = json.loads(PIN.read_text()) if PIN.is_file() else {}
        PIN.write_text(json.dumps({**pinned, name: got}, indent=1, sort_keys=True) + "\n")
    return json.loads(PIN.read_text())[name]


def test_an_unmarked_rooms_take_writes_the_note_tail_and_mark_main_wrote(tmp_path, monkeypatch):
    got = unmarked_take(tmp_path, monkeypatch)
    assert got == made("take", got)


def test_a_fresh_sessions_first_text_is_main_s_to_the_character(tmp_path, monkeypatch):
    got = fresh_first(tmp_path, monkeypatch)
    assert got == made("fresh", got)
