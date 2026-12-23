"""Checks `yerk room erase ROOM` (erase.py): the person in one customer room taken out of everything Yerk keeps of them, the
room left standing as a new one. The case behind it: a service whose customers each have a sealed room promised them a button
that deletes their account, and its script could erase the site's own data but had no way to take the person out of Yerk: the
room's folder, its transcripts, its lines in the shared day logs, the recall index made from them, the ledger, its saved
logins, the messages in its channel. Covered: the rooms it never erases, whatever is typed; a dry run that prints counts and
never a word and writes nothing; `--go ROOM` taking every kind out while another customer's room, another room's line about
the person and the room's own block and web sender stay byte for byte; the refusals while a turn or a worker runs; a run that
died half way run again; the read-back that says what is left and why; a worker's or a job run's folder that would not go, or is not this command's to
delete, read back as left with the row that names it kept to find it by; a worker that stood on the workers' disk, its ground first
and its record last; and the daemon's half, the room out of every table
while its files go and served again as a start serves it. Every room, person, file and id here is made up."""
from __future__ import annotations

import asyncio
import fcntl
import gzip
import json
import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from discord.utils import time_snowflake
from test_served_now import CHANNEL, HERS, HOME, PERSON, PLAIN, Process, asit, box  # noqa: F401  (a daemon started on a made-up install)

from yerk_ai import cli, erase, jobs, memindex, memory, move, status, words
from yerk_ai.engine import SessionTable, project_dir
from yerk_ai.ledger import Ledger

ROOM, OTHER, OPEN_ROOM, GUEST, OWNER_ROOM = "customer-71-on-yerk", "customer-72-on-yerk", "customer-73-on-yerk", "guest-room", "example-room"
CH = {ROOM: 31, OTHER: 32, OPEN_ROOM: 33, GUEST: 34, OWNER_ROOM: 30}
THEIRS = ("marmalade", "harbour", "tulip", "kettle", "lantern", "s3cret", "nell", "plum")     # the person's words, names and file names
NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


def block(name, more):
    return f'\n[rooms.{name}]\nchannel = "discord:{CH[name]}"\npersona = "persona.md"\nrulebook = "rulebook.md"\n{more}'


def snap(*roots):
    """Every file under `roots` with its bytes, SQLite's own side files aside: what an erase may not have changed."""
    return {str(p): p.read_bytes() for r in roots for p in sorted(Path(r).rglob("*"))
            if p.is_file() and not p.is_symlink() and not p.name.endswith(("-wal", "-shm", ".lock"))}


class Http:
    """Discord's REST as the erase asks it: a channel's messages newest first, many deleted in one call or one."""
    def __init__(self, ids):
        self.ids, self.calls = [str(i) for i in ids], []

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
    """An install with an owner room, two sealed customer rooms that each hold a person, a customer room left unsealed and a
    sealed room of another name; everything Yerk keeps of a room is there for both customers, and Discord is a list."""
    priv, state, cfg = tmp_path / "private", tmp_path / "state", tmp_path / "cfg"
    sealed = 'privacy = "family"\nsealed = true\npeople = [41]\ntools = ["Read"]\n'
    (priv / "secrets").mkdir(parents=True)
    (priv / "rooms.toml").write_text(block(OWNER_ROOM, 'privacy = "owner"\n') + block(ROOM, sealed) + block(OTHER, sealed)
                                     + block(OPEN_ROOM, 'privacy = "family"\npeople = [41]\n') + block(GUEST, sealed))
    (priv / "yerkd.toml").write_text('[discord]\ntoken_file = "discord.token"\nowner = 7\n\n[memory]\ntimezone = "UTC"\n')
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
        (brought := priv / f"{room.removesuffix('-on-yerk')}-attachments").mkdir()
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
    monkeypatch.setattr(move, "login", login)
    monkeypatch.setattr(status, "alive", lambda state: False)
    return NS(priv=priv, state=state, cfg=cfg, tmp=tmp_path, http=http, m=m)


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


@pytest.mark.parametrize("room, why", [(OWNER_ROOM, words.ERASE_NOT_CUSTOMER), (GUEST, words.ERASE_NOT_CUSTOMER), ("customer-7-on-yerk", words.ERASE_NOT_CUSTOMER),
                                       (f"{ROOM}/../{OWNER_ROOM}", words.ERASE_NOT_CUSTOMER), ("customer-79-on-yerk", words.ERASE_NO_ROOM),
                                       (OPEN_ROOM, words.ERASE_NOT_SEALED)])
def test_an_owner_s_room_a_room_of_another_name_and_a_customer_room_left_unsealed_are_never_erased_whatever_is_typed(home, room, why):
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
    assert got == {words.ERASE_KINDS[k]: str(n) for k, n in (("session", 1), ("folder", 11), ("moved", 1), ("logs", 3), ("transcripts", 1), ("workers", 1),
                                                             ("trash", 6), ("logins", 2), ("ledger", 8), ("daylog", 4), ("channel", 153))} | {
        words.ERASE_KINDS["index"]: got[words.ERASE_KINDS["index"]]}
    assert int(got[words.ERASE_KINDS["index"]]) >= 3
    assert not any(w in ln.lower() for ln in out for w in THEIRS), "a dry run said a word of the person's"
    assert not any("/" in ln.replace("customer-NN", "") for ln in out), "a dry run said a path"


def test_go_with_the_name_typed_again_takes_the_person_out_of_everything_and_leaves_the_room_and_every_other_room_as_they_were(home):
    other, others, block_was = of(home, OTHER), ledger_of(home, OTHER), (home.priv / "rooms.toml").read_bytes()
    kept_lines = [ln for ln in lines_of(home) if ln not in lines_of(home, ROOM) and "harbour-plan.txt, text" not in ln]
    assert len(lines_of(home, ROOM)) == 3 and len(lines_of(home, OTHER)) == 1
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
    assert words.ERASE_BACKUPS.format(n=2, day="Jan 16", keep=7) in out, "the night the last backup from before now ages out"
    assert not any(w in ln.lower() for ln in out for w in THEIRS) and all(" left" not in ln for ln in out[:-1])
    # the room stands as a new one: its block, its web sender, nothing else
    assert (home.priv / "rooms.toml").read_bytes() == block_was
    assert {k.rsplit("/", 1)[1]: v for k, v in of(home, ROOM).items()} == {"override.json": json.dumps({"sites": [{"id": "61", "name": "a-page"}]}).encode()}
    assert ROOM not in SessionTable(home.state / "sessions.json").load() and OTHER in SessionTable(home.state / "sessions.json").load()
    assert not (home.priv / "secrets" / "rooms" / ROOM).exists() and not (home.state / "workers" / "000000").exists()
    assert list((home.priv / "customer-71-attachments").iterdir()) == [] and (home.priv / "customer-72-attachments" / "old-letter.txt").is_file()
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
    # and nothing of any other room moved
    assert of(home, OTHER) == other and ledger_of(home, OTHER) == others
    assert sorted(p.name for p in (home.tmp / "yerk-backups").iterdir()) == ["yerk-20260108-041000.tar", "yerk-20260109-041000.tar"]
    # a second run finds nothing and says so
    code, again = run(home, ROOM, ROOM)
    assert code == 0 and again[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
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
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}" and set(ledger_of(home, ROOM).values()) == {0}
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
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}" and not stays.exists(), "the next run found it by its row"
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
    assert code == 1 and words.ERASE_FAILED.format(what=words.ERASE_KINDS["workers"], left=9) in out
    assert json.loads((rec / "worker.json").read_text()) == {"ground": str(g)}, "the record went before the ground it names"
    assert (g / "built" / "notes.md").is_file() and sql(home, "SELECT count(*) FROM workers WHERE room = ?", ROOM)[1] == [(2,)]
    went = refusing(monkeypatch)
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}"
    assert words.ERASE_GONE.format(what=words.ERASE_KINDS["workers"], n=9) in out
    assert not any(p.exists() for p in (g, rec, *spots)) and (other / "s.jsonl").read_text() == "another worker's\n"
    assert went.index(g) < went.index(spots[0]) < went.index(spots[1]) < went.index(rec) and went.index(spots[2]) < went.index(rec)
    assert went.index(spots[3]) < went.index(spots[4]), "a record in the trash names its ground too: its transcripts go first"
    assert sql(home, "SELECT count(*) FROM workers WHERE room = ?", ROOM)[1] == [(0,)]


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
    assert words.ERASE_ROW.format(what=words.ERASE_KINDS["workers"], n=5) in run(home)[1]
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_KEPT.format(what=words.ERASE_KINDS["workers"], n=5, left=5) in out
    assert words.ERASE_KEPT.format(what=words.ERASE_KINDS["ledger"], n=10, left=3) in out
    assert snap(far, aim, rec, shown, hers, told) == before and link.is_symlink() and alias.is_symlink(), "a folder that is no worker's of this install, or behind a link, was touched"
    link.unlink()
    alias.unlink()
    with open(home.priv / "yerkd.toml", "a") as f:
        f.write(f'\n[workers]\nroot = "{far.parent}"\n')
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}" and not far.exists() and not rec.exists()
    assert snap(aim, shown, hers, told) == {k: v for k, v in before.items() if not k.startswith((f"{far}/", f"{rec}/"))}, "what a link aimed at is never the room's"
    assert sql(home, "SELECT count(*) FROM workers WHERE room = ?", ROOM)[1] == [(0,)]


def test_a_channel_that_cannot_be_read_and_a_job_still_booked_for_the_room_are_said_as_left(home, monkeypatch):
    async def down(private, d):
        raise OSError("no network")
    monkeypatch.setattr(move, "login", down)
    (home.priv / "jobs.toml").write_text(f'[jobs.a-reminder]\nkind = "note"\nschedule = "Mon *-*-* 10:00:00"\ntz = "UTC"\nroom = "{ROOM}"\n'
                                         f'message = "the plum jam"\n[jobs.another]\nkind = "note"\nschedule = "Mon *-*-* 10:00:00"\ntz = "UTC"\n'
                                         f'room = "{OTHER}"\nmessage = "the plum jam"\n')
    assert set(jobs.load(home.priv / "jobs.toml")[0]) == {"a-reminder", "another"}
    code, out = run(home)
    assert code == 0 and words.ERASE_UNREAD.format(what=words.ERASE_KINDS["channel"]) in out and words.ERASE_JOBS.format(n=1) in out
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and out[0] == f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=ROOM, n=2)}"
    assert words.ERASE_UNREAD.format(what=words.ERASE_KINDS["channel"]) in out and words.ERASE_JOBS.format(n=1) in out
    assert "plum" not in "\n".join(out) and "a-reminder" not in "\n".join(out)
    assert (home.priv / "jobs.toml").read_text().count("[jobs.") == 2, "a job is never ended here"


def test_a_room_s_folder_that_is_a_link_is_never_followed_and_reads_back_as_left(home):
    elsewhere = home.tmp / "elsewhere"
    shutil.move(home.state / "rooms" / ROOM, elsewhere)
    (home.state / "rooms" / ROOM).symlink_to(elsewhere)
    before = snap(elsewhere)
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_FAILED.format(what=words.ERASE_KINDS["folder"], left=1) not in out
    assert words.ERASE_KEPT.format(what=words.ERASE_KINDS["folder"], n=1, left=1) in out and snap(elsewhere) == before


def test_under_a_running_yerkd_the_room_is_held_first_served_again_only_once_all_read_back_empty_and_a_refusal_erases_nothing(home, monkeypatch):
    asked, answer = [], {"hold": {"ok": False, "line": words.ERASE_BUSY.format(room=ROOM)}, "serve": {"ok": True, "line": ""}}

    def control(state, payload, timeout=0.0, **kw):
        asked.append(payload)
        return answer[payload["erase"]["step"]]
    monkeypatch.setattr(status, "alive", lambda state: True)
    monkeypatch.setattr(jobs, "post_control", control)
    before = snap(home.tmp)
    assert run(home, ROOM, ROOM) == (1, [f"{words.NOT_DONE} {words.ERASE_BUSY.format(room=ROOM)}"])
    assert snap(home.tmp) == before and asked == [{"erase": {"room": ROOM, "step": "hold"}}], "yerkd said a turn runs: nothing erased"
    assert run(home)[0] == 0 and len(asked) == 1, "a dry run asks yerkd for nothing"
    answer["hold"] = {"ok": True, "line": ""}
    real = erase.KINDS["logins"]
    monkeypatch.setitem(erase.KINDS, "logins", lambda c, go: real(c, False))
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and words.ERASE_HELD in out and [p["erase"]["step"] for p in asked[1:]] == ["hold"], "something is left: the room stays held"
    monkeypatch.setitem(erase.KINDS, "logins", real)
    answer["serve"] = {"ok": False, "line": words.ERASE_RESTART}
    code, out = run(home, ROOM, ROOM)
    assert code == 1 and out[-1] == words.ERASE_RESTART and [p["erase"]["step"] for p in asked[2:]] == ["hold", "serve"]
    answer["serve"] = {"ok": True, "line": ""}
    code, out = run(home, ROOM, ROOM)
    assert code == 0 and out[0] == f"{words.DONE} {words.ERASE_DONE.format(room=ROOM)}" and asked[-1] == {"erase": {"room": ROOM, "step": "serve"}}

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


@pytest.fixture
def served(monkeypatch, request):
    """test_served_now's install with a sealed customer room in it, served by its start."""
    monkeypatch.setitem(CHANNEL, ROOM, 25)
    b = request.getfixturevalue("box")
    (lay := b.priv / "layers" / ROOM).mkdir(parents=True)
    for f in ("persona.md", "rulebook.md"):
        shutil.copy(b.priv / f, lay / f)
    b.add((PERSON + PLAIN).format(name=ROOM, ch=25, who=41))
    return b


def test_yerkd_holds_the_room_out_of_every_table_while_its_files_go_and_serves_it_again_as_a_start_serves_it(served):
    y = served.start()
    was, before = y.rooms[ROOM], asit(y)
    for other in (HOME, HERS):
        assert asyncio.run(y.control({"erase": {"room": other, "step": "hold"}})) == {"ok": False, "line": words.ERASE_NOT_CUSTOMER.format(room=other)}
        assert other in y.rooms and not y.erasing
    was.busy = True
    assert asyncio.run(y.room_erase(ROOM, "hold")) == {"ok": False, "line": words.ERASE_BUSY.format(room=ROOM)} and y.rooms[ROOM] is was
    was.busy = False
    was.rp = proc = Process()
    assert asyncio.run(y.control({"erase": {"room": ROOM, "step": "hold"}})) == {"ok": True, "line": ""}
    assert ROOM not in y.rooms and ROOM not in y.room_confs and ROOM not in y.link.names and 25 not in y.link.rooms and proc.closed
    assert list(y.erasing) == [ROOM] and asyncio.run(y.room_erase(ROOM, "hold")) == {"ok": True, "line": ""}, "a hold asked twice holds once"
    assert asyncio.run(y.control({"erase": {"room": ROOM, "step": "serve"}})) == {"ok": True, "line": ""}
    assert y.rooms[ROOM] is not was and y.link.rooms[25] is y.rooms[ROOM] and y.link.names[ROOM] == 25 and not y.erasing
    assert y.rooms[ROOM].rp is None and not y.rooms[ROOM].closing
    after = asit(y)
    assert set(after) == set(before)
    for at in before:
        assert after[at] == before[at], at
    assert asyncio.run(y.room_erase(ROOM, "serve")) == {"ok": True, "line": ""}, "nothing held: nothing to serve"
