"""Checks `yerk room erase ROOM` (erase.py): the person in one sealed room taken out of everything Yerk keeps of them, the room
left standing as a new one. The case behind it: a service whose customers each have a sealed room promised them a button that
deletes their account; a script with no model runs this as its last step and hands the room to the next person on exit 0. So
exit 0 has to be true, and it has to be possible on an install in use. Covered: the rooms it never erases, whatever is typed
([erase] rooms, and the walls no list widens); a dry run that prints counts, never a word, and writes nothing; `--go ROOM` taking
every kind out while another person's room, another room's line about the person and the room's own block and web sender stay byte
for byte; the refusals; a run that died half way run again; a worker's or a job run's folder that would not go read back as left,
its row kept to find it by; a worker's ground on the workers' disk; the jobs booked for the room, its notes ended and the install's
script jobs left to fire; the daemon's half, the room held off every table with its process ended on a thread, and served again by
the hold this run was given or not at all; and the sweep: the person's words put wherever Yerk writes for a room, by its own
writers, then looked for in every file and in everything the daemon holds. Every room, person, file and id here is made up."""
from __future__ import annotations

import asyncio
import fcntl
import gzip
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import discord
import pytest
from discord.utils import time_snowflake
from test_discord import Attachment, Msg
from test_jobs import FakeSystemd
from test_served_now import CHANNEL, HERS, HOME, PERSON, PLAIN, WALLED, Process, asit, box, until  # noqa: F401  (a daemon started on a made-up install)

from yerk_ai import cli, deploy, doctor, erase, jobs, logins, memindex, memory, move, needs, pipeline, retention, status, words
from yerk_ai.channels.page import said_file
from yerk_ai.config import read_secret, roll, write_private
from yerk_ai.engine import SessionTable, project_dir
from yerk_ai.ledger import Ledger

ROOM, OTHER, OPEN_ROOM, GUEST, OWNER_ROOM = "oak-room", "elm-room", "ash-room", "yew-room", "example-room"
CH = {ROOM: 31, OTHER: 32, OPEN_ROOM: 33, GUEST: 34, OWNER_ROOM: 30}
LISTED = '\n[erase]\nrooms = ["oak-room", "e?m-*", "ash-room", "example-*", "her-room"]\n'     # names and patterns, an owner's and an unsealed room's too
THEIRS = ("marmalade", "harbour", "tulip", "kettle", "lantern", "s3cret", "nell", "plum")     # the person's words, names and file names
NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


def block(name, more):
    return f'\n[rooms.{name}]\nchannel = "discord:{CH[name]}"\npersona = "persona.md"\nrulebook = "rulebook.md"\n{more}'


def snap(*roots):
    """Every file under `roots` with its bytes, SQLite's own side files aside: what an erase may not have changed."""
    return {str(p): p.read_bytes() for r in roots for p in sorted(Path(r).rglob("*"))
            if p.is_file() and not p.is_symlink() and not p.name.endswith(("-wal", "-shm", ".lock"))}


class Http:
    """Discord's REST as the erase asks it: a channel's messages newest first, many deleted in one call or one, and the threads
    under it (`under`: id to where it reads one, open, or archived, public or private), a page of one thread at a time."""
    def __init__(self, ids):
        self.ids, self.calls, self.under, self.refuse = [str(i) for i in ids], [], {}, False

    async def get_channel(self, channel):
        return {"id": str(channel), "guild_id": "5", "type": 0}

    async def get_active_threads(self, guild):
        assert guild == "5"
        return {"threads": [{"id": t, "parent_id": str(CH[ROOM])} for t, at in self.under.items() if at == "open"] + [{"id": "8001", "parent_id": "9"}]}

    async def archived(self, at, before, limit):
        got = sorted((t for t, x in self.under.items() if x == at and (before is None or t < before)), reverse=True)
        return {"threads": [{"id": t, "thread_metadata": {"archive_timestamp": t}} for t in got[:1]], "has_more": len(got) > 1}

    async def get_public_archived_threads(self, channel, before=None, limit=50):
        return await self.archived("public", before, limit)

    async def get_private_archived_threads(self, channel, before=None, limit=50):
        if self.refuse:
            raise discord.Forbidden(NS(status=403, reason="Forbidden"), "Missing Permissions")
        return await self.archived("private", before, limit)

    async def get_joined_private_archived_threads(self, channel, before=None, limit=50):
        return await self.archived("private", before, limit)

    async def delete_channel(self, thread):
        del self.under[thread]

    async def logs_from(self, channel, limit, before=None):
        assert str(channel) == str(CH[ROOM])
        return [{"id": i} for i in sorted((i for i in self.ids if before is None or int(i) < int(before)), key=int, reverse=True)[:limit]]

    async def delete_messages(self, channel, ids):
        self.calls.append(("many", len(ids)))
        self.ids = [i for i in self.ids if i not in ids]

    async def delete_message(self, channel, mid):
        self.calls.append(("one", 1))
        self.ids.remove(mid)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An install with an owner room, two sealed rooms that each hold a person, one left unsealed and a sealed one [erase] rooms
    does not name; everything Yerk keeps of a room is there for both persons, Discord is a list and systemd a folder."""
    priv, state, cfg = tmp_path / "private", tmp_path / "state", tmp_path / "cfg"
    sealed = 'privacy = "family"\nsealed = true\npeople = [41]\ntools = ["Read"]\n'
    (priv / "secrets").mkdir(parents=True)
    (priv / "rooms.toml").write_text(block(OWNER_ROOM, 'privacy = "owner"\n') + block(ROOM, sealed) + block(OTHER, sealed)
                                     + block(OPEN_ROOM, 'privacy = "family"\npeople = [41]\n') + block(GUEST, sealed))
    (priv / "yerkd.toml").write_text('[discord]\ntoken_file = "discord.token"\nowner = 7\n\n[memory]\ntimezone = "UTC"\n' + LISTED)
    (priv / "discord.token").write_text("not-a-token\n")
    (priv / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{cfg}", order = 1 }}\n')
    (priv / "jobs.toml").write_text("")
    (state / "docs").mkdir(parents=True)
    led = Ledger(state / "ledger.sqlite")
    for n, room in enumerate((ROOM, OTHER)):
        (work := state / "rooms" / room / "work").mkdir(parents=True)
        for rel, text in (("work/inbox/harbour-plan.txt", "the harbour plan, with the tulip beds\n"), ("work/notes.md", "kettle\n"),
                          ("work/.trash/2026-01-02/old.md", "lantern\n"), ("outbox/sent.txt", "marmalade\n"), ("tmp/t", "t"),
                          ("context.md", "marmalade\n"), ("assembled.jsonl", '{"text": "marmalade"}\n'), ("fresh-next", '{"recap": "plum"}'),
                          ("assembled.2026-01-02.jsonl.gz", "z"), ("settings.json", "{}")):
            (f := state / "rooms" / room / rel).parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        (state / "rooms" / room / "override.json").write_text(json.dumps({"sites": [{"id": "61", "name": "a-page"}], "model": "m",
                                                                         "people": [{"id": "41", "name": "Nell"}]}))
        (state / "logs").mkdir(exist_ok=True)
        for name in (f"{room}.jsonl", f"{room}.jsonl.1", f"{room}.2026-01-02.jsonl.gz"):
            (state / "logs" / name).write_text("marmalade\n")
        (proj := cfg / "projects" / project_dir(work.resolve())).mkdir(parents=True)
        (proj / f"{'ab'[n] * 8}-aaaa-aaaa-aaaa-aaaaaaaaaaaa.jsonl").write_text('{"text": "marmalade"}\n')
        SessionTable(state / "sessions.json").bind(room, f"session-{n}", "one", token="t", transcript="x")
        for rel in (f"trash/2026-01-08/rooms/{room}/assembled.2025-12-01.jsonl.gz", f"trash/2026-01-08/logs/{room}.2025-12-01.jsonl.gz",
                    f"trash/2026-01-08/projects/{proj.name}/old.jsonl", f"trash/scratch/2026-01-08/rooms/{room}/work/big.bin"):
            (f := state / rel).parent.mkdir(parents=True, exist_ok=True)
            f.write_text("marmalade\n")
        (brought := priv / f"{room}-attachments").mkdir()
        (brought / "old-letter.txt").write_text("lantern\n")
        (own := priv / "secrets" / "rooms" / room).mkdir(parents=True)
        (own / "shop.login").write_text('{"site": "shop.example", "user": "nell", "password": "s3cret"}')
        (own / "browser.env").write_text("shop=s3cret\n")
        (wf := state / "workers" / f"00000{n}").mkdir(parents=True)
        (wf / "REPORT.md").write_text("marmalade\n")
        led.db.execute("INSERT INTO workers (id, room, staging, started, finished) VALUES (?, ?, ?, 1, 2)", (f"00000{n}", room, str(wf)))
        led.db.execute("INSERT INTO turns (room, session_id, started, ended, inbound) VALUES (?, ?, 1, 2, ?)", (room, f"session-{n}", f"90{n}"))
        led.db.execute("INSERT INTO inbound (message_id, room, state, received) VALUES (?, ?, 'answered', 1)", (f"90{n}", room))
        led.db.execute("INSERT INTO outbound (room, body, sent) VALUES (?, 'marmalade on toast', 1)", (room,))
        led.db.execute("INSERT INTO evidence (t, room, tool, target) VALUES (1, ?, 'Read', 'harbour-plan.txt')", (room,))
        led.db.execute("INSERT INTO shadow (t, room, rule, detail) VALUES (1, ?, 'r', 'tulip')", (room,))
        led.db.execute("INSERT INTO calls (t, room, call) VALUES (1, ?, 'kettle')", (room,))
        led.db.execute("INSERT INTO attachments (message_id, room, name) VALUES (?, ?, 'harbour-plan.txt')", (f"90{n}", room))
        led.db.execute("INSERT INTO message_links (tbl, row_key, col, message_id, pos) VALUES ('inbound', ?, 'reply_ids', ?, 0)", (f"90{n}", f"95{n}"))
    led.db.close()
    (state / "trash" / "2026-01-08" / "ledger").mkdir()
    with gzip.open(state / "trash" / "2026-01-08" / "ledger" / "outbound.jsonl.gz", "wt") as z:
        z.writelines(json.dumps({"room": r, "body": "marmalade"}) + "\n" for r in (ROOM, OTHER, ROOM))
    m = memory.settings(priv, state, keep=False)
    day = memory.DailyLog(m.daily, m.tz, {r: (f"discord:{c}", "private" if r == OWNER_ROOM else "room") for r, c in CH.items()})
    for i, (room, role, text, files) in enumerate((
            (OWNER_ROOM, "owner", "the weekly plan is on the board", []),
            (ROOM, "person", "my marmalade order is late", [("harbour-plan.txt", "text", 39)]),
            (OTHER, "person", "my marmalade order came early", [("harbour-plan.txt", "text", 39)]),
            (ROOM, "yerk", "I looked: the marmalade ships on the day after", []),
            (OWNER_ROOM, "note", f"{ROOM} asked about a marmalade order", []),
            (ROOM, "note", "wants the kettle too", []))):
        day.capture(room, f"70{i}", role, text, files, when=NOW - timedelta(days=i % 2, minutes=i))
    idx = memindex.Index(m.index_db, m.scope)
    idx.sync()
    idx.conn.executemany("INSERT INTO vectors (sha, model, dim, vec) VALUES (?, 'model', 1, x'00')",
                         idx.conn.execute("SELECT sha FROM chunks UNION SELECT sha FROM units").fetchall())
    idx.close()
    (backups := tmp_path / "yerk-backups").mkdir()
    for d in ("20260108", "20260109"):
        (backups / f"yerk-{d}-041000.tar").write_text("an archive\n")
    young, old = time_snowflake(datetime.now(timezone.utc) - timedelta(days=1)), time_snowflake(datetime.now(timezone.utc) - timedelta(days=40))
    http = Http([*(young + i for i in range(150)), old, old + 1, old + 2])

    async def login(private, d):
        async def close():
            http.closed = True
        return NS(http=http, close=close)
    http.under = {"7001": "open", "7002": "public", "7003": "public", "7004": "private"}
    units = FakeSystemd(tmp_path / "units")
    monkeypatch.setattr(move, "login", login)
    monkeypatch.setattr(status, "alive", lambda state: False)
    monkeypatch.setattr(jobs, "Systemd", lambda: units)
    return NS(priv=priv, state=state, cfg=cfg, tmp=tmp_path, http=http, m=m, units=units)


def run(home, room=ROOM, go=""):
    out = []
    return erase.main(home.priv, home.state, room, go, say=out.append, now=NOW.timestamp()), out


def of(home, room):
    """Everything on disk that is one room's own: its folder, logs, transcripts, logins, worker and trash copies."""
    proj = project_dir((home.state / "rooms" / room / "work").resolve())
    return {k: v for k, v in snap(home.state, home.priv, home.cfg).items()
            if f"/{room}/" in k or f"/{room}." in k or f"/{proj}/" in k or f"/workers/00000{(ROOM, OTHER).index(room)}/" in k}


def ledger_of(home, room):
    db = sqlite3.connect(home.state / "ledger.sqlite")
    try:
        return {t: db.execute(f"SELECT count(*) FROM {t} WHERE room = ?", (room,)).fetchone()[0]
                for t in ("turns", "inbound", "outbound", "evidence", "shadow", "calls", "attachments", "workers")} | {
                    "links": db.execute("SELECT count(*) FROM message_links WHERE message_id = ?", (f"95{(ROOM, OTHER).index(room)}",)).fetchone()[0]}
    finally:
        db.close()


def lines_of(home, room=None):
    """The day logs' lines, all of them or one room's."""
    return [ln for f in sorted(home.m.daily.glob("*.md")) for ln in f.read_text().splitlines()
            if room is None or f" {room}#discord:{CH[room]} " in ln]


@pytest.mark.parametrize("swept", [False, True], ids=["as-they-stand", "after-a-night"])
def test_an_erase_takes_a_room_s_log_every_part_of_it_and_every_archive_wherever_the_sweep_left_them(home, swept):
    """The parts a room's process starts roll its stream log to, by the code that makes them (config.roll): eleven, so a number of two digits too, in the logs'
    folder and, after a night's sweep, in the trash with their archive in that folder; and where a second of one name got a longer one in the trash. None of them
    is left, and none of the other room's is touched."""
    logs, bins = home.state / "logs", home.state / "trash"
    for room in (ROOM, OTHER):
        for n in range(2, 12):
            (logs / f"{room}.jsonl").write_text(f"marmalade {n}\n")
            roll(logs / f"{room}.jsonl")
        (logs / f"{room}.jsonl").write_text("marmalade today\n")
        for twin in (f"{room}.jsonl.2", f"{room}.jsonl"):                    # as retention.move names one whose name is taken there
            (bins / "2026-01-08" / "logs" / f"{twin}.{time.time_ns()}").write_text("marmalade\n")
    if swept:
        (proc := home.tmp / "proc" / "self" / "fd").mkdir(parents=True)          # no process holds a file open
        r = retention.run(home.priv, home.state, now=time.time(), proc=proc.parents[1])
        assert not r.get("error") and {p.suffix for p in logs.iterdir()} == {".gz"}

    def its(room):
        return sorted(str(p.relative_to(home.state)) for top in (logs, bins) for p in top.rglob(f"{room}.*") if p.is_file())
    theirs = its(OTHER)
    parts = [x.rpartition("/")[2].partition(".jsonl")[2] for x in theirs if x.startswith("trash/" if swept else "logs/")]
    assert {"", *(f".{n}" for n in range(1, 12))} <= set(parts) and len(its(ROOM)) == len(theirs)
    assert run(home, ROOM, ROOM)[0] == 0 and its(ROOM) == [] and its(OTHER) == theirs


@pytest.mark.parametrize("room, why", [(GUEST, words.ERASE_NOT_LISTED), ("oak-rooms", words.ERASE_NOT_LISTED), ("OAK-ROOM", words.ERASE_NOT_LISTED),
                                       (f"example-/../{OWNER_ROOM}", words.ERASE_NOT_LISTED), ("elm-hall", words.ERASE_NO_ROOM),
                                       (OWNER_ROOM, words.ERASE_NOT_SEALED), (OPEN_ROOM, words.ERASE_NOT_SEALED)])
def test_an_owner_s_room_an_unsealed_one_and_one_the_setting_does_not_name_are_never_erased_whatever_is_typed(home, room, why):
    before = snap(home.tmp)
    for go in ("", room):
        code, out = run(home, room, go)
        assert code == 2 and out == [f"{words.NOT_DONE} {why.format(room=words.line(room, 40))}"]
    assert snap(home.tmp) == before and len(home.http.ids) == 153


def test_a_go_that_names_another_room_or_only_says_yes_erases_nothing(home, capsys):
    before = snap(home.tmp)
    for go in (OTHER, "yes", ROOM.upper()):
        assert run(home, ROOM, go) == (2, [f"{words.NOT_DONE} {words.ERASE_TWICE.format(room=ROOM)}"])
        assert cli.main(["room", "erase", ROOM, "--go", go, "--private", str(home.priv), "--state", str(home.state)]) == 2
    assert snap(home.tmp) == before and len(home.http.ids) == 153
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} {words.ERASE_TWICE.format(room=ROOM)}"] * 3


def test_with_no_go_it_is_a_dry_run_that_prints_a_count_a_kind_and_never_a_word_and_writes_nothing(home, capsys):
    before = snap(home.tmp)
    assert cli.main(["room", "erase", ROOM, "--private", str(home.priv), "--state", str(home.state)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert snap(home.tmp) == before and len(home.http.ids) == 153 and home.http.calls == []
    assert out[0] == f"{words.WORKING} {words.ERASE_DRY.format(room=ROOM)}" and out[-1] == words.ERASE_GO.format(room=ROOM)
    got = dict(ln.rsplit(": ", 1) for ln in out[1:1 + len(erase.KINDS)])
    assert got == {words.ERASE_KINDS[k]: str(n) for k, n in (("jobs", 0), ("session", 1), ("doctor", 0), ("told", 0), ("rehearsed", 0), ("folder", 11), ("moved", 1), ("logs", 3),
                                                             ("transcripts", 1), ("workers", 1), ("trash", 6), ("page", 0), ("logins", 2), ("needs", 0),
                                                             ("ledger", 8), ("daylog", 4), ("channel", 157))} | {
        words.ERASE_KINDS["index"]: got[words.ERASE_KINDS["index"]]}
    assert int(got[words.ERASE_KINDS["index"]]) >= 3 and words.ERASE_OTHERS in out
    assert not any(w in ln.lower() for ln in out for w in THEIRS), "a dry run said a word of the person's"
    assert not any("/" in ln for ln in out), "a dry run said a path"


def test_go_with_the_name_typed_again_takes_the_person_out_of_everything_and_leaves_the_room_and_every_other_room_as_they_were(home):
    other, others, block_was = of(home, OTHER), ledger_of(home, OTHER), (home.priv / "rooms.toml").read_bytes()
    kept_lines = [ln for ln in lines_of(home) if ln not in lines_of(home, ROOM) and "harbour-plan.txt, text" not in ln]
    assert len(lines_of(home, ROOM)) == 3 and len(lines_of(home, OTHER)) == 1
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}"
    assert words.ERASE_BACKUPS.format(n=2, day="Jan 16", keep=7) in out, "the night the last backup from before now ages out"
    assert words.ERASE_OTHERS in out, "that another room's lines about the person stay is always said"
    assert not any(w in ln.lower() for ln in out for w in THEIRS) and all(" left" not in ln for ln in out[:-1])
    # the room stands as a new one: its block, its web sender, nothing else
    assert (home.priv / "rooms.toml").read_bytes() == block_was
    assert {k.rsplit("/", 1)[1]: v for k, v in of(home, ROOM).items()} == {"override.json": json.dumps({"sites": [{"id": "61", "name": "a-page"}]}).encode()}
    assert ROOM not in SessionTable(home.state / "sessions.json").load() and OTHER in SessionTable(home.state / "sessions.json").load()
    assert not (home.priv / "secrets" / "rooms" / ROOM).exists() and not (home.state / "workers" / "000000").exists()
    assert list((home.priv / f"{ROOM}-attachments").iterdir()) == [] and (home.priv / f"{OTHER}-attachments" / "old-letter.txt").is_file()
    assert set(ledger_of(home, ROOM).values()) == {0}
    with gzip.open(home.state / "trash" / "2026-01-08" / "ledger" / "outbound.jsonl.gz", "rt") as z:
        assert [json.loads(ln)["room"] for ln in z] == [OTHER]
    # the day logs: its lines and the attachment line under one are gone, every other line is there byte for byte
    assert lines_of(home, ROOM) == [] and [ln for ln in lines_of(home) if "harbour-plan.txt, text" not in ln] == kept_lines
    assert sum("harbour-plan.txt, text" in ln for ln in lines_of(home)) == 1, "the other customer's attachment line stays, its own went"
    assert any(f"{ROOM} asked about a marmalade order" in ln for ln in lines_of(home)), "a line another room wrote about the person is not touched"
    # the index: no chunk of its lines or its inbox, no vector without a chunk or a line; the other customer's still found
    conn = memindex.connect(home.m.index_db, readonly=True)
    try:
        bodies = [str(b) for (b,) in conn.execute("SELECT body FROM chunks")]
        assert not conn.execute("SELECT count(*) FROM chunks WHERE path LIKE ?", (f"%/{ROOM}/%",)).fetchone()[0]
        assert conn.execute("SELECT count(*) FROM chunks WHERE path LIKE ?", (f"%/{OTHER}/%",)).fetchone()[0]
        assert not [b for b in bodies if any(erase.Case(home.priv, home.state, ROOM, {"channel": f"discord:{CH[ROOM]}"}).mine(ln) for ln in b.split("\n"))]
        assert any("came early" in b for b in bodies)
        assert not conn.execute("SELECT count(*) FROM vectors WHERE sha NOT IN (SELECT sha FROM chunks) AND sha NOT IN (SELECT sha FROM units)").fetchone()[0]
    finally:
        conn.close()
    assert not erase.stash(erase.Case(home.priv, home.state, ROOM, {})).exists()
    # its channel: those under 14 days old a hundred a call, the older one by one
    assert home.http.ids == [] and home.http.calls == [("many", 100), ("many", 50), ("one", 1), ("one", 1), ("one", 1)] and home.http.closed
    assert home.http.under == {}, "each thread under it, open or archived, is a channel of its own: deleted too"
    # and nothing of any other room moved
    assert of(home, OTHER) == other and ledger_of(home, OTHER) == others
    assert sorted(p.name for p in (home.tmp / "yerk-backups").iterdir()) == ["yerk-20260108-041000.tar", "yerk-20260109-041000.tar"]
    # a second run finds nothing and says so
    code, again = run(home, ROOM, ROOM)
    assert code == 0 and again[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}"
    assert again[1:1 + len(erase.KINDS)] == [words.ERASE_GONE.format(what=words.ERASE_KINDS[k], n=0) for k in erase.KINDS]


@pytest.mark.parametrize("sql, why", [("INSERT INTO inbound (message_id, room, state, received) VALUES ('991', ?, 'running', 1)", words.ERASE_BUSY),
                                      ("INSERT INTO inbound (message_id, room, state, received) VALUES ('991', ?, 'received', 1)", words.ERASE_BUSY),
                                      ("INSERT INTO workers (id, room, staging, started) VALUES ('000009', ?, '', 1)", words.ERASE_WORKER)])
def test_it_is_refused_while_a_turn_runs_or_waits_in_the_room_or_a_worker_runs_for_it(home, sql, why):
    db = sqlite3.connect(home.state / "ledger.sqlite")
    db.execute(sql, (ROOM,))
    db.commit()
    db.close()
    before = snap(home.tmp)
    assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {why.format(room=ROOM)}"])
    assert snap(home.tmp) == before and len(home.http.ids) == 153


def test_a_run_that_died_half_way_says_what_is_left_and_the_next_run_takes_the_rest(home, monkeypatch):
    def dies(c, go):
        if go:
            raise OSError(f"could not write {c.rdir}/harbour-plan.txt")
        return real(c, go)
    real = erase.KINDS["ledger"]
    monkeypatch.setitem(erase.KINDS, "ledger", dies)
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and out[0] == f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=ROOM, n=8)}"
    assert words.ERASE_FAILED.format(what=words.ERASE_KINDS["ledger"], left=8) in out and ledger_of(home, ROOM)["outbound"] == 1
    assert words.ERASE_GONE.format(what=words.ERASE_KINDS["daylog"], n=4) in out and lines_of(home, ROOM) == []
    assert not any(w in ln.lower() for ln in out for w in THEIRS), "the error's own words name a file of the person's"
    monkeypatch.setitem(erase.KINDS, "ledger", real)
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}" and set(ledger_of(home, ROOM).values()) == {0}
    assert words.ERASE_GONE.format(what=words.ERASE_KINDS["ledger"], n=8) in out


def sql(home, text, *args):
    """One write or one read of the made-up ledger: the new row's id and what the statement gave back."""
    db = sqlite3.connect(home.state / "ledger.sqlite")
    try:
        cur = db.execute(text, args)
        got = cur.fetchall()
        db.commit()
        return cur.lastrowid, got
    finally:
        db.close()


def refusing(monkeypatch, *paths):
    """erase.gone that will not delete `paths`, as a folder another user owns will not go; the deletes it did make, in their order."""
    real, went = erase.gone, []

    def gone(p):
        if p in paths:
            raise PermissionError(f"could not delete {p}/harbour-plan.txt")
        went.append(p)
        real(p)
    monkeypatch.setattr(erase, "gone", gone)
    return went


@pytest.mark.parametrize("table", ["workers", "job_runs"])
def test_a_worker_s_or_a_job_run_s_folder_that_will_not_go_reads_back_as_left_and_its_row_stays_until_a_run_takes_it(home, monkeypatch, table):
    stays, n = home.state / "workers" / "000000", 8
    if table == "job_runs":
        (stays := home.state / "jobs" / "a-watch" / "run-1").mkdir(parents=True)     # empty: no file to count, and it still stands
        rid, _ = sql(home, "INSERT INTO job_runs (job, kind, room, folder, message_ids) VALUES ('a-watch', 'agent', ?, ?, '961')", ROOM, str(stays))
        sql(home, "INSERT INTO message_links (tbl, row_key, col, message_id, pos) VALUES ('job_runs', ?, 'message_ids', '961', 0)", str(rid))
        n = 9
    with monkeypatch.context() as m:
        refusing(m, stays)
        code, out = run(home, ROOM, ROOM)
    assert code == 1 and out[0] == f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=ROOM, n=2)}", "erased was said over a folder that stayed"
    assert words.ERASE_FAILED.format(what=words.ERASE_KINDS["workers"], left=1) in out
    assert words.ERASE_KEPT.format(what=words.ERASE_KINDS["ledger"], n=n, left=1) in out, "the row that names the folder went before it"
    assert stays.is_dir() and sql(home, f"SELECT count(*) FROM {table} WHERE room = ?", ROOM)[1] == [(1,)]
    assert sum(ledger_of(home, ROOM).values()) == (table == "workers"), "every other row of the room went"
    assert sql(home, "SELECT count(*) FROM message_links WHERE tbl = 'job_runs'")[1] == [(int(table == "job_runs"),)], "a kept row keeps its links"
    assert (home.state / "workers" / "000000").exists() == (table == "workers")
    assert not any(w in ln.lower() for ln in out for w in THEIRS)
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}" and not stays.exists(), "the next run found it by its row"
    assert words.ERASE_GONE.format(what=words.ERASE_KINDS["workers"], n=1) in out and words.ERASE_GONE.format(what=words.ERASE_KINDS["ledger"], n=1) in out
    assert sql(home, f"SELECT count(*) FROM {table} WHERE room = ?", ROOM)[1] == [(0,)] and sql(home, "SELECT count(*) FROM message_links WHERE tbl = 'job_runs'")[1] == [(0,)]


def test_a_worker_that_stood_on_the_workers_disk_goes_ground_first_and_record_last_so_a_run_that_stopped_between_finds_the_rest(home, monkeypatch):
    rec, g, g3, day = home.state / "workers" / "000000", home.tmp / "disk" / "000000", home.tmp / "disk" / "000003", home.state / "trash" / "2026-01-08"
    (g / "built").mkdir(parents=True)
    (g / "built" / "notes.md").write_text("marmalade\n")
    (rec / "worker.json").write_text(json.dumps({"ground": str(g)}))
    spots = [home.cfg / "projects" / project_dir(g.resolve()),                               # where it stood: its transcripts there,
             day / "projects" / project_dir(g.resolve()),                                    # the sweep's copies of them
             day / "projects" / f"{project_dir(rec.resolve())}.{10 ** 18}",                  # and a day's second copy of its record's
             day / "projects" / project_dir(g3.resolve()), day / "workers" / "000003"]       # a worker whose record the sweep took
    for d in spots:
        d.mkdir(parents=True)
        (d / "s.jsonl").write_text("marmalade\n")
    (day / "workers" / "000003" / "worker.json").write_text(json.dumps({"ground": str(g3)}))
    sql(home, "INSERT INTO workers (id, room, staging, started, finished) VALUES ('000003', ?, ?, 1, 2)", ROOM, str(home.state / "workers" / "000003"))
    (other := home.cfg / "projects" / f"{project_dir(g.resolve())}7").mkdir()                 # a folder of a longer name is another's
    (other / "s.jsonl").write_text("another worker's\n")
    with monkeypatch.context() as m:
        refusing(m, g)
        code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_FAILED.format(what=words.ERASE_KINDS["workers"], left=2) in out, "two workers, each once"
    assert sum(erase.count(p) for p in (g, rec, *spots)) == 9, "a delete refused at the first place touched none of the others"
    assert json.loads((rec / "worker.json").read_text()) == {"ground": str(g)}, "the record went before the ground it names"
    assert (g / "built" / "notes.md").is_file() and sql(home, "SELECT count(*) FROM workers WHERE room = ?", ROOM)[1] == [(2,)]
    went = refusing(monkeypatch)
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}"
    assert words.ERASE_GONE.format(what=words.ERASE_KINDS["workers"], n=2) in out
    assert not any(p.exists() for p in (g, rec, *spots)) and (other / "s.jsonl").read_text() == "another worker's\n"
    assert went.index(g) < went.index(spots[0]) < went.index(spots[1]) < went.index(rec) and went.index(spots[2]) < went.index(rec)
    assert went.index(spots[3]) < went.index(spots[4]), "a record in the trash names its ground too: its transcripts go first"
    assert sql(home, "SELECT count(*) FROM workers WHERE room = ?", ROOM)[1] == [(0,)]


def test_what_claude_code_kept_in_an_account_taken_out_since_goes_too_where_its_folder_holds_the_transcripts_the_others_share(home):
    """An account's `projects` is often a link to another's, so a session goes on when the room changes accounts; that other one is taken
    out of accounts.toml, and its folder still holds the copies of each file the sessions it ran had changed."""
    old, mine, theirs = home.tmp / "cfg-out", "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "bbbbbbbb-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    old.mkdir()
    (home.cfg / "projects").rename(old / "projects")
    (home.cfg / "projects").symlink_to(old / "projects")
    for d in (old, home.cfg):
        for sid in (mine, theirs):
            (f := d / "file-history" / sid / "ab12@v1").parent.mkdir(parents=True)
            f.write_text("marmalade\n")
    code, _ = run(home, ROOM, ROOM)
    assert code == 0 and [(d / "file-history" / mine).exists() for d in (old, home.cfg)] == [False, False]
    assert all((d / "file-history" / theirs / "ab12@v1").read_text() == "marmalade\n" for d in (old, home.cfg)), "another room's session"


def test_a_folder_outside_the_workers_root_and_a_ground_that_is_a_link_are_counted_never_deleted_and_keep_their_rows(home):
    rec, far, aim, link = home.state / "workers" / "000000", home.tmp / "far" / "000007", home.tmp / "aim", home.tmp / "disk" / "000000"
    for d in (far, aim, link.parent, shown := home.cfg / "projects" / project_dir(aim.resolve())):
        d.mkdir(parents=True)
        (d / "REPORT.md").write_text("marmalade\n")
    sql(home, "INSERT INTO workers (id, room, staging, started, finished) VALUES ('000007', ?, ?, 1, 2)", ROOM, str(far))
    link.symlink_to(aim)
    (rec / "worker.json").write_text(json.dumps({"ground": str(link)}))
    (alias := home.state / "workers" / "000008").symlink_to(hers := home.state / "workers" / "000001")     # a record that is a link to the other customer's worker
    sql(home, "INSERT INTO workers (id, room, staging, started, finished) VALUES ('000008', ?, ?, 1, 2)", ROOM, str(alias))
    (told := home.cfg / "projects" / project_dir(hers.resolve())).mkdir()
    (told / "s.jsonl").write_text("the other customer's\n")
    before = snap(far, aim, rec, shown, hers, told)
    assert words.ERASE_ROW.format(what=words.ERASE_KINDS["workers"], n=3) in run(home)[1]
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_KEPT.format(what=words.ERASE_KINDS["workers"], n=3, left=3) in out
    assert words.ERASE_KEPT.format(what=words.ERASE_KINDS["ledger"], n=10, left=3) in out
    assert snap(far, aim, rec, shown, hers, told) == before and link.is_symlink() and alias.is_symlink(), "a folder that is no worker's of this install, or behind a link, was touched"
    link.unlink()
    alias.unlink()
    with open(home.priv / "yerkd.toml", "a") as f:
        f.write(f'\n[workers]\nroot = "{far.parent}"\n')
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}" and not far.exists() and not rec.exists()
    assert snap(aim, shown, hers, told) == {k: v for k, v in before.items() if not k.startswith((f"{far}/", f"{rec}/"))}, "what a link aimed at is never the room's"
    assert sql(home, "SELECT count(*) FROM workers WHERE room = ?", ROOM)[1] == [(0,)]


def test_a_channel_that_cannot_be_read_is_said_as_left_and_the_private_threads_the_bot_is_not_in_are_no_error(home, monkeypatch):
    async def down(private, d):
        raise OSError("no network")
    with monkeypatch.context() as m:
        m.setattr(move, "login", down)
        code, out = run(home)
        assert code == 0 and words.ERASE_UNREAD.format(what=words.ERASE_KINDS["channel"]) in out
        code, out = run(home, ROOM, ROOM)
        assert code == 1 and out[0] == f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=ROOM, n=1)}"
        assert words.ERASE_UNREAD.format(what=words.ERASE_KINDS["channel"]) in out
    home.http.refuse = True                                # no Manage Threads: the private archived ones it is in are read by the other road
    assert run(home, ROOM, ROOM)[0] == 0 and home.http.under == {} and home.http.ids == []


def test_a_room_s_folder_that_is_a_link_is_never_followed_and_reads_back_as_left(home):
    elsewhere = home.tmp / "elsewhere"
    shutil.move(home.state / "rooms" / ROOM, elsewhere)
    (home.state / "rooms" / ROOM).symlink_to(elsewhere)
    before = snap(elsewhere)
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_FAILED.format(what=words.ERASE_KINDS["folder"], left=1) not in out
    assert words.ERASE_KEPT.format(what=words.ERASE_KINDS["folder"], n=1, left=1) in out and snap(elsewhere) == before


def test_under_a_running_yerkd_the_room_is_held_first_served_again_only_once_all_read_back_empty_and_a_refusal_erases_nothing(home, monkeypatch):
    asked, answer = [], {"hold": {"ok": False, "line": words.ERASE_BUSY.format(room=ROOM)}, "serve": {"ok": True, "served": True, "line": ""}}
    monkeypatch.setattr(erase, "WAIT", 0.0)

    def control(state, payload, timeout=0.0, **kw):
        asked.append(payload)
        return answer[payload["erase"]["step"]]
    monkeypatch.setattr(status, "alive", lambda state: True)
    monkeypatch.setattr(jobs, "post_control", control)
    before = snap(home.tmp)
    assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {words.ERASE_BUSY.format(room=ROOM)}"])
    assert snap(home.tmp) == before and asked == [{"erase": {"room": ROOM, "step": "hold", "token": ""}}], "yerkd said a turn runs: nothing erased"
    assert run(home)[0] == 0 and len(asked) == 1, "a dry run asks yerkd for nothing"
    answer["hold"] = {"ok": True, "line": "", "token": "a-hold", "at": time.time()}
    real = erase.KINDS["logins"]
    monkeypatch.setitem(erase.KINDS, "logins", lambda c, go: real(c, False))
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_HELD in out and [p["erase"]["step"] for p in asked[1:]] == ["hold"], "something is left: the room stays held"
    monkeypatch.setitem(erase.KINDS, "logins", real)
    answer["serve"] = {"ok": False, "served": False, "line": words.ERASE_SERVE}
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and out[0] == f"{words.NOT_DONE} {words.ERASE_UNSERVED.format(room=ROOM, why=words.ERASE_SERVE)}"
    assert [p["erase"]["step"] for p in asked[2:]] == ["hold", "serve"]
    answer["serve"] = {"ok": True, "served": False, "line": ""}
    assert run(home, ROOM, ROOM)[0] == 1, "an ok with no room in yerkd's table is no exit 0"
    answer["serve"] = {"ok": True, "served": True, "line": ""}
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
    assert asked[-1] == {"erase": {"room": ROOM, "step": "serve", "token": "a-hold"}}, "the hold it was given, and no other, is what it asks to end"

    def silent(state, payload, timeout=0.0, **kw):
        raise OSError("no answer")
    monkeypatch.setattr(jobs, "post_control", silent)
    assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {words.ERASE_NO_ANSWER.format(room=ROOM)}"])


def test_a_yerkd_that_holds_its_lock_and_cannot_be_asked_is_a_refusal_never_an_erase_beside_it(home):
    fd = os.open(home.state / "yerkd.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        before = snap(home.tmp)
        assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {words.ERASE_NO_ANSWER.format(room=ROOM)}"])
        assert snap(home.tmp) == before and len(home.http.ids) == 153
    finally:
        os.close(fd)
    assert run(home, ROOM, ROOM)[0] == 0


# the jobs booked for the room
def job(name, kind, room, more):
    return f'[jobs.{name}]\nkind = "{kind}"\nschedule = "Mon *-*-* 10:00:00"\ntz = "UTC"\nroom = "{room}"\n{more}\n'


def book(home, *jobs_):
    """jobs.toml with these jobs in it, their timers on, each job's folder there with a run of it in it."""
    path = home.priv / "jobs.toml"
    path.write_text("".join(jobs_))
    jobs.sync(path, home.units, jobs.env_for(home.priv, home.state))
    return path


def fire(home, name, at=None):
    """One run of a job as its unit makes it (jobs.run), with nothing up to hand it to: its row and its folder."""
    jobs.run(name, home.priv, home.state, units=home.units, handoff=lambda p: {"ok": True}, now=at)
    return Path(sql(home, "SELECT folder FROM job_runs ORDER BY id DESC LIMIT 1")[1][0][0])


WATCH = job("a-watch", "script", ROOM, 'command = "true"\ncap = 1')
NOTE, AGENT, HERS_TOO = job("plum-reminder", "note", ROOM, 'message = "the plum jam"'), job("plum-agent", "agent", ROOM, 'message = "look at the plum jam"'), \
    job("another", "note", OTHER, 'message = "the plum jam"')


def test_b_a_standing_script_job_stays_and_is_said_and_a_note_and_an_agent_job_go_with_their_timers_and_folders(home):
    path = book(home, WATCH, NOTE, AGENT, HERS_TOO)
    old, told = fire(home, "a-watch", at=time.time() - 60), fire(home, "plum-reminder", at=time.time() - 50)
    assert (told / "message").read_text() == "the plum jam" and set(home.units.ours()) == {"a-watch", "plum-reminder", "plum-agent", "another"}
    assert words.ERASE_ROW.format(what=words.ERASE_KINDS["jobs"], n=2) in run(home)[1] and path.read_text().count("[jobs.") == 4
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}", "a script job booked for the room is no reason to say it is not erased"
    assert out.count(words.ERASE_SCRIPTS.format(n=1)) == 1 and words.ERASE_GONE.format(what=words.ERASE_KINDS["jobs"], n=2) in out
    assert set(jobs.load(path)[0]) == {"a-watch", "another"} and "plum-" not in path.read_text() and set(home.units.ours()) == {"a-watch", "another"}
    assert not (home.state / "jobs" / "plum-reminder").exists() and not old.exists() and "plum" not in "\n".join(out)
    assert run(home, ROOM, ROOM)[0] == 0


def test_b_a_note_whose_timer_could_not_be_ended_counts_until_a_run_ends_it(home, monkeypatch):
    path = book(home, WATCH, NOTE)
    with monkeypatch.context() as m:
        m.setattr(jobs, "sync", lambda *a, **k: (_ for _ in ()).throw(OSError("systemd did not answer about plum-reminder")))
        code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_FAILED.format(what=words.ERASE_KINDS["jobs"], left=1) in out, "its line went and its timer stands"
    assert "plum-reminder" not in path.read_text() and "plum-reminder" in home.units.ours() and "plum" not in "\n".join(out)
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and home.units.ours() == ["a-watch"], "the next run finds it though its line is gone"


def test_c_what_the_script_job_fires_while_the_room_is_held_is_neither_erased_nor_counted(home, monkeypatch):
    book(home, WATCH)
    before, new, logs, daylog = fire(home, "a-watch", at=time.time() - 60), [], erase.KINDS["logs"], erase.KINDS["session"]

    def between(c, go):                                    # as its timer fires it: once between two kinds of the erase
        if go:
            new.append(fire(home, "a-watch"))
        return logs(c, go)

    def after(c, go):                                      # and once between the erase and the read-back
        if not go:
            new.append(fire(home, "a-watch", at=time.time() + 1))
        return daylog(c, go)
    monkeypatch.setitem(erase.KINDS, "logs", between)
    monkeypatch.setitem(erase.KINDS, "session", after)
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}", out
    rows = {r[0] for r in sql(home, "SELECT folder FROM job_runs WHERE room = ?", ROOM)[1]}
    assert len(new) == 2 and rows == {str(p) for p in new} and all((p / "stdout").is_file() for p in new) and not before.exists()


@pytest.mark.parametrize("ends", [True, False])
def test_c_a_run_still_going_at_the_hold_is_waited_for_and_one_that_never_ends_is_a_refusal_for_now(home, monkeypatch, ends):
    book(home, WATCH)
    going = fire(home, "a-watch", at=time.time() - 60)
    sql(home, "UPDATE job_runs SET ended = NULL")
    asked = []

    def running(unit):
        asked.append(unit)
        return unit == "yerk-job-a-watch.service" and (not ends or len(asked) < 4)
    monkeypatch.setattr(home.units, "running", running)
    monkeypatch.setattr(erase, "WAIT", 5.0 if ends else 0.3)

    def stands():                                          # the ledger by its rows: its file changes as an open connection's log is folded in
        return {k: v for k, v in snap(home.tmp).items() if "ledger.sqlite" not in k}, ledger_of(home, ROOM), sql(home, "SELECT count(*) FROM job_runs")[1]
    before = stands()
    code, out = run(home, ROOM, ROOM)
    if ends:
        assert code == 0 and len(asked) == 4 and not going.exists()
    else:
        assert (code, out) == (1, [f"{words.NOT_DONE} {words.ERASE_RUN.format(room=ROOM)}"]) and stands() == before
        monkeypatch.setattr(home.units, "running", lambda unit: False)
        assert run(home, ROOM, ROOM)[0] == 0, "a row with no end whose unit does not run is over: a power cut left it"


def test_what_cannot_be_read_is_never_taken_for_empty_and_with_nowhere_to_note_what_goes_nothing_does(home, monkeypatch):
    (table := home.state / "sessions.json").write_bytes(was := b"\0" * 40)         # as a power cut leaves one
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_UNREAD.format(what=words.ERASE_KINDS["session"]) in out and table.read_bytes() == was
    table.write_text("{}")
    with monkeypatch.context() as m:
        m.setattr(erase, "asked", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
        assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {words.ERASE_NO_LOOK.format(room=ROOM)}"])
    (home.state / "rooms" / ROOM / "work").mkdir()
    (home.state / "rooms" / ROOM / "work" / "new.md").write_text("marmalade\n")
    book(home, NOTE)
    with monkeypatch.context() as m:
        m.setattr(erase, "note", lambda *a: (_ for _ in ()).throw(OSError("no space left")))
        assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {words.ERASE_NO_NOTE.format(room=ROOM)}"])
    assert (home.state / "rooms" / ROOM / "work" / "new.md").is_file() and run(home, ROOM, ROOM)[0] == 0


def test_h_the_trash_is_listed_once_a_pass_however_many_runs_the_room_has(home, monkeypatch):
    book(home, WATCH)
    top, seen = str(home.state / "trash"), []

    def listing(real):
        def at(p="."):
            seen.append(str(p)) if str(p).startswith(top) else None
            return real(p)
        return at
    led = Ledger(home.state / "ledger.sqlite")

    def runs_(lo, hi):
        for i in range(lo, hi):
            (f := home.state / "jobs" / "a-watch" / f"20260101-{i:06}").mkdir(parents=True)
            led.job_run_add(job="a-watch", kind="script", room=ROOM, unit="yerk-job-a-watch", planned=1.0, fired=1.0, ended=2.0, folder=str(f))

    def counted():
        c = erase.Case(home.priv, home.state, ROOM, {"channel": f"discord:{CH[ROOM]}"})
        with monkeypatch.context() as m:
            m.setattr(erase.os, "listdir", listing(os.listdir))
            m.setattr(erase.os, "scandir", listing(os.scandir))
            seen.clear()
            c.new()
            n = erase.started(c, False)
            return n, len(seen)
    runs_(0, 3)
    few = counted()
    runs_(3, 300)
    many = counted()
    assert (few[0], many[0]) == (1 + 3, 1 + 300) and few[1] == many[1] > 0, (few, many)
    led.close()
    assert run(home, ROOM, ROOM)[0] == 0


def test_it_counts_the_runs_of_its_booked_jobs_and_workers_and_never_their_files(home):
    """"files of its workers and job runs" and a number in the tens of thousands was read as that many files of the person's: a room used
    for an hour, with a job every minute."""
    book(home, WATCH)
    for i in range(3):
        assert len(list(fire(home, "a-watch", at=time.time() - 600 + i).iterdir())) == 2
    shutil.rmtree(fire(home, "a-watch", at=time.time() - 500))                        # one that ended well and said nothing: its row, no folder
    (stray := home.state / "jobs" / "a-watch" / "20260101-010101").mkdir()            # a run no row names
    for f in ("stdout", "stderr"):
        (stray / f).write_text("")
    for f in ("PROMPT.md", "TASKS.md", "stdout.jsonl"):                               # its one worker, four files in all
        (home.state / "workers" / "000000" / f).write_text("marmalade\n")
    assert "runs of its booked jobs and workers: 5" in run(home)[1]
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and "runs of its booked jobs and workers: 5 erased" in out and not stray.exists()
    assert sql(home, "SELECT count(*) FROM job_runs WHERE room = ?", ROOM)[1] == [(0,)], "a row whose folder went with its run is erased as any"
    assert not any("files of its workers" in ln for ln in out)
    assert "runs of its booked jobs and workers: 0" in run(home)[1]


def a_layer(home, name="4242-ab_12xyz"):
    """What a rehearsal killed with its waiter leaves beside the state folder: its lock, and a whole copy of the ledger."""
    top = home.state.with_name(f"{home.state.name}-rehearse") / name
    (top / "held" / "0").mkdir(parents=True)
    shutil.copy(home.state / "ledger.sqlite", top / "held" / "0" / "ledger.sqlite")
    (top / "lock").touch()
    return top


def kept(home, sha, *lines):
    """The kept file of a rehearsal of `sha` for each of `lines`, that line one of many: by its path, the line."""
    (at := home.state / "rehearse").mkdir(mode=0o700, exist_ok=True)
    out = {at / f"20260109-1010{i:02}-{sha}-abcdef{i:02}.txt": ln for i, ln in enumerate(lines)}
    for p, ln in out.items():
        p.write_text(f"rehearsing {sha}: yerk retention\nlogs: 3 moved to the trash, 9 KB\n\nexit 0 in 1.0 s\n{ln}\nmade ~/a/file\n")
    return out


def test_what_rehearsals_left_goes_each_layer_and_each_kept_file_that_names_the_room_and_none_that_names_another(home):
    """A layer holds a whole copy of the ledger; a kept file every path its run touched, the names of the person's files among them."""
    with open(home.priv / "rooms.toml", "a") as f:
        f.write('\n[rooms.big-oak-room-2]\nchannel = "discord:35"\n')
    book(home, NOTE, HERS_TOO)                                                        # and a note of last week's, which only its row tells
    sql(home, "INSERT INTO job_runs (job, kind, room, folder) VALUES ('tulip-ask', 'note', ?, ''), ('a-watch', 'script', ?, '')", ROOM, ROOM)
    s, proj = "~/.local/state/yerk", project_dir((home.state / "rooms" / ROOM / "work").resolve())
    its = kept(home, "0a1b2c3d", f"gone {s}/rooms/{ROOM}/work/inbox/harbour-plan.txt", f"  {s}/rooms/{ROOM}: 1 made", f"run: yerk room erase {ROOM}", f"changed {s}/logs/{ROOM}.jsonl",
               f"- 10:00:00 a-label#discord:{CH[ROOM]} person: hello", f"gone ~/.claude/projects/{proj}/x.jsonl", f"made ~/private/{ROOM}-attachments/old-letter.txt",
               f"big-oak-room-2 and {ROOM}", f"gone {s}/workers/000000/harbour-plan.txt", "gone /disk/000000/built/harbour-plan.txt",
               "made ~/.config/systemd/user/yerk-job-plum-reminder.timer", f"gone {s}/jobs/tulip-ask/20260108-101010/message")
    others = kept(home, "4d5e6f70", f"gone {s}/rooms/{OTHER}/work/inbox/harbour-plan.txt", f"gone {s}/rooms/big-oak-room-2/work/20260108-000000", "soak-room, oak-rooms, oak-roomy",
                  f"gone ~/.claude/projects/{proj.replace(ROOM, 'big-oak-room-2')}/x.jsonl", "- 10:00:00 a-label#discord:310 person: hello", f"gone {s}/workers/000001/harbour-plan.txt",
                  "made ~/.config/systemd/user/yerk-job-another.timer", f"gone {s}/jobs/a-watch/20260108-101010/stdout")
    (home.state / "rehearse" / "gone.txt").symlink_to("nowhere")                      # as one that goes with its week while they are read
    (home.state / "rehearse" / "a-folder").mkdir()
    tops, said, before = [a_layer(home), a_layer(home, "77-0a1b2c3d")], "rehearsals' copies of the ledger and reports naming it", snap(home.tmp)
    assert f"{said}: {len(its) + 2}" in run(home)[1] and snap(home.tmp) == before, "a dry run counts both and takes neither"
    code, out = run(home, ROOM, ROOM)
    assert [ln for p, ln in its.items() if p.exists()] == [] and [ln for p, ln in others.items() if not p.is_file()] == []
    assert code == 0 and f"{said}: {len(its) + 2} erased" in out and not any(p.exists() for p in tops), out
    assert not any(w in ln.lower() or "/" in ln for ln in out for w in THEIRS)


def test_a_need_whose_rehearsals_command_named_the_room_keeps_nothing_of_that_run(home):
    """The command a risky build is rehearsed with may name a room (`yerk room erase ROOM`), and its need's row keeps it."""
    wait = {"head": "a" * 40, "paths": ["yerk_ai/erase.py"], "plugins": []}

    def need(n, state, room, **more):
        ask = {"room": OWNER_ROOM, "at": "2026-01-02 03:04", "mid": f"m-{n}", "asked": "a", "tried": "b", "needed": f"ability {n}", "shadow": "", "owner": True}
        return {"day": "2026-01-02", "n": n, "ability": f"ability {n}", "pr": n, "asks": [ask], "state": state,
                "rehearsal": {"command": ["yerk", "room", "erase", room], "wait": wait, "unit": "yerk-rehearse-ab12cd", "file": "x.txt", "at": 1.0, "cap": 900, "tries": 1}, **more}

    def held(room):
        deeper = {**wait, "run": {"command": f"yerk room erase {room}", "exit": 0, "seconds": 1.0, "files": "files: 3 gone", "file": "x.txt"}}
        return {"deeper": deeper, "why": pipeline.deeper_why(deeper)}
    rows = [need(1, "held", ROOM, **held(ROOM)), need(2, "rehearsing", ROOM), need(3, "pr", ROOM, owed=[f"yerk room erase {ROOM}", "x"]),
            need(4, "held", ROOM, why=f"its rehearsal failed after 2 fixes: yerk room erase {ROOM}, exit 1"), need(5, "held", f"{ROOM}-2", **held(f"{ROOM}-2"))]
    unread = {**wait, "run": {"not": words.NEED_BAD_COMMAND.format(line=f"yerk room erase {ROOM}; ls")}}
    rows.append(need(6, "held", "x", deeper=unread, why=pipeline.deeper_why(unread)))
    # and main's own run of it, after one that failed: one in it, and one held after both
    both = {**wait, "run": {"command": f"yerk room erase {ROOM}", "exit": 1, "seconds": 1.0, "files": "files: 3 gone", "how": "exit 1 in 1 s, files: 3 gone", "file": "own.txt",
                            "main": {"head": "b" * 40, "file": "mains.txt"}}}
    rows += [need(7, "rehearsing", ROOM), need(8, "held", ROOM, deeper=both, why=pipeline.deeper_why(both))]
    for r in rows[6:]:
        r["rehearsal"] |= {"own": {"file": "own.txt", "at": 1.0, "cap": 900}, "main": "b" * 40, "file": "mains.txt"}
    (store := home.state / needs.STORE).write_text(json.dumps(rows))
    code, out = run(home, ROOM, ROOM)
    got = json.loads(store.read_text())
    assert code == 0 and [r["state"] for r in got] == ["held", "pr", "pr", "held", "held", "held", "pr", "held"], out
    assert [r["rehearsal"] for r in got[6:]] == [{}, {}] and (got[7]["deeper"], got[7]["why"]) == (wait, pipeline.deeper_why(wait))
    assert not re.search(r"(own|mains)\.txt|b{40}", store.read_text()), "neither run is on a row"
    assert not re.search(rf"{ROOM}(?!-2)", store.read_text()) and got[4] == rows[4], "another room's, its name the longer"
    assert (got[0]["deeper"], got[0]["why"]) == (wait, pipeline.deeper_why(wait)) == (got[5]["deeper"], got[5]["why"]) and got[2]["owed"] == [] and got[3]["why"] == words.ERASE_NEED
    page = next((home.priv / "memory").rglob("rules-proposals/2026-01-02.md"), None)
    assert page and not re.search(rf"{ROOM}(?!-2)", page.read_text())


@pytest.mark.parametrize("room, line, near", [("oak_room", "gone ~/.claude/projects/{proj}/x.jsonl", "gone ~/.claude/projects/{proj}s/x.jsonl"),
                                              ("nell-on-yerk", "made ~/private/nell-attachments/letter.txt", "made ~/private/nelly-attachments/letter.txt")])
def test_a_folder_of_the_room_s_that_does_not_say_its_name_names_it_too(home, room, line, near):
    """Its transcripts' has each sign of the name that is no letter or digit as "-", a moved chat's files' its name with no "-on-yerk"."""
    c = erase.Case(home.priv, home.state, room, {"channel": "discord:36"})
    p, other = kept(home, "0a1b2c3d", line.format(proj=c.project), near.format(proj=c.project))
    assert room not in p.read_text() and erase.rehearsed(c, False) == 1 and erase.rehearsed(c, True) == 1 and not p.exists() and other.is_file()


@pytest.mark.parametrize("ends", [True, False])
def test_a_rehearsal_that_goes_is_waited_for_and_one_that_never_ends_is_a_refusal_until_its_lock_goes(home, monkeypatch, ends):
    top, slept = a_layer(home), []
    held = open(top / "lock")
    fcntl.flock(held, fcntl.LOCK_EX)

    def sleep(s):                                          # the wait itself: the run ends in it, or the clock runs out
        slept.append(s)
        held.close() if ends else real(s)
    real = time.sleep
    monkeypatch.setattr(erase, "WAIT", 60.0 if ends else 0.3)

    def stands():
        return {k: v for k, v in snap(home.tmp).items() if "/state/ledger.sqlite" not in k}, ledger_of(home, ROOM)
    before = stands()
    with monkeypatch.context() as m:
        m.setattr(erase.time, "sleep", sleep)
        code, out = run(home, ROOM, ROOM)
    if not ends:
        assert (code, out) == (1, [f"{words.NOT_DONE} refused for now: a job's run for {ROOM} from before, or a rehearsal, still goes; run it again once it has ended"])
        assert stands() == before
        r = retention.run(home.priv, home.state, now=NOW.timestamp())
        assert "error" not in r and "rehearsals" not in r["kinds"] and (top / "held" / "0" / "ledger.sqlite").is_file(), "the sweep leaves it too"
        held.close()
        code, out = run(home, ROOM, ROOM)
    assert code == 0 and slept and not top.exists() and words.ERASE_GONE.format(what=words.ERASE_KINDS["rehearsed"], n=1) in out, out


def test_a_rehearsal_begun_while_the_files_go_is_read_back_as_left(home, monkeypatch):
    """It is no run of the room's, so no hold stops it: its copy of the ledger may be from before the rows went."""
    session, channel, held = erase.KINDS["session"], erase.KINDS["channel"], []

    def early(c, go):                                      # its layer, before the erase comes to what rehearsals left
        if go:
            held.append(open(a_layer(home) / "lock"))
            fcntl.flock(held[0], fcntl.LOCK_EX)
        return session(c, go)

    def last(c, go):                                       # and its words, after
        if go:
            kept(home, "0a1b2c3d", f"gone ~/state/rooms/{ROOM}/work/inbox/harbour-plan.txt", "gone ~/state/workers/000000/harbour-plan.txt", "gone ~/state/workers/000001/x")
        return channel(c, go)
    with monkeypatch.context() as m:
        m.setitem(erase.KINDS, "session", early)
        m.setitem(erase.KINDS, "channel", last)
        code, out = run(home, ROOM, ROOM)
    assert code == 1 and out[0] == f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=ROOM, n=3)}", out
    said = words.ERASE_KINDS["rehearsed"]
    assert words.ERASE_KEPT.format(what=said, n=1, left=3) in out, "one in use is its run's to end"
    held[0].close()
    code, out = run(home, ROOM, ROOM)                      # its worker's row went with the first run: the note it kept says whose folder that is
    assert code == 0 and words.ERASE_GONE.format(what=said, n=3) in out and [p.read_text().split("\n")[4] for p in (home.state / "rehearse").iterdir()] == ["gone ~/state/workers/000001/x"]


def test_an_empty_file_is_no_saved_login_and_anything_with_a_byte_in_it_or_no_plain_file_is_counted_until_it_is_gone(home):
    """Serving a person's room makes its browser's file, empty, before its browser starts: the erased room read "saved logins: 1"."""
    own, said = home.priv / "secrets" / "rooms" / ROOM, words.ERASE_KINDS["logins"]
    assert run(home, ROOM, ROOM)[0] == 0 and logins.ready(home.priv, ROOM) and [p.stat().st_size for p in own.iterdir()] == [0]
    assert words.ERASE_ROW.format(what=said, n=0) in run(home)[1]
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and words.ERASE_GONE.format(what=said, n=0) in out and not own.exists(), "it goes with the rest and is not counted"
    logins.ready(home.priv, ROOM)
    (own / ".shop.x.login.tmp").write_text("s")                                       # one byte of a login a power cut left half written
    (own / "old.login").symlink_to(home.tmp / "nowhere")
    assert words.ERASE_ROW.format(what=said, n=2) in run(home)[1]
    shutil.rmtree(own)
    own.symlink_to(empty := home.tmp / "elsewhere")
    empty.mkdir()
    (empty / "browser.env").write_text("")
    assert words.ERASE_ROW.format(what=said, n=1) in run(home)[1], "the folder a link: counted as what stands, never looked into"


def test_a_run_s_folder_that_goes_as_the_erase_looks_at_it_or_deletes_it_is_no_error_and_the_rest_goes(home, monkeypatch):
    """A script job goes on firing while the room is held, and a run that ended well and said nothing takes its folder with it; the
    nightly sweep takes one that stood. Each here goes between two looks of the erase's, with another after it that must go too."""
    book(home, WATCH)
    first, second = (fire(home, "a-watch", at=time.time() - 60 + i) for i in range(2))
    (stray := home.state / "jobs" / "a-watch" / "20260101-010101").mkdir()            # two no row names
    (after := home.state / "jobs" / "a-watch" / "20260101-010102").mkdir()
    link, opened, went = Path.is_symlink, retention.opened, []

    def at(p, one):
        if p == one and p.is_dir():
            went.append(p)
            shutil.rmtree(p)

    def is_symlink(self):
        at(self, stray)
        return link(self)

    def opens(path, *a):
        at(path, first)
        return opened(path, *a)
    with monkeypatch.context() as m:
        m.setattr(Path, "is_symlink", is_symlink)                                     # the last look at it before its time is read
        m.setattr(retention, "opened", opens)                                         # the last step before it is deleted
        code, out = run(home, ROOM, ROOM)
    assert went == [first, stray] and code == 0 and not second.exists() and not after.exists(), out
    assert words.ERASE_GONE.format(what=words.ERASE_KINDS["workers"], n=4) in out, "its worker, the two its rows name and the stray that stood"


# the daemon's half
@pytest.fixture
def served(monkeypatch, request):
    """test_served_now's install with two sealed rooms of a person each in it, served by its start, [erase] rooms naming both; Discord
    a list, systemd a folder; `erase()` is the command run beside the daemon `y`, whichever stands when it asks."""
    monkeypatch.setitem(CHANNEL, ROOM, 25)
    monkeypatch.setitem(CHANNEL, OTHER, 26)
    monkeypatch.setitem(CH, ROOM, 25)
    b = request.getfixturevalue("box")
    for name, ch, who in ((OTHER, 26, 42), (ROOM, 25, 41)):        # the room erased last in the file: served again, it is last in every table
        (lay := b.priv / "layers" / name).mkdir(parents=True)
        for f in ("persona.md", "rulebook.md"):
            shutil.copy(b.priv / f, lay / f)
        b.add((PERSON + PLAIN).format(name=name, ch=ch, who=who))
        b.chans[ch] = type(b.chans[21])(ch)
    with open(b.priv / "yerkd.toml", "a") as f:
        f.write(LISTED)
    b.cfg = b.home.parent / "cfg1"
    (b.priv / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{b.cfg}", order = 1 }}\n')
    (b.priv / "jobs.toml").write_text("")
    b.http, b.units, b.asked, b.out = Http([]), FakeSystemd(b.home / "units"), [], []

    async def login(private, d):
        async def close():
            pass
        return NS(http=b.http, close=close)

    def control(state, payload, timeout=0.0, **kw):
        b.asked.append(payload["erase"]["step"])
        return asyncio.run(b.y.control(payload))
    monkeypatch.setattr(move, "login", login)
    monkeypatch.setattr(jobs, "Systemd", lambda: b.units)
    monkeypatch.setattr(jobs, "post_control", control)
    monkeypatch.setattr(status, "alive", lambda state: True)
    b.y = b.start()

    def go(room=ROOM):
        b.out.clear()
        return erase.main(b.priv, b.state, room, room, say=b.out.append)
    b.erase = go
    return b


def test_yerkd_holds_the_room_out_of_every_table_while_its_files_go_and_serves_it_again_as_a_start_serves_it(served):
    y = served.y
    was, before = y.rooms[ROOM], asit(y)
    for other, why in ((HOME, words.ERASE_NOT_SEALED), (WALLED, words.ERASE_NOT_LISTED)):
        assert asyncio.run(y.control({"erase": {"room": other, "step": "hold"}})) == {"ok": False, "line": why.format(room=other)}
        assert other in y.rooms and not y.erasing
    was.busy = True
    assert asyncio.run(y.room_erase(ROOM, "hold")) == {"ok": False, "line": words.ERASE_BUSY.format(room=ROOM)} and y.rooms[ROOM] is was
    was.busy = False
    was.rp = proc = Process()
    got = asyncio.run(y.control({"erase": {"room": ROOM, "step": "hold"}}))
    assert got["ok"] and got["token"] and got["at"] <= time.time()
    assert ROOM not in y.rooms and ROOM not in y.room_confs and ROOM not in y.link.names and 25 not in y.link.rooms and proc.closed
    again = asyncio.run(y.room_erase(ROOM, "hold"))
    assert list(y.erasing) == [ROOM] and again["ok"] and again["token"] != got["token"], "a hold asked again is that run's own"
    late = asyncio.run(y.control({"erase": {"room": ROOM, "step": "serve", "token": got["token"]}}))
    assert late == {"ok": False, "anew": True, "served": False, "line": ""} and ROOM not in y.rooms, "a hold that is not this one ends nothing"
    assert asyncio.run(y.control({"erase": {"room": ROOM, "step": "serve", "token": again["token"]}})) == {"ok": True, "served": True, "line": ""}
    assert y.rooms[ROOM] is not was and y.link.rooms[25] is y.rooms[ROOM] and y.link.names[ROOM] == 25 and not y.erasing
    assert y.rooms[ROOM].rp is None and not y.rooms[ROOM].closing
    after = asit(y)
    assert set(after) == set(before)
    for at in before:
        assert after[at] == before[at], at
    assert not asyncio.run(y.room_erase(ROOM, "serve"))["ok"], "nothing held says nothing of when the Room there was made"


def test_a_room_erased_and_served_again_reads_no_saved_login_though_its_browser_s_file_stands_empty(served):
    (own := served.priv / "secrets" / "rooms" / ROOM).mkdir(parents=True, exist_ok=True)
    (own / "shop.login").write_text('{"site": "shop.example", "user": "nell", "password": "s3cret"}')
    assert served.erase() == 0 and served.out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}", served.out
    assert [(p.name, p.stat().st_size) for p in own.iterdir()] == [("browser.env", 0)], "the serve makes it, as a start does"
    out = []
    assert erase.main(served.priv, served.state, ROOM, say=out.append) == 0 and "saved logins: 0" in out, out


def test_what_starts_while_the_hold_judges_the_room_s_block_is_a_refusal_and_nothing_is_dropped(served, monkeypatch):
    """A message whose file is still being saved is in the ledger and not in the room yet: held then, the file would land after the erase."""
    y, real = served.y, served.y.judged
    for start, end, why in ((lambda: y.ledger.inbound_add("991", ROOM, "discord", "person", 4), lambda: y.ledger.inbound_set("991", state="answered"), words.ERASE_BUSY),
                            (lambda: y.ledger.worker_add(id="0000b1", room=ROOM, started=1.0), lambda: y.ledger.worker_set("0000b1", finished=2.0), words.ERASE_WORKER),
                            (lambda: y.transcribing.update({ROOM: ("a", 1, "")}), lambda: y.transcribing.clear(), words.ERASE_READING)):
        with monkeypatch.context() as m:
            m.setattr(y, "judged", lambda name, start=start: (start(), real(name))[1])
            assert asyncio.run(y.room_erase(ROOM, "hold")) == {"ok": False, "line": why.format(room=ROOM)} and ROOM in y.rooms and not y.erasing
        end()
    assert asyncio.run(y.room_erase(ROOM, "hold"))["ok"]


def test_a_wall_built_while_a_room_is_held_names_it_so_its_serve_makes_no_wall_again(served, monkeypatch):
    y, seen = served.y, []
    monkeypatch.setattr("yerk_ai.walls.walled", lambda name, confs, private, state, roots, dirs, accounts, **kw: seen.append((set(confs), set(dirs))) or [])
    y.walled(HOME)
    was = seen[-1]
    assert asyncio.run(y.room_erase(ROOM, "hold"))["ok"] and ROOM not in y.room_confs
    seen.clear()                                           # the hold's own look at the room's block asks for a wall too
    y.walled(HOME)
    assert seen == [was] and ROOM in was[0] & was[1]


def test_d_the_process_ends_on_a_thread_the_loop_goes_on_meanwhile_and_the_hold_answers_once_it_is_over(served):
    """The process ends when the loop has come round for 0.6 s while it was asked to, or after 3 s of a loop that stands still."""
    y, went, begun = served.y, threading.Event(), threading.Event()

    def ends():
        begun.set()
        went.wait(3.0)
    y.rooms[ROOM].rp = proc = Process(ends)

    async def go():
        gaps, last, asked = [], time.monotonic(), asyncio.ensure_future(y.room_erase(ROOM, "hold"))
        while not asked.done():
            await asyncio.sleep(0.005)
            gaps.append(time.monotonic() - last)
            last = time.monotonic()
            if begun.is_set() and sum(gaps) > 0.6 and not went.is_set():
                assert ROOM not in y.rooms and not proc.closed, "the room is out of every table before its process is over"
                went.set()
        return max(gaps), asked.result()
    gap, got = asyncio.run(go())
    assert gap < 0.5, f"yerkd's loop stood still for {gap:.1f} s"
    assert got["ok"] and proc.closed


def test_d_a_process_that_will_not_end_is_a_refusal_for_now_and_the_next_hold_waits_for_the_same_one(served, monkeypatch):
    y, room = served.y, served.y.rooms[ROOM]
    over = [False, False, True]
    room.procs = [NS(over=lambda: over[0])]
    monkeypatch.setattr(room, "gone", lambda up: over.pop(0) if up else True)
    assert asyncio.run(y.room_erase(ROOM, "hold")) == {"ok": False, "line": words.ERASE_ENDING.format(room=ROOM)}
    assert ROOM not in y.rooms and not asyncio.run(y.room_erase(ROOM, "hold"))["ok"]
    assert asyncio.run(y.room_erase(ROOM, "hold"))["ok"] and y.erasing[ROOM].room is None, "and nothing of the old Room is kept"


@pytest.mark.parametrize("restart", [False, True])
def test_e_a_serve_that_fails_says_so_in_its_own_line_and_the_next_run_serves_the_room(served, monkeypatch, restart):
    y = served.y
    real, was = y.room_serve, y.rooms[ROOM]
    monkeypatch.setattr(y, "room_serve", lambda *a: (_ for _ in ()).throw(RuntimeError("the channel is not there")))
    assert served.erase() == 1
    assert served.out[0] == f"{words.NOT_DONE} {words.ERASE_UNSERVED.format(room=ROOM, why=words.ERASE_SERVE)}" and " left" not in served.out[0]
    assert ROOM not in y.rooms and ROOM in y.erasing, "the hold stays, so the next run tries the serve again"
    assert served.erase() == 1 and served.out[0].endswith(words.ERASE_SERVE), "erased is not served: no exit 0 while nobody serves it"
    if restart:
        served.y = y = served.start()
    else:
        monkeypatch.setattr(y, "room_serve", real)
    assert served.erase() == 0 and served.out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
    assert y.rooms[ROOM] is not was and y.link.names[ROOM] == 25 and not y.erasing


def test_f_yerkd_started_again_between_the_hold_and_the_serve_sends_the_command_round_again(served, monkeypatch):
    real, made, last = jobs.post_control, [], {}
    channel = erase.KINDS["channel"]

    def control(state, payload, timeout=0.0, **kw):
        if payload["erase"]["step"] == "serve" and len(made) < served.restarts:
            served.y = served.start()                      # a deploy lands here: its start makes the Room from what stands
            made.append(served.y.rooms[ROOM])
        return real(state, payload, timeout, **kw)

    def gone(c, go):
        last["went"] = time.monotonic()                    # the last kind of each pass: every file went before this
        last["there"] = served.y.rooms.get(ROOM)
        return channel(c, go)
    monkeypatch.setattr(jobs, "post_control", control)
    monkeypatch.setitem(erase.KINDS, "channel", gone)
    served.restarts = 1
    assert served.erase() == 0 and served.asked == ["hold", "serve", "hold", "serve"]
    assert served.out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}" and len(made) == 1
    assert served.y.rooms[ROOM] is not made[0] and last["there"] is None, "the Room that stands was made after the last file went, with none there as they did"
    made.clear()
    served.asked.clear()
    served.restarts = 9
    assert served.erase() == 1 and served.asked == ["hold", "serve"] * erase.ROUNDS and len(made) == erase.ROUNDS == 3
    assert served.out[0] == f"{words.NOT_DONE} {words.ERASE_UNSERVED.format(room=ROOM, why=words.ERASE_ROUNDS.format(n=3))}"


def test_f_a_yerkd_that_starts_or_stops_while_the_files_go_is_no_false_word_either_way(served, monkeypatch):
    up = iter([False, True, True, True, True])                # down at the hold, up once every file went: its Room is made of what stood
    monkeypatch.setattr(status, "alive", lambda state: next(up))
    assert served.erase() == 0 and served.asked == ["hold", "serve"] and served.out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
    alive = [True]
    monkeypatch.setattr(status, "alive", lambda state: alive[0])
    real = jobs.post_control

    def stops(state, payload, timeout=0.0, **kw):
        if payload["erase"]["step"] == "serve":
            alive[0] = False
            raise ConnectionRefusedError
        return real(state, payload, timeout, **kw)
    monkeypatch.setattr(jobs, "post_control", stops)
    assert served.erase() == 0 and served.out[0] == f"{words.DONE} {words.ERASE_DOWN.format(room=ROOM)}"


def test_g_with_no_erase_rooms_set_every_room_is_refused_by_the_command_and_by_yerkd_and_a_list_never_widens_the_walls(served):
    y, conf = served.y, served.priv / "yerkd.toml"
    listed = conf.read_text()
    for text in (listed.replace(LISTED, ""), listed.replace(LISTED, "\n[erase]\nrooms = []\n"), listed.replace(LISTED, '\n[erase]\nrooms = "*"\n')):
        conf.write_text(text)                              # read as the file is now, a running yerkd's side too; a bare string is no list
        for room in (ROOM, OTHER, HOME, HERS):
            assert served.erase(room) == 2 and served.out == [f"{words.NOT_DONE} {words.ERASE_NO_SETTING.format(room=room)}"]
            assert asyncio.run(y.room_erase(room, "hold")) == {"ok": False, "line": words.ERASE_NO_SETTING.format(room=room)}
    assert "[erase] rooms" in words.ERASE_NO_SETTING and "yerkd.toml" in words.ERASE_NO_SETTING
    conf.write_text(listed.replace(LISTED, '\n[erase]\nrooms = ["*"]\n'))
    (served.priv / "rooms.toml").write_text((served.priv / "rooms.toml").read_text().replace("sealed = true\npeople = [42]", "sealed = false\npeople = [42]"))
    for room in (HOME, OTHER):
        assert served.erase(room) == 2 and served.out == [f"{words.NOT_DONE} {words.ERASE_NOT_SEALED.format(room=room)}"]
        assert asyncio.run(y.room_erase(room, "hold"))["ok"] is False
    assert set(y.rooms) >= {ROOM, OTHER, HOME, HERS} and not y.erasing and served.asked == []


def test_a_row_the_ledger_changes_or_deletes_leaves_no_copy_of_it_in_its_file(tmp_path):
    """yerkd's own writes, before any erase: what they leave in a page's unused space no later delete of the row would find."""
    led = Ledger(tmp_path / "ledger.sqlite")
    for i in range(12):
        led.db.execute("INSERT INTO deliveries (key, room, body, state) VALUES (?, ?, ?, 'pending')", (f"k{i}", ROOM, f"quillwort {i} " * 9))
        led.db.execute("UPDATE deliveries SET state = 'sent', note = ? WHERE key = ?", ("n" * 40 * (i + 1), f"k{i}"))
    led.db.execute("DELETE FROM deliveries")
    led.checkpoint()
    led.close()
    assert b"quillwort" not in (tmp_path / "ledger.sqlite").read_bytes()


def test_two_erases_of_one_room_never_run_at_once_and_a_transcripts_run_is_waited_for(served):
    (served.state / "locks").mkdir(exist_ok=True)
    with open(served.state / "locks" / f"erase-{ROOM}.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert served.erase() == 1 and served.out == [f"{words.NOT_DONE} {words.ERASE_TWO.format(room=ROOM)}"] and served.asked == []
    served.y.transcribing[ROOM] = ("a-profile", 3, "")
    assert served.erase() == 1 and served.out == [f"{words.NOT_DONE} {words.ERASE_READING.format(room=ROOM)}"] and ROOM in served.y.rooms
    del served.y.transcribing[ROOM]
    assert served.erase() == 0



# the sweep: the person's words wherever Yerk writes for a room, by its own writers, then looked for everywhere
SAID = {ROOM: "quillwort", OTHER: "saxifrage"}                    # in every word of each person's: found by it, whatever place it is in
SIDS = {ROOM: "0c0c0c0c-0001-4000-8000-000000000001", OTHER: "0c0c0c0c-0002-4000-8000-000000000002"}


def filled(b, room, who, n):
    """The words of one room's person in every place Yerk keeps one: by its own writer where a test can call it, by hand where only
    Claude Code, a crash or another person's tool writes it. `n`: 0 or 1, for ids of its own."""
    y, w, state, priv, rdir = b.y, SAID[room], b.state, b.priv, b.state / "rooms" / room
    ch, units = b.chans[CHANNEL[room]], b.units

    async def turn(mid, text, files=()):
        y.link.loop = asyncio.get_running_loop()
        y.link.people = {**y.link.people, ch.id: frozenset({who})}
        await y.link.on_message(Msg(ch, mid, text, author=who, attachments=files, name=f"{w}-name"))
        await until(lambda: y.ledger.inbound_get(str(mid))["state"] == "answered" and not y.rooms[room].busy, 30)
    asyncio.run(turn(9000 + n, f"my {w} order is late", [Attachment(f"{w}-plan.txt", f"the {w} plan\nkey {KEY}\n".encode(), "text/plain")]))
    # the transcript Claude Code writes, and what it keeps of the session beside it
    sid = str(y.sessions.load()[room]["session_id"])
    proj = b.cfg / "projects" / project_dir((rdir / "work").resolve())
    for p in (proj / f"{SIDS[room]}.jsonl", proj / f"{sid}.jsonl", b.cfg / "file-history" / SIDS[room] / "ab12@v1", b.cfg / "session-env" / sid / "hook-1.sh",
              b.cfg / "todos" / f"{sid}-agent-{sid}.json"):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"text": f"the {w} order"}) + "\n")
    (b.cfg / "sessions").mkdir(exist_ok=True)
    (b.cfg / "sessions" / f"40{n}.json").write_text(json.dumps({"pid": 4, "cwd": str((rdir / "work").resolve()), "name": f"the {w} order"}))
    y.sessions.update(room, transcript=str(proj / f"{sid}.jsonl"))
    # a worker, and the jobs booked for the room, each run by its own unit's step
    wid = f"0000a{n}"
    y.ledger.worker_add(id=wid, room=room, staging=str(state / "workers" / wid), brief=f"look at the {w} order", started=1.0, finished=2.0, exit="done", session_id=sid)
    (state / "workers" / wid).mkdir(parents=True)
    (state / "workers" / wid / "REPORT.md").write_text(f"the {w} order\n")
    path = priv / "jobs.toml"
    path.write_text(path.read_text() + job(f"watch-{n}", "script", room, f'command = "echo the {w} order"\ncap = 1\ndeliver = "silent"')
                    .replace(f'"echo the {w} order"', '"cat words"') + job(f"{w}-note", "note", room, f'message = "ask about the {w} jam"'))
    jobs.sync(path, units, jobs.env_for(priv, state))
    for name, at in ((f"watch-{n}", 60), (f"{w}-note", 50)):
        (f := state / "jobs" / name / time.strftime("%Y%m%d-%H%M%S", time.localtime(t := time.time() - at))).mkdir(parents=True)
        (f / "words").write_text(f"the {w} order\n")
        jobs.run(name, priv, state, units=units, handoff=lambda p: asyncio.run(y.control(p)), now=t)
    for r in y.ledger.inbound_open(room):                          # the note's own turn, which this daemon's workers never start
        y.ledger.inbound_set(str(r["message_id"]), state="answered")
    (state / "logs").mkdir(exist_ok=True)                          # the stream log, and a night's archive of it
    (state / "logs" / f"{room}.jsonl").write_text(f"the {w} order\n")
    with gzip.open(state / "logs" / f"{room}.2026-01-02.jsonl.gz", "wt") as z:
        z.write(f"the {w} order\n")
    # the paste rule's view, off yesterday's day log, and the rest of what the daemon keeps in memory
    y.daily.capture(room, f"77{n}", "person", f"```\n{w} = 1\nprint({w})\n{w} += 2\n```", when=datetime.now(timezone.utc) - timedelta(days=1))
    y.earlier_blocks(room)
    y.pastes.setdefault(room, (("", None), {}))[1][f"{w}-block"] = (w, "a-cite")
    y.timing.append(("hook_calls", {"t": 1.0, "room": room, "session_id": sid, "turn": "", "event": "Stop", "ms": 1.0, "outcome": f"{w} waits to be written"}))
    y.rewrites[f"use-{n}"] = (room, f"trash {w}-plan.txt", f"{w}-plan.txt")
    y.released.add((room, f"{w} released"))
    y.workers.waiting[room] = [NS(id="1", text=f"the {w} report is in", now=False)]
    y.workers.unread[wid] = dict(y.ledger.worker_get(wid))
    y.link.known[who] = f"{w}-name"
    y.link.want[room], y.link.shown[room], y.link.checks[(room, f"{w}-key")] = f"the {w} card", f"the {w} card", y.rooms[room].fits_kept
    y.page.tickets[f"ticket-{n}"] = (f"{room}", time.monotonic() + 60)
    # its page's key and kept words, its settings, its saved logins, a moved chat's file, a need it filed
    read_secret(y.page.key_file(room), create=True)
    write_private(said_file(state, f"page-{room}-17000{n}"), f"typed: the {w} order")
    over = json.loads((rdir / "override.json").read_text()) if (rdir / "override.json").is_file() else {}
    write_private(rdir / "override.json", json.dumps({**over, "sites": [{"id": "61", "name": "a-page"}], "people": [{"id": str(who), "name": f"{w}-name"}]}))
    (own := priv / "secrets" / "rooms" / room).mkdir(parents=True, exist_ok=True)
    (own / "shop.login").write_text(json.dumps({"user": f"{w}-name", "password": f"{w}-pass"}))
    from yerk_ai import context
    (brought := context.attachments_dir(priv, room, y.room_confs[room])).mkdir(parents=True, exist_ok=True)
    (brought / f"{w}-letter.txt").write_text(f"dear {w}\n")
    assert needs.file(y.memory, state, room, f"90{n}", f"to track the {w} order", f"looked for {w}", f"a reader of {w} files", mine=lambda r: False)["ok"]


KEY = "sk-" + "ant-api03-" + "Zq9" * 12                          # a made-up key, built from pieces: what the doctor's scrub looks for


def crashed(b):
    """A power cut in the middle of a line of the day log, of each room's assembled log and transcript, then the doctor's own repair,
    its scrub, the sweep's own move into the trash, and a deploy's copy of the ledger: each copies what it is about to change."""
    day = sorted(b.y.memory.daily.glob("*.md"))[-1]
    sessions = SessionTable(b.state / "sessions.json").load()
    for room, w in SAID.items():
        with open(day, "a") as f:
            f.write(f"- 10:00:00 {room}#discord:{CHANNEL[room]} person: the {w} order\0\0\0\n\0\0\0- 10:00:01 {room}#discord:{CHANNEL[room]} person: {w} key {KEY}\n")
        for p in (b.state / "rooms" / room / "assembled.jsonl", Path(sessions[room]["transcript"])):
            with open(p, "a") as f:
                f.write(json.dumps({"text": f"{w} lived"}) + "\0\0\n")
    assert len(doctor.repair(b.priv, b.state, b.y.memory, set())) == 5
    assert any("scrubbed" in ln for ln in doctor.scrub(b.priv, b.state))
    doctor.save(b.state, time.time(), [], {"at": 1.0, "findings": [f"a key, first rooms/{r}/work/inbox/9000-{w}-plan.txt:2" for r, w in SAID.items()]})
    (b.state / "morning").mkdir()
    (b.state / "morning" / "2026-01-02.txt").write_text("".join(f"a key, first rooms/{r}/work/inbox/{w}-plan.txt:2\n" for r, w in SAID.items()))
    deploy.keep(b.y.ledger, b.state, {"version": 1})
    (aside := b.state / "trash" / "2026-01-02" / "deploy-ledger-101010").mkdir(parents=True)
    shutil.copy(b.state / deploy.KEPT / "before.sqlite", aside / "ledger.sqlite")
    a_layer(b)                                             # and what a rehearsal leaves: the layer of one that was killed, the kept file of each
    kept(b, "0a1b2c3d", *(f"gone ~/state/rooms/{r}/work/inbox/9000/{w}-plan.txt" for r, w in SAID.items()))


def swept(b, monkeypatch):
    """The nightly sweep itself, on a night far enough ahead that all there is now goes into its trash."""
    (b.home / "proc" / "self" / "fd").mkdir(parents=True)          # no process holds a file open, a room's own closed as when it is idle
    for room in (ROOM, OTHER):
        b.y.rooms[room].respec("idle")
    with monkeypatch.context() as m:
        m.setattr(status, "alive", lambda state: False)
        r = retention.run(b.priv, b.state, now=time.time() + 100 * 86400, proc=b.home / "proc")
    assert not r.get("error") and {"jobs", "workers", "transcripts", "ledger"} <= set(r["kinds"]), r


def found_in(b, word):
    """Every file under the install and the account's folder that holds `word`, by its place to how often: its bytes as UTF-8 and
    UTF-16, gzip opened, a database and its log as raw bytes, and its own path."""
    out = {}
    for top in (b.home, b.cfg):
        for p in (p for p in sorted(top.rglob("*")) if p.is_file() and not p.is_symlink()):
            data = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" and p.read_bytes()[:2] == b"\x1f\x8b" else p.read_bytes()
            if n := data.count(word.encode()) + data.count(word.encode("utf-16-le")) + str(p.relative_to(b.home.parent)).count(word):
                out[str(p.relative_to(b.home.parent))] = n
    return out


def reaches(y, word):
    """Every string or bytes the daemon holds that says `word`, by the way to it: its attributes, tables, sets, dataclasses and slots,
    the objects a kept callback or method is of, each once; modules, classes and plain functions are not walked."""
    out, seen, todo = [], set(), deque([("yerkd", y)])
    while todo:
        at, o = todo.popleft()
        if id(o) in seen or isinstance(o, (type, type(os), type(lambda: 0), int, float, type(None))):
            continue
        seen.add(id(o))
        if isinstance(o, (str, bytes)):
            out += [at] if (word if isinstance(o, str) else word.encode()) in o else []
            continue
        if isinstance(o, dict):
            todo += [(f"{at}[{k!r:.40}]", x) for k, v in list(o.items()) for x in (k, v)]
        elif isinstance(o, (list, tuple, set, frozenset, deque)):
            todo += [(f"{at}[]", x) for x in list(o)]
        todo += [(f"{at}.{k}", v) for k, v in list(getattr(o, "__dict__", {}).items())]
        todo += [(f"{at}.{k}", getattr(o, k)) for c in type(o).__mro__ for k in ([c.__slots__] if isinstance(getattr(c, "__slots__", ()), str) else getattr(c, "__slots__", ()))
                 if hasattr(o, k)]
        todo += [(f"{at}.{k}", getattr(o, k)) for k in ("__self__", "func", "args", "keywords", "_args", "_callback") if getattr(o, k, None) is not None]
        if isinstance(o, asyncio.Future) and o.done() and not o.cancelled() and o.exception() is None:
            todo.append((f"{at}.result", o.result()))
    return out


# where the person's words stand before the erase, so a writer that moved or stopped writing is seen here and not passed over: files, by
# a part of their place, then what the daemon holds
PLACES = (f"rooms/{ROOM}/work/inbox/", f"rooms/{ROOM}/assembled.jsonl", f"rooms/{ROOM}/override.json", f"logs/{ROOM}.jsonl", f"logs/{ROOM}.2026",
          "cfg1/projects/", "cfg1/file-history/", "cfg1/session-env/", "cfg1/todos/", "cfg1/sessions/", "state/workers/", "state/jobs/watch-", "/message",
          "private/jobs.toml", "home/units/", "state/needs.json", "rules-proposals/", "memory/daily/", "memory/index.sqlite", "state/ledger.sqlite",
          "deploy-ledger/before.sqlite", "/deploy-ledger-", "-rehearse/4242-", "state/rehearse/", "state/doctor.json", "state/morning/", "secrets/pages/", f"secrets/rooms/{ROOM}/", f"{ROOM}-attachments/",
          "/doctor/oak-room.assembled", "/doctor/-", "backups/doctor-", "backups/scrub-", "/9000.", "/workers/", "/jobs/watch-", "/ledger/", f"/logs/{ROOM}", "/projects/-")
HELD = ("yerkd.pastes", "yerkd.timing", "yerkd.rewrites", "yerkd.released", "yerkd.rooms", "yerkd.link.known", "yerkd.link.want", "yerkd.link.shown",
        "yerkd.workers.waiting", "yerkd.workers.unread")

# the one kind of file that may still say a word of the person's, each with why
STAYS = {"home/yerk-backups/yerk-20260102-041000.tar": "a backup from before: it ages out, and the last lines say when"}


def test_a_no_file_and_nothing_the_daemon_holds_says_a_word_of_the_person_s_and_every_one_of_the_other_s_is_still_there(served, monkeypatch):
    b, w, theirs = served, SAID[ROOM], SAID[OTHER]
    for n, room in enumerate((ROOM, OTHER)):
        filled(b, room, 41 + n, n)
    swept(b, monkeypatch)
    for n, room in enumerate((ROOM, OTHER)):                        # and all of it again, so each place is there and in the trash
        jobs.schedule_remove(b.priv / "jobs.toml", b.units, jobs.env_for(b.priv, b.state), f"{SAID[room]}-note")
        filled(b, room, 41 + n, n + 2)
    crashed(b)
    b.y.daily.capture(HOME, "880", "owner", f"{ROOM} asked about a late order", when=datetime(2026, 1, 1, 12, tzinfo=timezone.utc))
    (b.home / "yerk-backups").mkdir(exist_ok=True)
    (b.home / "yerk-backups" / "yerk-20260102-041000.tar").write_text(f"the {w} order\n")
    idx = memindex.Index(b.y.memory.index_db, b.y.memory.scope)
    idx.sync()
    idx.close()
    before, other, held = found_in(b, w), found_in(b, theirs), {x for x in reaches(b.y, theirs) if "units.calls" not in x}
    assert all(any(at in k for k in before) for at in PLACES), [at for at in PLACES if not any(at in k for k in before)]
    assert all(any(at in k for k in reaches(b.y, w)) for at in HELD), [at for at in HELD if not any(at in k for k in reaches(b.y, w))]
    assert b.erase() == 0, b.out
    assert b.out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
    assert {k: n for k, n in found_in(b, w).items() if k not in STAYS} == {}, "a place Yerk writes for a room that the erase does not look at"
    b.units.calls.clear()                                           # the stand-ins' own records: what systemd was asked, and Discord's
    b.chans[CHANNEL[ROOM]].sent.clear()                             # side of the channel, which the erase empties by its REST (b.http)
    assert reaches(b.y, w) == [], "yerkd still holds a word of the person's"
    after = found_in(b, theirs)
    assert {k: n for k, n in other.items() if after.get(k) != n and ".sqlite" not in k} == {}, "a word of the other person's went"
    assert {k for k in other if ".sqlite" in k and "-" not in Path(k).suffix and "-rehearse/" not in k} <= set(after) and held <= set(reaches(b.y, theirs))
    assert found_in(b, f"{ROOM} asked about a late order"), "a line another room wrote about the person is not touched"
    keys = [b.y.page.key_file(r) for r in (ROOM, OTHER)]
    assert [k.is_file() for k in keys] == [False, True], "the key an address the last person held was made of opens nothing of the next one's"
    assert not any(x in ln for ln in b.out for x in (w, theirs, "/"))
