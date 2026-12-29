"""Checks retention (retention.py), the daily sweep that keeps the state folder from growing forever, packing old logs and moving what is
past its days to the trash. Covered (Layer 11): each kind on a fixture state folder, private layer and Claude Code home; the guards (a
bound session, one written in the last 24 hours, a room with a turn in flight, a file a process holds open); what is never moved (the
memory tree, the private layer, attachments); the trash's week; a dry run that moves nothing; the morning line; a failure that exits 1."""
import contextlib
import fcntl
import gzip
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from yerk_ai import cli, context, curate, hooks, latency, morning, rehearse, retention, scope, words
from yerk_ai.accounts import Account, Cooldowns, load_accounts
from yerk_ai.config import EXAMPLE_PRIVATE, Unread, roll
from yerk_ai.engine import RoomProcess, RoomSpec, project_dir
from yerk_ai.ledger import Ledger

DAY = 86400.0
NOW = time.mktime((2026, 10, 21, 4, 30, 0, 0, 0, -1))      # 04:30 local, after the timer
BOUND, OLD, FRESH, BUSY = (f"{c * 8}-{c * 4}-{c * 4}-{c * 4}-{c * 12}" for c in "abcd")


def ago(path, days):
    os.utime(path, (NOW - days * DAY, NOW - days * DAY))
    return path


def put(path, text="x", days=0.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return ago(path, days)


def layer(tmp_path, conf=""):
    """A private layer (the example's, with two accounts sharing one projects folder), a state folder with two rooms
    (room-a bound to BOUND, room-b with a turn in flight) and an attachment, and the rooms' project folders."""
    priv, state, home = tmp_path / "private", tmp_path / "state", tmp_path / "home"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    (priv / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{home}/.claude", order = 1 }}\n'
                                        f'two = {{ config_dir = "{home}/.claude-two", order = 2 }}\n')
    (priv / "yerkd.toml").write_text(conf)
    (home / ".claude" / "projects").mkdir(parents=True)
    (home / ".claude-two").mkdir()
    (home / ".claude-two" / "projects").symlink_to(home / ".claude" / "projects")
    for room in ("room-a", "room-b"):
        (state / "rooms" / room / "work").mkdir(parents=True)
    put(state / "rooms" / "room-a" / "work" / "inbox" / "m1" / "photo.png", "p" * 300, days=400)
    (state / "sessions.json").write_text(json.dumps({"room-a": {"session_id": BOUND, "account": "one"}}))
    led = Ledger(state / "ledger.sqlite")
    led.inbound_add("m9", "room-b", "discord:2", "owner", 5)           # received, never answered: a turn in flight
    return priv, state, home / ".claude" / "projects", led


def project(projects, state, room):
    return projects / project_dir((state / "rooms" / room / "work").resolve())


def files(*roots):
    """Every file and folder under the roots with its size and time, the ledger's own files aside."""
    return {str(p): (p.lstat().st_size, p.lstat().st_mtime) for r in roots for p in r.rglob("*")
            if not p.name.startswith("ledger.sqlite")}


def freed(*trees):
    """The disk a delete of the trees gives back, read before the sweep: what a deleted kind (built, pytest) counts."""
    return sum(retention.freed(retention.tree(t)) for t in trees)


def trashed(state):
    """Everything in the state's trash, every day's: a built or pytest tree never waits there."""
    return sorted(str(p.relative_to(state / "trash")) for p in (state / "trash").rglob("*"))


def test_a_stream_log_and_an_assembled_log_are_cut_into_their_day_and_a_day_past_its_days_goes(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    log = put(state / "logs" / "room-a.jsonl", '{"t": 1, "type": "a"}\n{"t": 2, "type": "b"}\n', days=1)
    put(state / "logs" / "room-b.jsonl", '{"t": 3}\n', days=1)                     # its room has a turn in flight
    asm = put(state / "rooms" / "room-a" / "assembled.jsonl", '{"t": 4, "text": "hi"}\n', days=1)
    os.chmod(asm, 0o600)
    yesterday, today = retention.day(NOW - DAY), retention.day(NOW)
    old = put(state / "logs" / f"room-a.{retention.day(NOW - 20 * DAY)}.jsonl.gz", days=20)
    kept = put(state / "logs" / f"room-a.{retention.day(NOW - 10 * DAY)}.jsonl.gz", days=10)
    with open(put(state / "logs" / "room-c.jsonl", '{"t": 5}\n', days=1), "a"):     # a process holds it open
        r = retention.run(priv, state, now=NOW)
    assert "error" not in r and not log.exists() and not asm.exists() and not old.exists() and kept.exists()
    cut = state / "logs" / f"room-a.{yesterday}.jsonl.gz"
    assert gzip.decompress(cut.read_bytes()) == b'{"t": 1, "type": "a"}\n{"t": 2, "type": "b"}\n'
    assert (state / "trash" / today / "logs" / "room-a.jsonl").read_text().count("\n") == 2   # the original waits a week
    acut = state / "rooms" / "room-a" / f"assembled.{yesterday}.jsonl.gz"
    assert gzip.decompress(acut.read_bytes()) == b'{"t": 4, "text": "hi"}\n' and acut.stat().st_mode & 0o777 == 0o600
    assert (state / "trash" / today / "logs" / old.name).exists()
    assert (state / "logs" / "room-b.jsonl").exists() and (state / "logs" / "room-c.jsonl").exists()
    assert r["kinds"]["logs"][0] == 2 and r["kinds"]["assembled"][0] == 1
    put(state / "logs" / "room-a.jsonl", '{"t": 6}\n', days=1)                     # a second cut the same day adds to it
    retention.run(priv, state, now=NOW + 60)
    assert gzip.decompress(cut.read_bytes()).endswith(b'{"t": 2, "type": "b"}\n{"t": 6}\n')


def test_a_rolled_assembled_log_loses_nothing_and_curate_reads_the_weeks_parts_in_order(tmp_path, monkeypatch):
    """F3-05: past RECORD_MAX the log rolled to .1, the next roll overwrote it and the sweep never cut a .1 (seen live: a busy
    room's archive held only 46 minutes of 367 turns), and curate's weekly count of the rules that rode read the live file
    alone. Three rolls in a day: every row stays, the sweep cuts each part into that day's archive in order, and curate
    reads the week's archives, then the parts, then the live file."""
    priv, state, projects, led = layer(tmp_path)
    room = state / "rooms" / "room-a"
    monkeypatch.setattr(hooks, "RECORD_MAX", 600)                                  # three rows to a part
    with monkeypatch.context() as m:
        for i in range(12):
            m.setattr(hooks.time, "time", lambda i=i: NOW - DAY + 60 * i)
            hooks.record(state, "room-a", "message", f"s{i}", {"p": 1}, "w" * 150, topic_rules=[f"job{i % 2}"])
    assert {json.loads(x)["session_id"] for p in room.glob("assembled.jsonl*") for x in p.read_text().splitlines()} == {f"s{i}" for i in range(12)}
    assert curate.rides(state, ["room-a"], NOW - 7 * DAY) == (12, {"job0": 6, "job1": 6})
    for p in room.glob("assembled.jsonl*"):
        ago(p, 1)
    assert retention.main(priv, state, now=NOW) == 0 and not list(room.glob("assembled.jsonl*"))
    cut = gzip.decompress((room / f"assembled.{retention.day(NOW - DAY)}.jsonl.gz").read_bytes()).decode().splitlines()
    assert [json.loads(x)["session_id"] for x in cut] == [f"s{i}" for i in range(12)]
    hooks.record(state, "room-a", "message", "s12", {"p": 1}, "w", topic_rules=["job0"])
    assert curate.rides(state, ["room-a"], NOW - 7 * DAY) == (13, {"job0": 7, "job1": 6})
    assert curate.rides(state, ["room-a"], NOW - DAY + 60 * 6) == (7, {"job0": 4, "job1": 3})     # a row before `since` is not counted


def rolls(log, *parts, live="", days=0.0):
    """The log at `log` as a room's process starts leave it (config.roll): each of `parts` (its row, its last write `days` ago) a part of its own, then `live`."""
    for text, ago_ in parts:
        roll(put(log, text, ago_))
    return put(log, live, days)


def unzipped(folder):
    return {p.name: gzip.decompress(p.read_bytes()).decode() for p in folder.glob("*.gz")}


@pytest.mark.parametrize("room, live", [("room-b", True), ("room-a", False)], ids=["at-work", "at-rest"])
def test_the_parts_of_a_log_are_packed_whatever_its_room_is_doing_and_the_log_of_one_at_work_is_left(tmp_path, room, live):
    """The busiest room was at work at every sweep, and its process held the one log for its life: 2 GB in six days, none of it packed. What a process start
    rolled the log to goes into the archive of its day, two parts of one day in their order; the log a room at work writes stays, and one at rest goes as ever."""
    priv, state, projects, led = layer(tmp_path)
    log = rolls(state / "logs" / f"{room}.jsonl", ("a\n", 2), ("b\n", 1.01), ("c\n", 1), live="d\n", days=1)
    asm = rolls(state / "rooms" / room / "assembled.jsonl", ("e\n", 1.01), ("f\n", 1), live="g\n", days=1)
    two, one = retention.day(NOW - 2 * DAY), retention.day(NOW - DAY)
    r = retention.run(priv, state, now=NOW)
    assert "error" not in r and r["kinds"]["logs"][0] == 4 - live and r["kinds"]["assembled"][0] == 3 - live
    assert [p.name for p in (state / "logs").glob("*.jsonl*") if p.suffix != ".gz"] == [log.name] * live and asm.exists() == live
    assert unzipped(state / "logs") == {f"{room}.{two}.jsonl.gz": "a\n", f"{room}.{one}.jsonl.gz": "b\nc\n" + "d\n" * (not live)}
    assert unzipped(state / "rooms" / room) == {f"assembled.{one}.jsonl.gz": "e\nf\n" + "g\n" * (not live)}
    trash = state / "trash" / retention.day(NOW)                                   # the originals wait the trash's week, as every log's did
    assert "".join(sorted(p.read_text()[0] for p in trash.rglob("*.jsonl*"))) == ("abcef" if live else "abcdefg")
    if live:
        roll(log)                                                                 # the room's next process: its number begins anew, the archive goes on
        ago(put(log, "h\n"), 0), ago(state / "logs" / f"{room}.jsonl.1", 1)
        retention.run(priv, state, now=NOW + 60)
        assert unzipped(state / "logs")[f"{room}.{one}.jsonl.gz"] == "b\nc\nd\n" and log.read_text() == "h\n"


def test_a_part_a_process_still_writes_in_and_what_came_after_it_wait_for_the_next_sweep(tmp_path):
    """A room's copy that compacts starts beside its live process and rolls the log under it: that one writes on in the part. It is left, and the part after it
    too, or an archive's rows would be out of order."""
    priv, state, projects, led = layer(tmp_path)
    log = rolls(state / "logs" / "room-b.jsonl", ("a\n", 1.02), ("b\n", 1.01), ("c\n", 1), live="d\n")
    one = retention.day(NOW - DAY)
    with open(state / "logs" / "room-b.jsonl.2", "a"):
        r = retention.run(priv, state, now=NOW)
    assert "error" not in r and unzipped(state / "logs") == {f"room-b.{one}.jsonl.gz": "a\n"}
    assert sorted(p.name for p in (state / "logs").glob("*.jsonl*") if p.suffix != ".gz") == ["room-b.jsonl", "room-b.jsonl.2", "room-b.jsonl.3"]
    assert retention.run(priv, state, now=NOW + 60)["kinds"]["logs"][0] == 2 and unzipped(state / "logs") == {f"room-b.{one}.jsonl.gz": "a\nb\nc\n"}
    assert log.read_text() == "d\n"


class Under:
    """The open log of a process, a whole sweep coming between the making of its next line and the write."""
    def __init__(self, f, sweep):
        self.f, self.sweep = f, sweep

    def write(self, line):
        self.sweep()
        return self.f.write(line)

    def __getattr__(self, name):
        return getattr(self.f, name)


@pytest.mark.parametrize("taken", ["its-log", "the-part-its-log-was-rolled-to", "as-it-writes-a-line"])
def test_a_process_that_starts_between_the_sweep_s_asking_and_its_move_loses_no_line_to_the_trash(tmp_path, monkeypatch, taken):
    """The sweep asks once who is at rest and which files are open. A room's process that opened its log after that wrote on in the file the sweep had moved, and a week
    later those lines were gone. Each is in the log now, or in the archives; and a sweep that takes the file under the very line being written loses not that one either."""
    priv, state, projects, led = layer(tmp_path)
    log, wrote, real, note, at = put(state / "logs" / "room-a.jsonl", '{"before": 1}\n'), [], retention.in_flight, RoomProcess._note, time.localtime
    monkeypatch.setenv("YERK_CLAUDE", str(Path(__file__).with_name("fake_claude.py")))
    rp = RoomProcess(RoomSpec(room="room-a", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), state, log=log)

    def asked(*a):
        assert "room-a" not in (busy := real(*a))
        if taken != "as-it-writes-a-line":
            rp.start()
            rp.read_turn(rp.send("one"), 20)
        if taken == "the-part-its-log-was-rolled-to":           # by a copy that starts beside it, which writes the log from here
            roll(log)
            log.write_text('{"after": 1}\n')
        return busy

    def sweep(now=NOW):
        assert "error" not in retention.run(priv, state, now=now)
    try:
        with monkeypatch.context() as m:
            m.setattr(time, "localtime", lambda t=None: at(NOW if t is None else t))      # the sweep's own day, so that the start rolls nothing
            m.setattr(RoomProcess, "_note", lambda self, obj: (wrote.append(json.dumps(obj)[1:]), note(self, obj))[1])
            m.setattr(retention, "in_flight", asked)
            if taken == "as-it-writes-a-line":
                rp.start()
                m.setattr(retention, "held", lambda proc=None: set())                    # as the sweep looked before this process began
                rp._log = Under(rp._log, sweep)
            else:
                sweep()
            rp.read_turn(rp.send("two"), 20)
            assert [p for p in log.parent.iterdir() if p.suffix != ".gz"] == [log] and os.path.samestat(os.fstat(rp._log.fileno()), os.stat(log))
            rp.close()
    finally:
        rp.close()
    kept = log.read_text() + "".join(unzipped(log.parent).values())
    assert [x for x in ('"before": 1}', *['"after": 1}'] * (taken == "the-part-its-log-was-rolled-to"), *wrote) if x not in kept] == [] and len(wrote) > 6
    sweep(NOW + DAY)
    assert not log.exists() and wrote[-1] in "".join(unzipped(log.parent).values()), "once the process is over its log is packed as any other"


def test_a_log_that_is_gone_altogether_is_begun_anew_with_the_line_that_went_into_it(tmp_path):
    """Deleted by hand, or moved to another disk, a log has no name left anywhere: what its process wrote on in it was gone as that process ended."""
    log = put(tmp_path / "logs" / "room-a.jsonl", '{"before": 1}\n')
    rp = RoomProcess(RoomSpec(room="room-a", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path, log=log)
    rp._log = open(log, "a")
    log.unlink()
    for n in (1, 2):
        rp._note({"n": n})
    rp._log.close()
    assert [json.loads(x)["n"] for x in log.read_text().splitlines()] == [1, 2]


def test_the_parts_of_a_room_at_work_are_packed_after_all_that_hangs_on_who_was_at_rest(tmp_path, monkeypatch):
    """A long part takes minutes, and a room that was at rest as the sweep began may be at work before it is done: what goes of that room, its scratch, has gone
    before the first row of the busy room's part is cut, so no turn that began meanwhile loses a file."""
    priv, state, projects, led = layer(tmp_path)
    rolls(state / "logs" / "room-b.jsonl", ("a\n", 1), live="b\n")
    draft, there, real = put(state / "rooms" / "room-a" / "work" / "draft.txt", days=40), [], gzip.open

    def cut(path, *args, **kw):
        if Path(path).name.startswith("room-b."):
            there.append(draft.exists())
        return real(path, *args, **kw)
    monkeypatch.setattr(retention.gzip, "open", cut)
    assert "error" not in retention.run(priv, state, now=NOW) and there == [False]


def test_a_row_is_counted_once_by_the_latency_bench_in_a_part_and_once_it_is_packed(tmp_path):
    """The bench knew a log's first part alone, so a row in any other was in no count; a row that is in a part and in its archive would be in it twice."""
    priv, state, projects, led = layer(tmp_path)

    def row(read):
        return json.dumps({"t": NOW - DAY, "e": {"type": "result", "usage": {"input_tokens": 1, "cache_read_input_tokens": read}}}) + "\n"

    def recall(ms):
        return json.dumps({"t": NOW - DAY, "event": "message", "recall_ms": ms}) + "\n"
    rolls(state / "logs" / "room-b.jsonl", *((row(10 ** n), 1) for n in range(11)), live=row(10 ** 11), days=1)
    rolls(state / "rooms" / "room-b" / "assembled.jsonl", (recall(1), 1), (recall(2), 1), (recall(3), 1), live=recall(4), days=1)

    def counted():
        rows = {(r["what"], r["room"]): r for r in latency.bench(state, 7, NOW)["rows"]}
        return rows["cache", "room-b"]["n"], rows["recall", "room-b"]["n"], rows["recall", "room-b"]["median"]
    assert counted() == (12, 4, 2.5)
    retention.run(priv, state, now=NOW)
    assert not list((state / "logs").glob("room-b.jsonl.*")) and counted() == (12, 4, 2.5)
    assert sum(r["e"]["usage"]["cache_read_input_tokens"] for _, r in latency.records(state / "logs", "*.jsonl*", NOW - 7 * DAY, NOW, "result")) == 111111111111


def test_a_busy_rooms_old_sessions_go_and_the_ones_somebody_may_go_back_to_stay(tmp_path):
    """A room at work at every sweep kept each session it ever had. One past its days that no record names goes; the one the room is on stays, the one a
    standing move names, one a process holds open and one written in the last 24 hours; and its work files stay whole, since a turn may be about to use one."""
    priv, state, projects, led = layer(tmp_path, "[retention]\ntranscripts = 1\n")
    moved, held_ = ("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee", "ffffffff-ffff-ffff-ffff-ffffffffffff")
    b, table = project(projects, state, "room-b"), json.loads((state / "sessions.json").read_text())
    (state / "sessions.json").write_text(json.dumps({**table, "room-b": {"session_id": BUSY, "account": "one"}}))
    (state / "rooms" / "room-b" / "moved.json").write_text(json.dumps({"from": moved, "at": NOW - DAY}))
    stay = [put(b / f"{BUSY}.jsonl", days=40), put(b / BUSY / "tool-results" / "r.txt", days=40), put(b / f"{moved}.jsonl", days=3), put(b / f"{held_}.jsonl", days=3),
            put(b / f"{FRESH}.jsonl", days=23 / 24), put(state / "rooms" / "room-b" / "work" / "draft.txt", days=40)]
    gone = [put(b / f"{OLD}.jsonl", days=2), put(b / "rotated" / f"{OLD}.1792437160.jsonl", days=40)]
    with open(b / f"{held_}.jsonl"):
        r = retention.run(priv, state, now=NOW)
    assert "error" not in r and all(p.exists() for p in stay) and not [p for p in gone if p.exists()] and r["kinds"]["transcripts"][0] == 2
    assert (state / "trash" / retention.day(NOW) / "projects" / b.name / f"{OLD}.jsonl").exists() and "scratch" not in r["kinds"]


def test_a_bound_session_survives_and_an_unbound_one_past_its_window_moves_with_its_folder(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\ntranscripts = 1\n")
    a = project(projects, state, "room-a")
    bound = put(a / f"{BOUND}.jsonl", days=40)
    old = put(a / f"{OLD}.jsonl", days=25 / 24)                                   # 25 hours, unbound
    put(a / OLD / "tool-results" / "r.txt", days=25 / 24)
    ago(a / OLD / "tool-results", 25 / 24), ago(a / OLD, 25 / 24)
    rotated = put(a / "rotated" / f"{OLD}.1792437160.jsonl", days=40)              # a copy the box once moved aside
    other = put(a / "memory" / "notes.md", days=400)                               # not a session's: never touched
    r = retention.run(priv, state, now=NOW)
    assert bound.exists() and other.exists()
    assert not old.exists() and not (a / OLD).exists() and not rotated.exists()
    trash = state / "trash" / retention.day(NOW) / "projects" / a.name
    assert (trash / old.name).exists() and (trash / OLD / "tool-results" / "r.txt").exists() and (trash / "rotated" / rotated.name).exists()
    assert r["kinds"]["transcripts"][0] == 3                                       # two accounts, one folder: once


def test_a_transcript_written_in_the_last_24_hours_stays_whatever_the_setting(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\ntranscripts = 0.01\n")
    fresh = put(project(projects, state, "room-a") / f"{FRESH}.jsonl", days=23 / 24)
    with open(put(project(projects, state, "room-a") / f"{OLD}.jsonl", days=3)):  # held open: never moved
        retention.run(priv, state, now=NOW)
    assert fresh.exists() and (project(projects, state, "room-a") / f"{OLD}.jsonl").exists()


def test_a_standing_moves_two_transcripts_stay_past_their_days_and_go_once_it_stands_no_more(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\ntranscripts = 1\n")
    old = put(project(projects, state, "room-a") / f"{OLD}.jsonl", days=3)          # the session a room was moved from
    copy = put(project(projects, state, "room-a") / "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee.jsonl", days=3)   # the copy a record of before 2026-12-26 names
    rec = state / "rooms" / "room-a" / "moved.json"
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps({"from": OLD, "copy": "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee", "at": NOW - DAY}))
    retention.run(priv, state, now=NOW)
    assert old.exists() and copy.exists()                                           # the move stands: neither is swept
    rec.write_text(json.dumps({"from": OLD, "copy": "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee", "at": NOW - 15 * DAY, "since": NOW - 15 * DAY}))
    retention.run(priv, state, now=NOW)
    assert not old.exists() and not copy.exists()                                   # it stands no more: both go by their days


def test_an_attachment_never_moves_and_its_size_is_said(tmp_path, capsys):
    priv, state, projects, led = layer(tmp_path, "[retention]\nlogs = 1\nassembled = 1\ntranscripts = 1\nworkers = 1\ntrash = 1\n")
    photo = state / "rooms" / "room-a" / "work" / "inbox" / "m1" / "photo.png"
    mem = put(state / "memory" / "daily" / "2025-09-01.md", "- a line\n", days=400)          # the memory tree: never a kind
    assert retention.main(priv, state, now=NOW) == 0
    assert photo.read_text() == "p" * 300 and mem.read_text() == "- a line\n"
    assert retention.run(priv, state, dry=True, now=NOW)["kept"] == 300
    assert cli.main(["retention", "--dry-run", "--private", str(priv), "--state", str(state)]) == 0
    out = capsys.readouterr().out
    assert "inbox and KEEP folders: 300 bytes, kept" in out and "transcripts: 0 would be moved to the trash, 0 bytes" in out


def test_the_trash_empties_after_7_days_a_rooms_scratch_after_1_and_nothing_else_is_deleted(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    gone = put(state / "trash" / retention.day(NOW - 8 * DAY) / "logs" / "room-a.jsonl", "old")
    stays = put(state / "trash" / retention.day(NOW - 6 * DAY) / "logs" / "room-a.jsonl", "newer")
    week = put(state / "trash" / retention.day(NOW - 2 * DAY) / "rooms" / "room-a" / "assembled.jsonl", "a")   # not scratch: a week
    sgone = put(state / "trash" / "scratch" / retention.day(NOW - 2 * DAY) / "rooms" / "room-a" / "work" / "r.pgm", "rr")
    sstays = put(state / "trash" / "scratch" / retention.day(NOW - DAY) / "rooms" / "room-a" / "work" / "s.pgm", "s")
    disk = [p.stat().st_blocks * 512 for p in (gone, sgone)]                     # what each delete gives back (FB-01)
    r = retention.run(priv, state, now=NOW)
    assert not gone.parent.parent.exists() and stays.exists() and r["kinds"]["trash"] == [1, disk[0]]
    assert not sgone.parent.parent.parent.parent.exists() and sstays.exists() and week.exists() and r["kinds"]["scratch_trash"] == [1, disk[1]]
    assert oct((state / "trash").stat().st_mode & 0o777) == "0o700"


def test_a_rooms_own_trash_empties_a_days_folder_after_7_days_mid_turn_too_and_never_through_a_link(tmp_path):
    """What a room's deletes became (gates.moved: work/.trash/<day>/<time>-<id>/) waits the trash's week, then goes for good, also in a
    room at work as the sweep runs: one that is so every night kept each of its days."""
    priv, state, projects, led = layer(tmp_path)
    own_a, own_b = (state / "rooms" / r / "work" / ".trash" for r in ("room-a", "room-b"))
    gone = put(own_a / retention.day(NOW - 8 * DAY) / "101500-0a1b2c" / "draft.txt", "old")
    stays = put(own_a / retention.day(NOW - 6 * DAY) / "101500-0a1b2c" / "draft.txt", "newer")
    busy = put(own_b / retention.day(NOW - 8 * DAY) / "101500-0a1b2c" / "draft.txt", "mid-turn")     # room-b: a turn in flight
    fresh = put(own_b / retention.day(NOW) / "101500-0a1b2c" / "draft.txt", "just deleted")
    away = put(tmp_path / "elsewhere" / retention.day(NOW - 30 * DAY) / "mine.txt", "not the room's")
    (state / "rooms" / "room-c" / "work").mkdir(parents=True)
    (state / "rooms" / "room-c" / "work" / ".trash").symlink_to(tmp_path / "elsewhere")         # a link: never followed
    disk = sum(p.stat().st_blocks * 512 for p in (gone, busy))                   # what their deletes give back
    r = retention.run(priv, state, now=NOW)
    assert not gone.parent.parent.exists() and not busy.parent.parent.exists() and not r.get("error")
    assert stays.exists() and fresh.exists() and away.exists()
    assert r["kinds"]["trash"] == [2, disk]
    assert r["scratch"] == {}                                                    # the room's trash is never its scratch


def test_a_read_only_folder_in_a_rooms_trash_goes_with_its_day_and_a_day_that_will_not_go_keeps_no_other_trash_full(tmp_path, monkeypatch):
    """A room's `rm -r` moves a folder whole, a read-only one in it too (a module cache, `chmod a-w`), which rmtree alone cannot
    empty: the sweep gives its owner write back. A day's folder that still will not go fails the sweep, counted nowhere, and every
    trash after it is still emptied; a room's sorts before the state folder's own."""
    priv, state, projects, led = layer(tmp_path)
    old = retention.day(NOW - 9 * DAY)
    cache = put(state / "rooms" / "room-a" / "work" / ".trash" / old / "101500-0a1b2c" / "mod" / "pkg" / "a.go", "package a").parent
    for d in (cache, cache.parent):
        d.chmod(0o555)
    later = put(state / "rooms" / "room-c" / "work" / ".trash" / old / "101500-0d1e2f" / "x.txt", "x")
    mine = put(state / "trash" / old / "logs" / "room-a.jsonl", "{}")
    r = retention.run(priv, state, now=NOW)
    assert not r.get("error") and r["kinds"]["trash"][0] == 3
    assert not any(p.exists() for p in (cache.parents[2], later.parents[1], mine.parents[1]))
    stuck = put(state / "rooms" / "room-a" / "work" / ".trash" / old / "101500-0a1b2c" / "y.txt", "y").parents[1]
    later, mine = put(later, "x"), put(mine, "{}")
    real = shutil.rmtree

    def rmtree(path, **k):                                                       # a folder rmtree cannot delete, whatever its modes
        if (Path(os.readlink(f"/proc/self/fd/{k['dir_fd']}")) / path if k.get("dir_fd") is not None else path) == stuck:
            raise PermissionError(13, "Permission denied", str(path))
        real(path, **k)
    monkeypatch.setattr(shutil, "rmtree", rmtree)
    r = retention.run(priv, state, now=NOW)
    assert r["error"].startswith("PermissionError") and r["why"] == "Permission denied" and r["kinds"]["trash"][0] == 2
    assert stuck.exists() and not later.parents[1].exists() and not mine.parents[1].exists()


def test_a_link_for_a_days_folder_or_inside_one_is_never_followed_by_the_sweep(tmp_path):
    """From the deeper check: in a room's trash a day's folder that is a link is no folder of the trash's and is left, with no
    error; a link inside a real day's folder goes with it as a link, the folder it names untouched, its modes too."""
    priv, state, projects, led = layer(tmp_path)
    own = state / "rooms" / "room-a" / "work" / ".trash"
    old, older = retention.day(NOW - 9 * DAY), retention.day(NOW - 12 * DAY)
    away = put(tmp_path / "elsewhere" / "mine.txt", "not the room's")
    gone = put(own / old / "101500-0a1b2c" / "draft.txt", "old")
    (own / old / "101500-0a1b2c" / "door").symlink_to(away.parent)               # a link inside a day's folder
    (own / older).symlink_to(away.parent)                                        # a day's folder that is a link
    away.parent.chmod(0o555)
    try:
        r = retention.run(priv, state, now=NOW)
        assert not r.get("error") and not gone.parent.parent.exists() and r["kinds"]["trash"][0] == 1
        assert (own / older).is_symlink() and away.read_text() == "not the room's"
        assert away.parent.stat().st_mode & 0o777 == 0o555
    finally:
        away.parent.chmod(0o755)


def test_opened_gives_back_the_owners_own_bits_alone_and_passes_a_link_by(tmp_path):
    """From the deeper check: a folder left read-only gets its owner's read, write and search back and nothing for anyone
    else, and a link to a folder is passed by, the folder it names as it was."""
    top, away = tmp_path / "day", tmp_path / "elsewhere"
    (top / "a" / "b").mkdir(parents=True)
    away.mkdir()
    (top / "a" / "door").symlink_to(away)
    for p, m in ((top / "a" / "b", 0o555), (top / "a", 0o500), (away, 0o555)):
        p.chmod(m)
    try:
        retention.opened(top)
        assert [p.stat().st_mode & 0o777 for p in (top / "a", top / "a" / "b", away)] == [0o700, 0o755, 0o555]
    finally:
        for p in (top / "a", away):
            p.chmod(0o755)


def test_the_trash_says_the_disk_its_delete_gave_back_never_the_files_lengths(tmp_path, capsys):
    """FB-01: a finished test run's sparse file 1 GB long holds no block, and a file linked from outside the trash keeps its
    blocks, so neither is disk the delete gave back; the line and retention.json say the report's blocks alone."""
    priv, state, projects, led = layer(tmp_path)
    old = state / "trash" / retention.day(NOW - 8 * DAY) / "workers" / "aaaaaa"
    os.truncate(put(old / "runs" / "sparse.img", ""), 1 << 30)
    report = put(old / "REPORT.md", "r" * 5000)
    os.link(put(tmp_path / "elsewhere" / "kept.txt", "k" * 9000), old / "linked.txt")
    freed = report.stat().st_blocks * 512
    assert retention.main(priv, state, dry=True, now=NOW) == 0 and old.exists()
    assert f"trash: 1 would be deleted, {words.size(freed)}" in capsys.readouterr().out
    assert retention.main(priv, state, now=NOW) == 0 and not old.exists() and (tmp_path / "elsewhere" / "kept.txt").exists()
    assert f"trash: 1 deleted, {words.size(freed)}" in capsys.readouterr().out
    assert json.loads((state / retention.LAST).read_text())["kinds"]["trash"] == [1, freed]


def test_old_timing_rows_go_to_the_trash_then_leave_the_ledger_and_the_wal_is_checkpointed(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    old = led.outbound(sent=NOW - 100 * DAY, room="room-a", kind="reply", message_id="o1", inbound="m1")
    new = led.outbound(sent=NOW - 10 * DAY, room="room-a", kind="reply", message_id="o2", inbound="m2")
    led.many([("hook_calls", {"t": NOW - 100 * DAY, "room": "room-a", "event": "Stop", "ms": 3.0, "outcome": "ok"}),
              ("hook_calls", {"t": NOW - DAY, "room": "room-a", "event": "Stop", "ms": 4.0, "outcome": "ok"})])
    turn = led.record(room="room-a", started=NOW - 200 * DAY, outcome="ok")       # not a timing table: kept
    r = retention.run(priv, state, now=NOW)
    assert [x["id"] for x in led.rows(10, "outbound")] == [new] and len(led.rows(10, "hook_calls")) == 1
    assert led.rows(10)[0]["id"] == turn and led.inbound_get("m9")
    links = led.older("message_links", "pos", 99)
    assert [(x["row_key"], x["message_id"]) for x in links if x["tbl"] == "outbound"] == [(str(new), "m2")]
    kept = gzip.decompress((state / "trash" / retention.day(NOW) / "ledger" / "outbound.jsonl.gz").read_bytes())
    assert json.loads(kept)["id"] == old and r["kinds"]["ledger"][0] == 2
    assert (state / "ledger.sqlite-wal").stat().st_size == 0


def test_a_finished_workers_folder_and_its_transcript_go_after_their_days_and_no_other(tmp_path, monkeypatch):
    priv, state, projects, led = layer(tmp_path)
    for wid, finished in (("aaaaaa", NOW - 31 * DAY), ("bbbbbb", NOW - 29 * DAY), ("cccccc", None)):
        put(state / "workers" / wid / "REPORT.md", days=40)
        put(projects / project_dir((state / "workers" / wid).resolve()) / f"{OLD}.jsonl", days=40)
        led.worker_add(id=wid, room="room-a", staging=str(state / "workers" / wid), started=NOW - 40 * DAY, finished=finished)
    put(tmp_path / "elsewhere" / "dddddd" / "REPORT.md", days=40)                  # outside the workers root
    led.worker_add(id="dddddd", room="room-a", staging=str(tmp_path / "elsewhere" / "dddddd"), finished=NOW - 99 * DAY)
    led.worker_add(id="eeeeee", room="room-a", staging="bbbbbb", finished=NOW - 99 * DAY)   # not a path of its own
    monkeypatch.chdir(state / "workers")                                         # where it would resolve to bbbbbb
    r = retention.run(priv, state, now=NOW)
    assert not (state / "workers" / "aaaaaa").exists() and not (projects / project_dir((state / "workers" / "aaaaaa").resolve())).exists()
    assert (state / "workers" / "bbbbbb").exists() and (state / "workers" / "cccccc").exists()
    assert (tmp_path / "elsewhere" / "dddddd").exists() and r["kinds"]["workers"][0] == 2 and "error" not in r
    assert (state / "workers").is_dir()
    assert (state / "trash" / retention.day(NOW) / "workers" / "aaaaaa" / "REPORT.md").exists()


def test_a_finished_workers_pytest_trees_go_a_day_after_it_finished_and_the_rest_waits_its_days(tmp_path):
    """F10-04: a finished worker's pytest temp trees (pytest-of-*, in its tmp/ or deeper, as runs/<name>/tmp/) held 9.9 GB on
    disk for the folder's whole 30 days. A worker not finished, or finished less than a day ago, keeps them; a link is never
    followed or removed. They are deleted where they stand, never through the trash."""
    priv, state, projects, led = layer(tmp_path)
    for wid, finished in (("aaaaaa", NOW - 2 * DAY), ("bbbbbb", NOW - DAY / 2), ("cccccc", None)):
        w = state / "workers" / wid
        put(w / "REPORT.md", days=3)
        put(w / "tmp" / "pytest-of-owner" / "pytest-1" / "test_x0" / "state.db", "d" * 10, days=3)
        put(w / "runs" / "suite-a" / "tmp" / "pytest-of-owner" / "pytest-0" / "f.txt", "f" * 5, days=3)
        led.worker_add(id=wid, room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=finished)
    a = state / "workers" / "aaaaaa"
    (a / "pytest-of-link").symlink_to(state / "workers" / "cccccc" / "tmp")
    nbytes = freed(a / "tmp" / "pytest-of-owner", a / "runs" / "suite-a" / "tmp" / "pytest-of-owner")
    r = retention.run(priv, state, now=NOW)
    assert not (a / "tmp" / "pytest-of-owner").exists() and not (a / "runs" / "suite-a" / "tmp" / "pytest-of-owner").exists()
    assert (a / "REPORT.md").exists() and (a / "tmp").is_dir() and (a / "pytest-of-link").is_symlink()
    assert all((state / "workers" / w / "tmp" / "pytest-of-owner").exists() for w in ("bbbbbb", "cccccc"))
    assert trashed(state) == [] and r["kinds"]["pytest"] == [2, nbytes] and "error" not in r


TREES = ("venv-3.12", "runs/suite-a/wt/.venv", "runs/suite-a/wt/yerk_ai/__pycache__", "runs/suite-a/wt/.mypy_cache",
         "runs/suite-a/wt/.ruff_cache", "runs/suite-a/wt/.pytest_cache", "runs/suite-a/wt/web/node_modules")


def builder(w, led=None, finished=NOW - 2 * DAY):
    """A builder's folder: its record, a worktree's sources and a folder merely named venv, and what its run built (TREES): an
    environment at the top and one three folders down in the worktree, each with its own cache, the four kinds of cache folder
    and a node_modules. {path in the folder: bytes} of each built tree; with `led`, the worker's row, finished at `finished`."""
    for name in ("BRIEF.md", "PROMPT.md", "REPORT.md", "TASKS.md", "worker.json", "exit.json", "stdout.jsonl"):
        put(w / name, "r" * 3, days=3)
    put(w / "runs" / "suite-a" / "wt" / ".git", "gitdir: /repo/.git/worktrees/wt\n", days=3)
    put(w / "runs" / "suite-a" / "wt" / "yerk_ai" / "retention.py", "s" * 40, days=3)
    put(w / "runs" / "suite-a" / "wt" / "venv" / "requirements.txt", "pytest\n", days=3)      # named venv, no pyvenv.cfg
    for i, rel in enumerate(TREES):
        if "venv" in rel:
            put(w / rel / "pyvenv.cfg", "home = /usr/bin\n", days=3)
            put(w / rel / "lib" / "python3.13" / "site-packages" / "pkg" / "__pycache__" / "m.pyc", "e" * (100 + i), days=3)
        else:
            put(w / rel / "sub" / "f.bin", "c" * (10 + i), days=3)
    if led is not None:
        led.worker_add(id=w.name, room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=finished)
    return {rel: retention.size(retention.tree(w / rel)) for rel in TREES}


def test_a_finished_workers_environments_caches_and_node_modules_go_a_day_after_it_finished_and_its_record_and_sources_stay(tmp_path):
    """43 GB of the workers folder's 53 GB on Nov 20 was what a run built to test (130 environments, 2,494 cache folders),
    each waiting the folder's 30 days. They are deleted where they stand a day after the worker finished, the trash keeping
    nothing of them; its record, its worktree's sources and a folder merely named venv stay."""
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    builder(w, led)
    nbytes = freed(*(w / rel for rel in TREES))
    r = retention.run(priv, state, now=NOW)
    assert "error" not in r and not any((w / rel).exists() for rel in TREES) and trashed(state) == []
    assert all((w / n).exists() for n in ("BRIEF.md", "PROMPT.md", "REPORT.md", "TASKS.md", "worker.json", "exit.json", "stdout.jsonl"))
    assert [(w / "runs/suite-a/wt" / p).read_text() for p in (".git", "yerk_ai/retention.py", "venv/requirements.txt")] == [
        "gitdir: /repo/.git/worktrees/wt\n", "s" * 40, "pytest\n"]
    assert r["kinds"]["built"] == [7, nbytes] and "pytest" not in r["kinds"] and "workers" not in r["kinds"]


def test_a_worker_not_finished_and_one_finished_half_a_day_ago_keep_what_their_runs_built(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    builder(state / "workers" / "bbbbbb", led, finished=NOW - DAY / 2)
    builder(state / "workers" / "cccccc", led, finished=None)
    before = files(state / "workers")
    r = retention.run(priv, state, now=NOW)
    assert files(state / "workers") == before and "built" not in r["kinds"] and "error" not in r


def test_a_link_to_an_environment_or_named_like_a_cache_stays_unfollowed_and_a_pyvenv_cfg_folder_or_link_marks_nothing(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    w, out = state / "workers" / "aaaaaa", tmp_path / "elsewhere"
    put(out / "env" / "pyvenv.cfg", "home = /usr/bin\n")
    put(out / "env" / "lib" / "x.py", "x")
    put(out / "cache" / "__pycache__" / "y.pyc", "y")
    put(w / "REPORT.md")
    (w / "env-link").symlink_to(out / "env", target_is_directory=True)              # a link to an environment
    (w / "wt").mkdir()
    (w / "wt" / "__pycache__").symlink_to(out / "cache", target_is_directory=True)  # a link named like a cache
    (w / "wt" / "node_modules").symlink_to(out / "env", target_is_directory=True)
    put(w / "dir-cfg" / "pyvenv.cfg" / "inside.txt", "d")                         # a pyvenv.cfg that is a folder
    put(w / "link-cfg" / "lib" / "z.py", "z")
    (w / "link-cfg" / "pyvenv.cfg").symlink_to(out / "env" / "pyvenv.cfg")          # and one that is a link
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    before = files(w, out)
    r = retention.run(priv, state, now=NOW)
    assert files(w, out) == before and "built" not in r["kinds"] and "error" not in r
    assert all((w / p).is_symlink() for p in ("env-link", "wt/__pycache__", "wt/node_modules", "link-cfg/pyvenv.cfg"))


def test_an_environment_holding_caches_and_a_cache_folder_holding_an_environment_go_once_and_count_once(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    put(w / "venv-3.13" / "pyvenv.cfg", "home = /usr/bin\n")
    for rel in ("lib/python3.13/site-packages/a/__pycache__/a.pyc", ".mypy_cache/3.13/a.json", "node_modules/x/i.js", ".pytest_cache/v/n"):
        put(w / "venv-3.13" / rel, "e" * 10)
    put(w / "wt" / ".mypy_cache" / "env" / "pyvenv.cfg", "home = /usr/bin\n")
    put(w / "wt" / ".mypy_cache" / "env" / "__pycache__" / "b.pyc", "m" * 5)
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    nbytes = freed(w / "venv-3.13", w / "wt" / ".mypy_cache")
    dry = retention.run(priv, state, dry=True, now=NOW)
    r = retention.run(priv, state, now=NOW)
    assert dry["kinds"]["built"] == r["kinds"]["built"] == [2, nbytes] and "error" not in r and trashed(state) == []
    assert not (w / "venv-3.13").exists() and [p.name for p in (w / "wt").iterdir()] == []


def test_a_pyvenv_cfg_at_the_top_of_a_workers_folder_moves_nothing_and_the_record_beside_it_stays(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    for rel in ("pyvenv.cfg", "REPORT.md", "TASKS.md", "stdout.jsonl", "bin/python", "lib/python3.13/site-packages/x.py"):
        put(w / rel, "t")
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    before = files(w)
    r = retention.run(priv, state, now=NOW)
    assert files(w) == before and "built" not in r["kinds"] and "error" not in r


def test_a_built_tree_a_process_holds_stays_that_sweep_and_goes_on_the_next_once_it_is_free(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    so = put(w / "wt" / ".venv" / "lib" / "x.so", "s" * 4)
    put(w / "wt" / ".venv" / "pyvenv.cfg", "home = /usr/bin\n")
    runs_in = put(w / "wt" / ".mypy_cache" / "3.13" / "m.json", "m" * 2).parent
    free = put(w / "wt" / "yerk_ai" / "__pycache__" / "r.pyc", "r")
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    proc = tmp_path / "proc"
    for d in (proc / "self" / "fd", proc / "4242" / "fd"):
        d.mkdir(parents=True)
    (proc / "4242" / "fd" / "3").symlink_to(so)                                   # an open file inside the environment
    (proc / "4242" / "cwd").symlink_to(runs_in)                                    # a process running in a cache folder
    nbytes, held = freed(free.parent), files(w / "wt" / ".venv", w / "wt" / ".mypy_cache")
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert files(w / "wt" / ".venv", w / "wt" / ".mypy_cache") == held and not free.exists() and r["kinds"]["built"] == [1, nbytes]
    assert trashed(state) == [] and "error" not in r and so.read_text() == "ssss"
    for p in (proc / "4242" / "fd" / "3", proc / "4242" / "cwd"):
        p.unlink()                                                                 # the process ended
    nbytes = freed(w / "wt" / ".venv", w / "wt" / ".mypy_cache")
    r = retention.run(priv, state, now=NOW + DAY, proc=proc)
    assert not (w / "wt" / ".venv").exists() and not (w / "wt" / ".mypy_cache").exists() and r["kinds"]["built"] == [2, nbytes]
    assert trashed(state) == [] and "error" not in r


@pytest.mark.skipif(not scope.walled(), reason="this kernel scopes no signals (Landlock's signal scope, Linux 6.12)")
def test_the_sweep_from_behind_a_units_wall_refuses_and_deletes_nothing_where_it_took_a_held_tree_for_a_free_one(tmp_path):
    """Run from a room's shell or a job's script, the sweep reads no other process's open files (scope.py): it fails and says why. The
    kernel's own /proc, and a process outside the wall that has a file of the environment open and runs in the cache folder."""
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    so = put(w / "wt" / ".venv" / "lib" / "x.so", "s" * 4)
    put(w / "wt" / ".venv" / "pyvenv.cfg", "home = /usr/bin\n")
    runs_in = put(w / "wt" / ".mypy_cache" / "3.13" / "m.json", "m" * 2).parent
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    sweep = [sys.executable, "-c", "import sys\nfrom pathlib import Path\nfrom yerk_ai import retention\n"
             "sys.exit(retention.main(Path(sys.argv[1]), Path(sys.argv[2]), now=float(sys.argv[3])))", str(priv), str(state), str(NOW)]
    with open(so) as f:
        holder = subprocess.Popen(["sleep", "120"], stdin=f, cwd=runs_in)
    try:
        before = files(w)
        p = subprocess.run(scope.behind(sweep), capture_output=True, text=True, timeout=120, cwd=Path(retention.__file__).parent.parent)
        assert p.returncode == 1 and f"retention failed: PermissionError: [Errno 13] {retention.WALLED}" in p.stderr, (p.stdout, p.stderr)
        assert files(w) == before and json.loads((state / retention.LAST).read_text())["kinds"] == {}
        key, said = retention.line(state, NOW + 60) or ("", "")
        assert key == "retention failed" and said.startswith(f"{words.NOT_DONE} retention failed: behind a unit's")
    finally:
        holder.kill()
        holder.wait()
    r = retention.run(priv, state, now=NOW)               # outside the wall, the process ended: both trees were due all along
    assert r["kinds"]["built"][0] == 2 and "error" not in r and not (w / "wt" / ".venv").exists() and not runs_in.exists()


def test_built_days_come_from_yerkd_toml_and_a_value_not_a_positive_number_is_the_default(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\nbuilt = 3\n")
    w = state / "workers" / "aaaaaa"
    builder(w, led)                                                                # finished two days ago
    r = retention.run(priv, state, now=NOW)
    assert all((w / rel).is_dir() for rel in TREES) and "built" not in r["kinds"]
    nbytes = freed(*(w / rel for rel in TREES))
    r = retention.run(priv, state, now=NOW + 1.5 * DAY)                            # three and a half days
    assert not any((w / rel).exists() for rel in TREES) and r["kinds"]["built"] == [7, nbytes]
    for bad in ("x", True, 0, -2):
        assert retention.keep({"retention": {"built": bad}})["built"] == 1, bad
    (priv / "yerkd.toml").write_text("[retention]\nbuilt = -1\n")
    v = state / "workers" / "bbbbbb"
    builder(v, led, finished=NOW - 1.2 * DAY)
    assert retention.run(priv, state, now=NOW)["kinds"]["built"][0] == 7 and not (v / "venv-3.12").exists()


def test_a_dry_run_names_built_with_what_the_run_then_deletes_and_retention_json_and_the_morning_line_carry_it(tmp_path, capsys):
    priv, state, projects, led = layer(tmp_path)
    builder(state / "workers" / "aaaaaa", led)
    nbytes = freed(*(state / "workers" / "aaaaaa" / rel for rel in TREES))
    accounts, cool = load_accounts(priv / "accounts.toml"), Cooldowns(state / "cooldowns.json")
    before = files(tmp_path)
    assert retention.main(priv, state, dry=True, now=NOW) == 0 and files(tmp_path) == before
    out = capsys.readouterr().out
    assert f"built: 7 would be deleted, {words.size(nbytes)}" in out and "pytest: 0 would be deleted, 0 bytes" in out
    assert retention.main(priv, state, now=NOW) == 0
    assert f"built: 7 deleted, {words.size(nbytes)}" in capsys.readouterr().out
    assert json.loads((state / retention.LAST).read_text())["kinds"]["built"] == [7, nbytes]
    lines, _ = morning.build(priv, state, accounts, cool, led, {"started": NOW - DAY, "units": []}, NOW + 7200)
    said = f"{words.PLAIN} swept: built {words.size(nbytes)} deleted"
    assert retention.line(state, NOW + 60) == ("", said) and said in lines


def test_past_its_30_days_the_whole_folder_goes_with_what_its_run_built_and_a_worker_outside_the_root_is_never_touched(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    trees = builder(state / "workers" / "aaaaaa", led, finished=NOW - 31 * DAY)
    out = tmp_path / "elsewhere"
    for wid, finished in (("dddddd", NOW - 2 * DAY), ("eeeeee", NOW - 99 * DAY)):    # outside the workers root
        builder(out / wid, led, finished=finished)
    (state / "workers" / "ffffff").symlink_to(out / "dddddd", target_is_directory=True)   # in the root, a link out of it
    led.worker_add(id="ffffff", room="room-a", staging=str(state / "workers" / "ffffff"), finished=NOW - 2 * DAY)
    before = files(out)
    r = retention.run(priv, state, now=NOW)
    gone = state / "trash" / retention.day(NOW) / "workers" / "aaaaaa"
    assert not (state / "workers" / "aaaaaa").exists() and all(retention.size(retention.tree(gone / rel)) == n for rel, n in trees.items())
    assert (gone / "REPORT.md").exists() and r["kinds"]["workers"][0] == 1 and "built" not in r["kinds"] and "error" not in r
    assert files(out) == before and (state / "workers" / "ffffff").is_symlink()


def test_pytest_trees_still_go_as_pytest_counted_apart_from_built(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    put(w / "tmp" / "pytest-of-owner" / "pytest-1" / "test_x0" / "copy" / ".venv" / "pyvenv.cfg", "home = /usr/bin\n")
    put(w / "tmp" / "pytest-of-owner" / "pytest-1" / "test_x0" / "copy" / "__pycache__" / "a.pyc", "a" * 9)
    put(w / "wt" / "__pycache__" / "b.pyc", "b" * 7)
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    tested, built = freed(w / "tmp" / "pytest-of-owner"), freed(w / "wt" / "__pycache__")
    r = retention.run(priv, state, now=NOW)
    assert r["kinds"]["pytest"] == [1, tested] and r["kinds"]["built"] == [1, built] and not (w / "tmp" / "pytest-of-owner").exists()
    assert not (w / "wt" / "__pycache__").exists() and trashed(state) == [] and "error" not in r


def test_only_the_five_names_are_built_trees_each_matched_whole_and_a_folder_named_for_real_work_stays(tmp_path):
    """The list is five names and a name is matched whole: a folder a person names for work (scratch, build, dist, tmp, data),
    one that only starts, ends or is cased like a cache folder, and one named like an environment that holds no pyvenv.cfg
    stay, with everything in them."""
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    put(w / "REPORT.md")
    for name in ("scratch", "build", "dist", "tmp", "data", "node_modules_old", "my__pycache__", "__pycache__x", ".mypy_cache.keep",
                 ".ruff_cache2", "Node_Modules", "venv", ".venv"):
        put(w / "wt" / name / "f.bin", "k" * 5)
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    before = files(w)
    r = retention.run(priv, state, now=NOW)
    assert retention.BUILT == ("__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", "node_modules")
    assert files(w) == before and "built" not in r["kinds"] and "error" not in r


def test_a_pytest_tree_waits_its_own_days_when_they_are_longer_than_builts_and_is_not_walked_meanwhile(tmp_path):
    """`pytest = 3` beside built's 1: a worker finished two days ago loses what its run built, and its pytest tree waits its
    third day whole, the cache folder inside it too, then goes as pytest."""
    priv, state, projects, led = layer(tmp_path, "[retention]\npytest = 3\n")
    w = state / "workers" / "aaaaaa"
    inner = put(w / "tmp" / "pytest-of-owner" / "pytest-1" / "test_x0" / "__pycache__" / "a.pyc", "a" * 9)
    put(w / "wt" / "__pycache__" / "b.pyc", "b" * 7)
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    built, tested = freed(w / "wt" / "__pycache__"), freed(w / "tmp" / "pytest-of-owner")
    r = retention.run(priv, state, now=NOW)
    assert r["kinds"]["built"] == [1, built] and "pytest" not in r["kinds"] and inner.read_text() == "a" * 9 and "error" not in r
    r = retention.run(priv, state, now=NOW + 1.5 * DAY)                            # three and a half days
    assert r["kinds"]["pytest"] == [1, tested] and "built" not in r["kinds"] and not (w / "tmp" / "pytest-of-owner").exists() and "error" not in r


def test_a_due_environment_pycache_and_pytest_tree_are_deleted_where_they_stand_and_nothing_of_them_waits_in_the_trash(tmp_path):
    """Rebuildable by definition, so a week in the trash undid nothing anyone used: past their days they are deleted where
    they stand, counted under their own kinds as the disk they gave back, and the folders around them stay."""
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    env = put(w / "wt" / ".venv" / "lib" / "x.so", "s" * 40).parents[1]
    put(env / "pyvenv.cfg", "home = /usr/bin\n")
    cache = put(w / "wt" / "yerk_ai" / "__pycache__" / "r.pyc", "r" * 30).parent
    tmp = put(w / "tmp" / "pytest-of-x" / "pytest-1" / "test_a0" / "f.db", "d" * 20).parents[2]
    put(w / "REPORT.md")
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    built, tested = freed(env, cache), freed(tmp)
    r = retention.run(priv, state, now=NOW)
    assert "error" not in r and not env.exists() and not cache.exists() and not tmp.exists() and trashed(state) == []
    assert (w / "REPORT.md").exists() and (w / "wt" / "yerk_ai").is_dir() and (w / "tmp").is_dir()
    assert r["kinds"] == {"built": [2, built], "pytest": [1, tested]}


def test_a_dry_run_changes_nothing_and_counts_what_the_run_then_deletes_alike(tmp_path, capsys):
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    builder(w, led)
    put(w / "tmp" / "pytest-of-x" / "pytest-0" / "f.txt", "f" * 5, days=3)
    built, tested = freed(*(w / rel for rel in TREES)), freed(w / "tmp" / "pytest-of-x")
    before = files(tmp_path)
    dry = retention.run(priv, state, dry=True, now=NOW)
    assert retention.main(priv, state, dry=True, now=NOW) == 0 and files(tmp_path) == before
    out = capsys.readouterr().out
    assert f"built: 7 would be deleted, {words.size(built)}" in out and f"pytest: 1 would be deleted, {words.size(tested)}" in out
    r = retention.run(priv, state, now=NOW)
    assert dry["kinds"] == r["kinds"] == {"built": [7, built], "pytest": [1, tested]} and "error" not in r and trashed(state) == []


def test_a_link_named_like_a_built_tree_stays_unfollowed_while_the_real_tree_beside_it_is_deleted(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    w, out = state / "workers" / "aaaaaa", tmp_path / "elsewhere"
    put(out / "cache" / "y.pyc", "y")
    put(out / "env" / "pyvenv.cfg", "home = /usr/bin\n")
    (w / "wt").mkdir(parents=True)
    links = {"__pycache__": out / "cache", "node_modules": out / "cache", ".venv": out / "env", "pytest-of-x": out / "cache"}
    for name, to in links.items():
        (w / "wt" / name).symlink_to(to, target_is_directory=True)
    real = put(w / "web" / "node_modules" / "x" / "i.js", "i" * 6).parents[1]
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    before, nbytes = files(out), freed(real)
    r = retention.run(priv, state, now=NOW)
    assert {n: os.readlink(w / "wt" / n) for n in links} == {n: str(to) for n, to in links.items()} and files(out) == before
    assert not real.exists() and r["kinds"] == {"built": [1, nbytes]} and "error" not in r and trashed(state) == []


def test_a_worker_past_its_days_still_moves_whole_into_the_trash_while_a_younger_ones_built_trees_are_deleted(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    old, young = state / "workers" / "aaaaaa", state / "workers" / "bbbbbb"
    trees = builder(old, led, finished=NOW - 31 * DAY)
    builder(young, led)
    nbytes = freed(*(young / rel for rel in TREES))
    r = retention.run(priv, state, now=NOW)
    gone = state / "trash" / retention.day(NOW) / "workers"
    assert not old.exists() and all(retention.size(retention.tree(gone / "aaaaaa" / rel)) == n for rel, n in trees.items())
    assert (gone / "aaaaaa" / "REPORT.md").exists() and [p.name for p in gone.iterdir()] == ["aaaaaa"]
    assert (young / "REPORT.md").exists() and not any((young / rel).exists() for rel in TREES)
    assert r["kinds"]["workers"][0] == 1 and r["kinds"]["built"] == [7, nbytes] and "error" not in r


def test_retention_json_keeps_its_shape_with_built_and_pytest_under_their_own_names_said_deleted(tmp_path, capsys):
    """A reader of yesterday's file reads today's: the same keys, each kind [items, bytes]; built's and pytest's bytes the
    disk their delete gave back, and the run's lines and the morning line say them deleted."""
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    builder(w, led)
    put(w / "tmp" / "pytest-of-x" / "pytest-0" / "f.txt", "f" * 5, days=3)
    built, tested = freed(*(w / rel for rel in TREES)), freed(w / "tmp" / "pytest-of-x")
    assert retention.main(priv, state, now=NOW) == 0
    out = capsys.readouterr().out
    assert f"built: 7 deleted, {words.size(built)}" in out and f"pytest: 1 deleted, {words.size(tested)}" in out
    kept = json.loads((state / retention.LAST).read_text())
    assert kept == {"at": NOW, "dry": False, "kinds": {"built": [7, built], "pytest": [1, tested]}, "scratch": {}, "kept": 300}
    said = f"{words.PLAIN} swept: built {words.size(built)} deleted, pytest {words.size(tested)} deleted"   # held to a phone line
    assert retention.line(state, NOW + 60) == ("", words.line(said)) and words.line(said).startswith(f"{words.PLAIN} swept: built {words.size(built)} deleted, ")


def test_a_built_tree_that_will_not_go_stays_and_is_named_once_the_rest_of_the_sweep_went(tmp_path, monkeypatch):
    priv, state, projects, led = layer(tmp_path)
    w = state / "workers" / "aaaaaa"
    stays = put(w / "wt" / "node_modules" / "x" / "i.js", "i").parents[1]
    goes = put(w / "wt" / "yerk_ai" / "__pycache__" / "r.pyc", "r").parent
    old = put(state / "trash" / retention.day(NOW - 9 * DAY) / "logs" / "a.jsonl").parents[1]
    led.worker_add(id="aaaaaa", room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    real = shutil.rmtree

    def rmtree(path, *a, **k):                       # a tree rmtree cannot delete, whatever its modes; held: its folder's fd
        if (Path(os.readlink(f"/proc/self/fd/{k['dir_fd']}")) / path if k.get("dir_fd") is not None else Path(path)) == stays:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(retention.shutil, "rmtree", rmtree)
    nbytes = freed(goes)
    r = retention.run(priv, state, now=NOW)
    assert (stays / "x" / "i.js").read_text() == "i" and not goes.exists() and not old.exists() and r["kinds"]["built"] == [1, nbytes]
    assert str(stays) in r["error"] and str(tmp_path) not in r["why"] and r["kinds"]["trash"][0] == 1


def read_only(w, led):
    """A finished worker past its built day: a built tree and a pytest tree, each holding a folder left read-only (0o555, as a
    module cache or `chmod a-w` leaves one) with a file in it, which rmtree alone cannot empty. (the built tree, the pytest tree)"""
    trees = (w / "wt" / "node_modules", w / "tmp" / "pytest-of-x")
    for t in trees:
        put(t / "pkg" / "ro" / "inside.txt", "i" * 7, days=3).parent.chmod(0o555)
    led.worker_add(id=w.name, room="room-a", staging=str(w), started=NOW - 3 * DAY, finished=NOW - 2 * DAY)
    return trees


def modes(*trees):
    return {str(p): p.lstat().st_mode for t in trees for p in [t, *t.rglob("*")]}


def test_a_read_only_folder_in_a_built_and_a_pytest_tree_is_opened_and_both_trees_are_deleted_with_no_error(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    built, tested = read_only(state / "workers" / "aaaaaa", led)
    nbytes = freed(built), freed(tested)
    r = retention.run(priv, state, now=NOW)
    assert not built.exists() and not tested.exists() and (state / "workers" / "aaaaaa" / "tmp").is_dir()
    assert r["kinds"] == {"built": [1, nbytes[0]], "pytest": [1, nbytes[1]]} and "error" not in r and trashed(state) == []


def test_a_dry_run_leaves_every_mode_in_a_built_and_a_pytest_tree_as_it_was_and_counts_both_as_the_run_deletes_them(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    built, tested = read_only(state / "workers" / "aaaaaa", led)
    before, was, nbytes = files(tmp_path), modes(built, tested), (freed(built), freed(tested))
    r = retention.run(priv, state, dry=True, now=NOW)
    assert modes(built, tested) == was and files(tmp_path) == before and (built / "pkg" / "ro" / "inside.txt").is_file()
    assert r["kinds"] == {"built": [1, nbytes[0]], "pytest": [1, nbytes[1]]} and "error" not in r


def test_a_worker_past_its_days_is_counted_under_workers_alone_and_its_trees_stay_whole_while_its_folder_cannot_move(tmp_path):
    """Its folder goes whole into the trash: a dry run counts it there and nowhere else, and while a process holds part of it
    (the move then leaves it), no walk deletes its built or pytest trees in its place."""
    priv, state, projects, led = layer(tmp_path)
    old = state / "workers" / "aaaaaa"
    builder(old, led, finished=NOW - 31 * DAY)
    put(old / "tmp" / "pytest-of-x" / "pytest-0" / "f.txt", "f" * 5, days=3)
    nbytes = retention.size(retention.tree(old))
    dry = retention.run(priv, state, dry=True, now=NOW)
    assert dry["kinds"] == {"workers": [1, nbytes]} and "error" not in dry
    proc = tmp_path / "proc"
    for d in (proc / "self" / "fd", proc / "4242" / "fd"):
        d.mkdir(parents=True)
    (proc / "4242" / "fd" / "3").symlink_to(old / "REPORT.md")                     # an open file in its folder
    before = files(old)
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert files(old) == before and r["kinds"] == {} and "error" not in r and trashed(state) == []


MIB = 1 << 20
RECORD = ("BRIEF.md", "REPORT.md", "TASKS.md", "stdout.jsonl")


def box(tmp_path, conf=""):
    """layer(), its rooms.toml naming one machine room, the-box, and room-a."""
    priv, state, projects, led = layer(tmp_path, conf)
    (priv / "rooms.toml").write_text('[rooms.the-box]\nchannel = "1"\nrole = "machine"\n\n[rooms.room-a]\nchannel = "2"\n')
    return priv, state, led


def left(state, led, wid, *folders, room="the-box", exit="done", days=4.0):
    """A worker that ended `days` days ago: its four files, and each of `folders` in its own folder, 2 MiB of disk."""
    w = state / "workers" / wid
    for name in RECORD:
        put(w / name, "r" * 3, days=days)
    for name in folders:
        put(w / name / "out" / "data.bin", "d" * 2 * MIB, days=days)
    led.worker_add(id=wid, room=room, staging=str(w), started=NOW - (days + 1) * DAY, finished=NOW - days * DAY, exit=exit)
    return w


def test_a_machine_rooms_clean_ended_worker_loses_its_big_folders_after_3_days_and_nothing_somebody_still_needs(tmp_path):
    """On Dec 17 the folders finished workers of the machine room had made beside their reports held 7.3 GB past three days, and
    two of them in a month were read again, each a judge's tests under 1 MiB. Each folder at the top of the worker's own goes
    where it stands, past 1 MiB; a script's and a test's, one with a KEEP, a worktree or a repository at any depth, one a process
    holds and a link stay, and so do the worker's own files. One held goes on the next sweep."""
    priv, state, led = box(tmp_path)
    w = left(state, led, "aaaaaa", "copy", "unit", "wt", "deep", "kept", "held", "repo")
    put(w / "unit" / ".git-unit", "gitdir: /repo/.git/worktrees/unit\n", days=4)         # its record was the unit's own: a plain folder
    put(w / "wt" / ".git", "gitdir: /repo/.git/worktrees/wt\n", days=4)
    put(w / "deep" / "runs" / "one" / ".git", "gitdir: /repo/.git/worktrees/one\n", days=4)
    put(w / "repo" / ".git" / "HEAD", "ref: refs/heads/main\n", days=4)
    put(w / "kept" / "KEEP", "the report names this one\n", days=4)
    put(w / "judge" / "test_mine.py", "t" * 3 * 1024, days=4)
    outside = put(tmp_path / "elsewhere" / "big.bin", "o" * 2 * MIB, days=4).parent
    (w / "link").symlink_to(outside, target_is_directory=True)
    was, nbytes = files(w, outside), freed(w / "copy", w / "unit")
    with open(w / "held" / "out" / "data.bin"):                                          # a process holds it open
        r = retention.run(priv, state, now=NOW)
    stay = {p: v for p, v in was.items() if Path(p) not in (w / "copy", w / "unit") and not {w / "copy", w / "unit"} & set(Path(p).parents)}
    assert files(w, outside) == stay and sorted(p.name for p in w.iterdir()) == sorted(
        [*RECORD, "wt", "deep", "kept", "held", "repo", "judge", "link"])
    assert r["kinds"] == {"scratch_workers": [2, nbytes]} and nbytes >= 4 * MIB and "error" not in r and trashed(state) == []
    r = retention.run(priv, state, now=NOW + DAY)
    assert not (w / "held").exists() and r["kinds"]["scratch_workers"][0] == 1 and "error" not in r and trashed(state) == []
    assert (w / "link").is_symlink() and (outside / "big.bin").stat().st_size == 2 * MIB and (w / "judge" / "test_mine.py").exists()


def test_a_worker_of_another_room_one_ended_two_days_ago_and_one_that_did_not_end_clean_keep_every_folder(tmp_path):
    """A worker that was cut may hold the only copy of its work, so it keeps all for the folder's 30 days, like another room's."""
    priv, state, led = box(tmp_path)
    for wid, how in (("aaaaaa", {"room": "room-a"}), ("bbbbbb", {"days": 2.0}), ("cccccc", {"exit": "timed out"}),
                     ("dddddd", {"exit": "died"}), ("eeeeee", {"exit": "stopped"}), ("ffffff", {"exit": "did not start"})):
        left(state, led, wid, "copy", **how)
    led.worker_add(id="999999", room="the-box", staging=str(left(state, led, "888888", "copy")), started=NOW - 5 * DAY)    # not ended
    was = files(state / "workers")
    r = retention.run(priv, state, now=NOW)
    assert sorted(set(was) - set(files(state / "workers"))) == [str(state / "workers" / "888888" / x) for x in (
        "copy", "copy/out", "copy/out/data.bin")]                                         # the one that ended clean, and no other
    assert r["kinds"]["scratch_workers"][0] == 1 and "error" not in r


def test_a_dry_run_names_scratch_workers_with_what_the_run_then_deletes_and_retention_json_and_the_morning_line_carry_it(tmp_path, capsys):
    priv, state, led = box(tmp_path)
    w = left(state, led, "aaaaaa", "copy")
    nbytes, before = freed(w / "copy"), files(priv, state)
    assert retention.main(priv, state, dry=True, now=NOW) == 0
    out = capsys.readouterr().out
    assert f"scratch_workers: 1 would be deleted, {words.size(nbytes)}\n" in out and files(priv, state) == before
    assert retention.main(priv, state, now=NOW) == 0 and not (w / "copy").exists() and trashed(state) == []
    assert f"scratch_workers: 1 deleted, {words.size(nbytes)}\n" in capsys.readouterr().out
    assert json.loads((state / "retention.json").read_text())["kinds"] == {"scratch_workers": [1, nbytes]}
    assert retention.line(state, NOW + 60) == ("", f"{words.PLAIN} swept: scratch_workers {words.size(nbytes)} deleted")


@pytest.mark.parametrize("dry", [True, False])
def test_a_folder_holding_a_due_cache_is_measured_without_it_and_one_that_goes_is_counted_once_with_the_trees_in_it(tmp_path, dry):
    """A sweep that did not run for days finds a worker past both its days at once: a judge's few tests with 2 MiB of caches
    beside them are still under the floor, and lose the caches alone; a big folder goes whole, its caches with it, counted once,
    and the dry run says the same."""
    priv, state, led = box(tmp_path)
    w = left(state, led, "aaaaaa", "copy")
    for name in ("copy", "judge"):
        put(w / name / "__pycache__" / "m.pyc", "c" * 2 * MIB, days=4)
        put(w / name / "pytest-of-owner" / "pytest-0" / "state.db", "p" * 2 * MIB, days=4)
    put(w / "judge" / "test_mine.py", "t" * 3 * 1024, days=4)
    put(w / ".venv" / "pyvenv.cfg", "home = /usr/bin\n", days=4)                          # its own kind's, at the folder's top
    put(w / ".venv" / "lib" / "numpy.so", "e" * 2 * MIB, days=4)
    whole, cache, tests, env = (freed(w / x) for x in ("copy", "judge/__pycache__", "judge/pytest-of-owner", ".venv"))
    r = retention.run(priv, state, dry=dry, now=NOW)
    assert r["kinds"] == {"scratch_workers": [1, whole], "built": [2, cache + env], "pytest": [1, tests]} and "error" not in r
    assert (w / "judge" / "test_mine.py").exists() and (dry or sorted(p.name for p in w.iterdir()) == sorted([*RECORD, "judge"]))
    assert dry or [p.name for p in (w / "judge").iterdir()] == ["test_mine.py"]


def test_a_workers_folder_that_is_a_repository_itself_and_a_folder_that_cannot_be_read_whole_lose_nothing(tmp_path):
    """The repository's own .git is a folder at the top with no .git in it, and the folders beside it are its files; and what a
    closed folder holds is not known, so it is never taken for scratch, nor does a worker's own that will not be listed stop the
    sweep. The same folders elsewhere go."""
    priv, state, led = box(tmp_path)
    plain = left(state, led, "cccccc", "src", "copy")
    w, shut = left(state, led, "aaaaaa", "src", ".git"), left(state, led, "bbbbbb", "copy")
    put(shut / "copy" / "closed" / ".git", "gitdir: /repo/.git/worktrees/closed\n", days=4).parent.chmod(0)
    (mute := left(state, led, "dddddd", "copy")).chmod(0o300)
    try:
        r = retention.run(priv, state, now=NOW)
    finally:                                                 # each opened again whatever came, so the next run can empty the folder
        for d in (mute, shut / "copy" / "closed"):
            with contextlib.suppress(OSError):
                d.chmod(0o700)
    assert r["kinds"]["scratch_workers"][0] == 2 and sorted(p.name for p in plain.iterdir()) == sorted(RECORD)
    assert list(r["kinds"]) == ["scratch_workers"] and "error" not in r and (shut / "copy" / "closed" / ".git").exists()
    assert all((w / x / "out" / "data.bin").exists() for x in ("src", ".git")) and (mute / "copy" / "out" / "data.bin").exists()


def test_scratch_workers_days_come_from_yerkd_toml(tmp_path):
    priv, state, led = box(tmp_path, "[retention]\nscratch_workers = 10\n")
    w = left(state, led, "aaaaaa", "copy")
    r = retention.run(priv, state, now=NOW)
    assert (w / "copy").exists() and r["kinds"] == {}
    r = retention.run(priv, state, now=NOW + 7 * DAY)                                    # past its ten
    assert not (w / "copy").exists() and list(r["kinds"]) == ["scratch_workers"]


@pytest.mark.parametrize("text", ['[rooms.the-box\nrole = "machine"\n', None, 'rooms = ["the-box"]\n', '[rooms]\nthe-box = "machine"\n',
                                  '[rooms.the-box]\nchannel = "1"\n'],
                         ids=["does-not-parse", "gone", "a-list", "no-table", "no-machine-room"])
def test_a_rooms_toml_that_names_no_machine_room_keeps_every_scratch_folder_and_the_rest_of_the_sweep_runs(tmp_path, text):
    """Which room is the machine's is read from rooms.toml alone, so one that is gone or does not parse names none: no worker's
    scratch goes, and the sweep takes the rest and ends with no error. Once it names the room again, the next sweep takes it."""
    priv, state, led = box(tmp_path)
    right = (priv / "rooms.toml").read_text()
    w = left(state, led, "aaaaaa", "copy")
    put(w / "tmp" / "pytest-of-owner" / "pytest-0" / "state.db", "p" * 10, days=4)
    (priv / "rooms.toml").unlink() if text is None else (priv / "rooms.toml").write_text(text)
    r = retention.run(priv, state, now=NOW)
    assert (w / "copy" / "out" / "data.bin").exists() and not (w / "tmp" / "pytest-of-owner").exists()
    assert list(r["kinds"]) == ["pytest"] and "error" not in r
    (priv / "rooms.toml").write_text(right)
    r = retention.run(priv, state, now=NOW + 60)
    assert list(r["kinds"]) == ["scratch_workers"] and not (w / "copy").exists()


def swapped(folder, outside):
    """Another process's move, staged as tests/test_room_races.py stages one in a room: the folder renamed aside and a link to
    `outside` put at its name."""
    folder.rename(folder.with_name(f"{folder.name}-aside"))
    folder.symlink_to(outside, target_is_directory=True)


@pytest.mark.parametrize("hook, up, n", [("venv", 0, 3), ("venv", 2, 2), ("opened", 0, 4), ("opened", 2, 3)],
                         ids=["before-its-delete-a-folder-on-the-way", "before-its-delete-the-workers-own-folder",
                              "once-held-a-folder-on-the-way", "once-held-the-workers-own-folder"])
def test_a_folder_swapped_for_a_link_after_the_walk_listed_a_due_tree_removes_and_counts_nothing_outside_and_the_sweep_goes_on(
        tmp_path, monkeypatch, hook, up, n):
    """The walk lists a due environment; before its delete starts (venv), or once its folder is held and before the tree is
    opened (opened), a folder between the worker's folder and it, or the worker's folder itself, is renamed aside and a link
    put at its name, to a folder outside holding trees of the same names, each with a read-only folder. The delete holds the
    tree's folder from the workers' root one part at a time (nolink) and opens, reads and removes the tree through that hold,
    never by its path: a link met on the way is passed over, nothing removed or counted there; a tree already held is the one
    removed, where it now stands. Nothing outside changes, and every tree the walk lists after it is still deleted."""
    priv, state, projects, led = layer(tmp_path)
    for wid, started in (("aaaaaa", NOW - 3 * DAY), ("bbbbbb", NOW - 3 * DAY + 60)):        # bbbbbb, the later, swept first
        for m in ("m1", "m2"):
            put(state / "workers" / wid / "wt" / m / "env" / "pyvenv.cfg", "home = /usr/bin\n", days=3)
            put(state / "workers" / wid / "wt" / m / "env" / "lib" / "f.bin", "e" * 50, days=3)
        led.worker_add(id=wid, room="room-a", staging=str(state / "workers" / wid), started=started, finished=NOW - 2 * DAY)
    outside = tmp_path / "not-the-workers"
    for rel in ("env", "wt/m1/env", "wt/m2/env"):                                       # what each link reaches, same names
        put(outside / rel / "pyvenv.cfg", "home = /usr/bin\n", days=3)
        put(outside / rel / "lib" / "mine.txt", "o" * 5000, days=3).parent.chmod(0o555)
    before, was, nbytes = files(outside), modes(outside), freed(state / "workers" / "aaaaaa" / "wt" / "m1" / "env")
    real, hit = getattr(retention, hook), []

    def stand_in(path, *a):                             # the walk listed the tree; with opened, its folder is held already
        if not hit and Path(path).parents[2] == state / "workers" / "bbbbbb":
            hit.append(Path(path))
            swapped(Path(path).parents[up], outside)
        return real(path, *a)
    monkeypatch.setattr(retention, hook, stand_in)
    r = retention.run(priv, state, now=NOW)
    gone = hit[0].parents[up]
    first, aside = gone.with_name(f"{gone.name}-aside") / hit[0].relative_to(gone), gone.with_name(f"{gone.name}-aside")
    other = ({"m1", "m2"} - {hit[0].parent.name}).pop()
    assert files(outside) == before and modes(outside) == was and {p.read_text() for p in outside.rglob("mine.txt")} == {"o" * 5000}
    assert (first / "lib" / "f.bin").is_file() if hook == "venv" else not first.exists()              # passed over, or held
    assert (aside / "wt" / other / "env" / "lib" / "f.bin").is_file() if up else not (gone.parent / other / "env").exists()
    assert not any((state / "workers" / "aaaaaa" / "wt" / m / "env").exists() for m in ("m1", "m2"))
    assert r["kinds"] == {"built": [n, n * nbytes]} and "error" not in r and trashed(state) == []
def test_a_job_runs_folder_goes_after_its_days_once_ended_and_delivered_and_never_while_undelivered(tmp_path):
    """F10-14: every job run leaves <state>/jobs/<name>/<stamp>/ and nothing pruned them, about 145 a day. A run the ledger
    still marks undelivered stays whatever its age (the daemon's restart sweep reads its stdout), so does one never ended."""
    priv, state, projects, led = layer(tmp_path)
    runs = {}
    for stamp, ended, delivery in (("20261001-040000", NOW - 20 * DAY, "silent (no output)"), ("20261002-040000", NOW - 19 * DAY, "delivered"),
                                   ("20261003-040000", NOW - 18 * DAY, "undelivered: the daemon was not running"),
                                   ("20261004-040000", None, None), ("20261015-040000", NOW - 6 * DAY, "delivered")):
        runs[stamp] = put(state / "jobs" / "example-job" / stamp / "stdout", "out", days=30).parent
        led.job_run_add(job="example-job", kind="script", room="room-a", fired=NOW - 30 * DAY, ended=ended, delivery=delivery, folder=str(runs[stamp]))
    stray = put(state / "jobs" / "example-job" / "20260901-040000" / "stdout", days=60).parent             # no row: never touched
    out = put(tmp_path / "elsewhere" / "x" / "20261001-040000" / "stdout").parent                          # not under the jobs folder
    led.job_run_add(job="x", kind="script", room="room-a", fired=NOW - 99 * DAY, ended=NOW - 99 * DAY, delivery="delivered", folder=str(out))
    r = retention.run(priv, state, now=NOW)
    assert not runs["20261001-040000"].exists() and not runs["20261002-040000"].exists() and stray.exists() and out.exists()
    assert all(runs[s].exists() for s in ("20261003-040000", "20261004-040000", "20261015-040000"))
    assert (state / "trash" / retention.day(NOW) / "jobs" / "example-job" / "20261001-040000" / "stdout").read_text() == "out"
    assert r["kinds"]["jobs"] == [2, 6] and "error" not in r


def test_a_watchs_held_finding_keeps_its_folder_past_its_days_and_a_batched_or_delivered_one_goes(tmp_path):
    """J4: a held finding's output is what its room is told when the hour allows, so its folder stays whatever its age; one
    told with a newer run (batched) and a delivered one go after their days, as any run's."""
    from yerk_ai.jobs import BATCHED, HELD
    priv, state, projects, led = layer(tmp_path)
    runs = {}
    for stamp, delivery in (("20261001-040000", HELD), ("20261002-040000", f"{BATCHED}9"), ("20261003-040000", "delivered")):
        runs[stamp] = put(state / "jobs" / "shop" / stamp / "stdout", "found", days=30).parent
        led.job_run_add(job="shop", kind="script", room="room-a", fired=NOW - 30 * DAY, ended=NOW - 30 * DAY, delivery=delivery,
                        folder=str(runs[stamp]))
    r = retention.run(priv, state, now=NOW)
    assert runs["20261001-040000"].exists() and (runs["20261001-040000"] / "stdout").read_text() == "found"
    assert not runs["20261002-040000"].exists() and not runs["20261003-040000"].exists() and r["kinds"]["jobs"][0] == 2


QUIET = {"kind": "script", "exit": "exited 0", "result": "nothing", "delivery": "silent (no output)"}    # its row's word: ended well, said nothing


def a_run(state, led, stamp, days=2.0, job="tick", out="", err="", **row):
    """A job's run as the runner leaves it, its row and its folder of two files: by its row one that ended well and said nothing."""
    folder = put(state / "jobs" / job / stamp / "stdout", out, days).parent
    put(folder / "stderr", err, days)
    led.job_run_add(**{"job": job, "room": "room-a", "fired": NOW - days * DAY, "ended": NOW - days * DAY, "folder": str(folder)} | QUIET | row)
    return folder


def test_the_folders_of_runs_that_ended_well_and_said_nothing_go_where_they_stand_whatever_their_age_and_no_other_does(tmp_path, capsys):
    """Half a million empty files of every-minute jobs stood on one install. Each goes by its row's word and by what its folder holds as
    it is deleted; through the trash the same files would stand a week more."""
    from yerk_ai.jobs import HELD, WAITING
    priv, state, projects, led = layer(tmp_path)
    go = [a_run(state, led, "20261020-040000", 1), a_run(state, led, "20261001-040000", 20),                              # young, and past its days
          a_run(state, led, "20261019-040000", 2, delivery="silent (late; no output or deliver = silent)"),              # settled by a start's sweep
          a_run(state, led, "20261019-040100", 2, job="tock")]
    (half := a_run(state, led, "20261019-040200", 2)).joinpath("stdout").unlink()                                        # a delete that stopped half way
    stay = [a_run(state, led, f"20261018-0400{i:02}", 3, **row) for i, row in enumerate((
        {"exit": "exited 3", "result": "exit 3", "delivery": "alert"}, {"exit": "timed out", "result": "timed out", "delivery": "alert"},
        {"exit": "cut", "result": "cut", "delivery": "none"}, {"exit": "stopped", "result": "stopped", "delivery": "none"},
        {"exit": "exited 3", "delivery": "silent (late; no output or deliver = silent)"},       # failed while no daemon was up: nothing said, its exit says it
        {"delivery": "undelivered: the daemon is not running (OSError)"}, {"result": "output", "delivery": WAITING}, {"result": "output", "delivery": HELD},
        {"result": "output", "delivery": "held: its room answers others"}, {"result": "output", "delivery": "delivered"}, {"delivery": None, "result": None},
        {"kind": "note", "exit": "done", "result": "note", "delivery": "delivered"}, {"ended": None, "exit": None, "result": None, "delivery": None}))]
    stay += [a_run(state, led, "20261018-050000", 3, err="a warning"), a_run(state, led, "20261018-050001", 3, out="said")]          # the row says nothing: the file does
    put((own := a_run(state, led, "20261018-050002", 3)) / "mark", "")                                                    # a file of the script's own
    twice = a_run(state, led, "20261018-010000", 3)                                                                        # one name, two runs in one second
    led.job_run_add(job="tick", kind="script", room="room-a", fired=NOW - 3 * DAY, folder=str(twice))                     # and the second still goes
    for f in (anew := a_run(state, led, "20261018-010001", 3)).iterdir():                                                  # a second one begun since the rows were read
        ago(f, -1 / 1440)
    far = put(tmp_path / "far" / "tick" / "20261018-040000" / "stdout", "").parent                                         # not under the jobs folder
    led.job_run_add(job="tick", room="room-a", fired=NOW - 3 * DAY, ended=NOW - 3 * DAY, folder=str(far), **QUIET)
    (aim := tmp_path / "aim").mkdir()
    (link := state / "jobs" / "tick" / "20261018-060000").symlink_to(aim)
    led.job_run_add(job="tick", room="room-a", fired=NOW - 3 * DAY, ended=NOW - 3 * DAY, folder=str(link), **QUIET)
    (near := state / "jobs" / "tick" / "20261018-060001").symlink_to(stay[0])                                              # a link to a run that failed
    led.job_run_add(job="tick", room="room-a", fired=NOW - 3 * DAY, ended=NOW - 3 * DAY, folder=str(near), **QUIET)
    (pipe := a_run(state, led, "20261018-060002", 3) / "stdout").unlink()                                                  # nothing in it, and no file
    os.mkfifo(pipe)
    stray = put(state / "jobs" / "tick" / "20261018-070000" / "stdout", "", 3).parent                                      # no row says how it ended
    warned = a_run(state, led, "20261002-040000", 19, err="a warning")                                                     # past its days, a word in it
    rows, before = led.job_runs(limit=99), files(tmp_path)
    given = sum(p.lstat().st_blocks * 512 for p in (*go, half))
    dry = retention.run(priv, state, dry=True, now=NOW)
    assert files(tmp_path) == before and dry["kinds"] == {"jobs": [1, 9], "empty_runs": [5, given]}
    assert retention.main(priv, state, now=NOW) == 0
    r = json.loads((state / retention.LAST).read_text())
    assert r["kinds"] == dry["kinds"] and not any(p.exists() for p in (*go, half, warned))
    assert all((p / "stdout").is_file() for p in [*stay, own, twice, anew, far, stray]) and (own / "mark").is_file() and aim.is_dir()
    assert link.is_symlink() and near.is_symlink() and pipe.is_fifo()
    assert {p.split("/")[-2] for p in trashed(state) if "/jobs/" in p and p.endswith("/stdout")} == {warned.name}, "an empty run waits in no trash"
    assert led.job_runs(limit=99) == rows, "each row stays, and says the run was and how it ended"
    out = capsys.readouterr().out
    assert f"empty_runs: 5 deleted, {words.size(given)}\n" in out and "jobs: 1 moved to the trash, 9 bytes\n" in out
    (state / retention.LAST).write_text(json.dumps(r | {"kinds": {"empty_runs": [5, 20480]}}))      # a size of the test's own: a folder takes no byte on a RAM disk
    assert "empty_runs 20 KB deleted" in retention.line(state, NOW)[1]
    again = retention.run(priv, state, now=NOW)
    assert not again["kinds"] and "error" not in again


def test_an_empty_run_a_process_holds_stays_that_night_one_gone_meanwhile_is_no_error_and_one_that_will_not_go_is_said_after_the_rest(tmp_path, monkeypatch):
    from yerk_ai import jobs
    priv, state, projects, led = layer(tmp_path)
    held, gone, shut, last = (a_run(state, led, f"20261019-04000{i}", 2) for i in range(4))
    real = jobs.cleared

    def cleared(folder, *a):
        if folder == gone:
            shutil.rmtree(folder)                          # its runner took it as the sweep came to it
        if folder == shut:
            raise PermissionError("not this one")
        return real(folder, *a)
    monkeypatch.setattr(retention, "cleared", cleared)
    with open(held / "stdout", "ab"):
        r = retention.run(priv, state, now=NOW)
    assert held.is_dir() and shut.is_dir() and not gone.exists() and not last.exists() and r["kinds"]["empty_runs"][0] == 1
    assert r["error"] == "PermissionError: not this one", "one that will not go is said, once the rest went"
    monkeypatch.setattr(retention, "cleared", real)
    r = retention.run(priv, state, now=NOW)
    assert r["kinds"]["empty_runs"][0] == 2 and not held.exists() and not shut.exists() and "error" not in r


def test_the_empty_runs_go_last_and_only_so_long_a_night_so_the_first_night_holds_up_nothing(tmp_path, monkeypatch):
    priv, state, projects, led = layer(tmp_path)
    every = [a_run(state, led, f"202610{10 + i}-040000", 11 - i) for i in range(8)]                       # none past its days
    said = a_run(state, led, "20261001-040000", 20, out="said", result="output", delivery="delivered")
    put(state / "logs" / "room-a.jsonl", "y", days=1)
    waits = put(state / "trash" / retention.day(NOW - 9 * DAY) / "x", "old")
    led.outbound(sent=NOW - 100 * DAY, room="room-a", kind="reply", message_id="o1")
    real, nights = retention.cleared, []

    def cleared(folder, *a):
        nights[-1].append(folder)
        assert not waits.exists() and not said.exists() and not (state / "logs" / "room-a.jsonl").exists(), "it went before the sweep's other work"
        assert not led.older("outbound", "sent", NOW - 90 * DAY)
        return real(folder, *a)
    monkeypatch.setattr(retention, "cleared", cleared)
    monkeypatch.setattr(retention, "EMPTY_S", 3)
    monkeypatch.setattr(retention.time, "monotonic", lambda: len(nights[-1]))                            # a clock that a folder takes a second of
    for n in (3, 3, 2):
        nights.append([])
        r = retention.run(priv, state, now=NOW)
        assert r["kinds"]["empty_runs"][0] == n and "error" not in r
    assert sum(nights, []) == every and not any(p.exists() for p in every), "the oldest first, the rest the next nights, none through the trash"
    assert not [p for p in trashed(state) if "/tick/" in p and said.name not in p]


def a_layer(state, name="4242-ab_12xyz", lock=True, up=0):
    """What a rehearsal killed with its waiter leaves beside the state folder, or `up` folders higher: a whole copy of the ledger, and a
    folder no one may open."""
    top = state.parents[up] / f"{state.name}-rehearse" / name
    put(top / "held" / "0" / "ledger.sqlite", "a customer's rows " * 1000)
    (top / "work" / "0" / "work").mkdir(parents=True)
    (top / "work" / "0" / "work").chmod(0)
    if lock:
        put(top / "lock", "")
    return top


def test_the_layer_of_a_rehearsal_goes_once_nobody_holds_its_lock_and_one_in_use_or_a_folder_that_is_none_stays(tmp_path, capsys):
    priv, state, projects, led = layer(tmp_path / "in")
    left = [a_layer(state), a_layer(state, "77-0a1b2c3d", lock=False), a_layer(state, "9-abcdefgh", up=1)]     # whole; half gone, its lock first; one
    used, base = a_layer(state, "5151-zzzzzzzz"), state.with_name("state-rehearse")                            # higher, where the settings of its day had it
    mine = [put(base / "2026-december" / "notes.md").parent, put(base / "notes" / "lock").parent, put(base / "a-file")]     # a person's own there
    (link := base / "31-abcdefgh").symlink_to(aim := put(tmp_path / "aim" / "lock").parent)
    given = sum(p.lstat().st_blocks * 512 for t in left for p in t.rglob("*") if p.is_file())
    (none := tmp_path / "proc" / "self" / "fd").mkdir(parents=True)                                        # no process is seen to hold a file: the lock alone says it
    with open(used / "lock") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        before = files(tmp_path), modes(*left, used)
        assert retention.main(priv, state, dry=True, now=NOW, proc=none.parents[1]) == 0
        assert (files(tmp_path), modes(*left, used)) == before and f"rehearsals: 3 would be deleted, {words.size(given)}\n" in capsys.readouterr().out
        assert retention.main(priv, state, now=NOW, proc=none.parents[1]) == 0
        r = json.loads((state / retention.LAST).read_text())
        assert r["kinds"] == {"rehearsals": [3, given]} and f"rehearsals: 3 deleted, {words.size(given)}\n" in capsys.readouterr().out
        assert not any(p.exists() for p in left) and trashed(state) == [], "each deleted where it stands"
        assert (used / "held" / "0" / "ledger.sqlite").is_file() and "error" not in r, "one in use stays, and is no fault"
    assert all(p.exists() for p in mine) and link.is_symlink() and (aim / "lock").is_file()
    (state / retention.LAST).write_text(json.dumps(r | {"kinds": {"rehearsals": [3, 20480]}}))             # a size of the test's own, as above
    assert "rehearsals 20 KB deleted" in retention.line(state, NOW)[1]
    assert retention.run(priv, state, now=NOW)["kinds"]["rehearsals"][0] == 1 and not used.exists(), "its lock went: the next sweep takes it"


def test_what_a_rehearsal_said_goes_past_its_week_counted_with_the_layers_and_a_younger_one_or_no_file_of_its_stays(tmp_path, capsys):
    """Only the next rehearsal's start took one: on an install that rehearses no more they stood for good, the owner's own data."""
    priv, state, projects, led = layer(tmp_path / "in")
    at, days = state / "rehearse", rehearse.KEPT_DAYS
    past = [put(at / f"2026101{i}-040000-1234567a-abcdefgh.txt", "a customer's rows " * 1000, days + 0.1) for i in (1, 2)]
    past.append(put(at / "need-2026-10-12-3-ab12cd.txt", "", days + 9))                   # the pipeline's own, of a run cut off as it began
    stays = [put(at / "20261014-050000-1234567a-abcdefgh.txt", "x", days - 0.1), put(at / "notes.md", "a person's", 99), put(at / "a.txt" / "x", "in a folder", 99)]
    ago(at / "a.txt", 99)
    (link := at / "link.txt").symlink_to(aim := put(tmp_path / "aim.txt", "elsewhere", 99))
    left, given = a_layer(state), 0
    given = freed(left, *past)
    (none := tmp_path / "proc" / "self" / "fd").mkdir(parents=True)
    before = files(tmp_path)
    assert retention.main(priv, state, dry=True, now=NOW, proc=none.parents[1]) == 0
    assert files(tmp_path) == before and f"rehearsals: 4 would be deleted, {words.size(given)}\n" in capsys.readouterr().out
    assert retention.main(priv, state, now=NOW, proc=none.parents[1]) == 0
    r = json.loads((state / retention.LAST).read_text())
    assert r["kinds"] == {"rehearsals": [4, given]} and "error" not in r and f"rehearsals: 4 deleted, {words.size(given)}\n" in capsys.readouterr().out
    assert not any(p.exists() for p in (*past, left)) and all(p.exists() for p in stays) and link.is_symlink() and aim.is_file() and trashed(state) == []
    ago(stays[0], days + 1)
    with open(stays[0]):                                   # one a process reads stays that night
        assert "rehearsals" not in retention.run(priv, state, now=NOW)["kinds"] and stays[0].is_file()


def test_a_layer_that_will_not_go_is_said_after_the_rest_and_one_a_process_reads_stays_that_night(tmp_path, monkeypatch):
    priv, state, projects, led = layer(tmp_path)
    taken, shut, read = a_layer(state, "1-abcdefgh"), a_layer(state), a_layer(state, "77-0a1b2c3d")        # in the order they are come to
    waits, real = put(state / "trash" / retention.day(NOW - 9 * DAY) / "x", "old"), retention.opened

    def opens(path, *a):
        real(path, *a)
        if path == taken:
            shutil.rmtree(path)                            # a rehearsal's start takes it as the sweep comes to it: no fault, and not counted
            shut.parent.chmod(0o500)                       # and from here nothing in there may go
    monkeypatch.setattr(retention, "opened", opens)
    with open(read / "held" / "0" / "ledger.sqlite"):
        r = retention.run(priv, state, now=NOW)
        assert r["error"].startswith("PermissionError") and set(r["kinds"]) == {"trash"} and not waits.exists()
        assert (read / "held" / "0" / "ledger.sqlite").is_file() and list(shut.iterdir()) == []
        shut.parent.chmod(0o700)
        r = retention.run(priv, state, now=NOW)
        assert r["kinds"]["rehearsals"][0] == 1 and "error" not in r and not shut.exists() and read.is_dir(), "an empty one is one half gone too"
    assert retention.run(priv, state, now=NOW)["kinds"]["rehearsals"][0] == 1 and not read.exists()


def test_a_dry_run_moves_nothing_and_counts_what_the_run_then_moves(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\ntranscripts = 1\n")
    put(state / "logs" / "room-a.jsonl", '{"t": 1}\n', days=1)
    put(project(projects, state, "room-a") / f"{OLD}.jsonl", days=3)
    put(state / "trash" / retention.day(NOW - 9 * DAY) / "x", "old")
    led.outbound(sent=NOW - 100 * DAY, room="room-a", kind="reply", message_id="o1")
    before = files(tmp_path)
    dry = retention.run(priv, state, dry=True, now=NOW)
    assert files(tmp_path) == before and not (state / retention.LAST).exists()
    real = retention.run(priv, state, now=NOW)
    assert dry["kinds"] == real["kinds"] and set(real["kinds"]) == {"logs", "transcripts", "ledger", "trash"}
    assert files(priv) == {k: v for k, v in before.items() if k.startswith(f"{priv}/")}        # the private layer: as it was


def test_the_morning_diff_says_what_the_sweep_moved_by_kind_and_nothing_when_it_moved_nothing(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    accounts, cool = load_accounts(priv / "accounts.toml"), Cooldowns(state / "cooldowns.json")
    assert retention.main(priv, state, now=NOW) == 0 and retention.line(state, NOW) is None   # nothing moved: no line
    put(state / "logs" / "room-a.jsonl", "y" * 2048, days=1)
    assert retention.main(priv, state, now=NOW) == 0
    lines, _ = morning.build(priv, state, accounts, cool, led, {"started": NOW - DAY, "units": []}, NOW + 7200)
    assert f"{words.PLAIN} swept: logs 2 KB" in lines
    assert retention.line(state, NOW + 2 * DAY) is None                           # a day later it is old news


def test_a_failure_exits_1_and_the_morning_diff_opens_with_it(tmp_path, capsys):
    priv, state, projects, led = layer(tmp_path)
    accounts, cool = load_accounts(priv / "accounts.toml"), Cooldowns(state / "cooldowns.json")
    assert retention.main(priv, state, now=NOW, proc=tmp_path / "no-proc") == 1     # cannot tell what is open: refuses
    assert "no /proc here to say which files are open" in capsys.readouterr().err
    lines, stamp = morning.build(priv, state, accounts, cool, led, {"started": NOW - DAY, "units": []}, NOW + 60)
    said = [x for x in lines if x.startswith(f"{words.NOT_DONE} retention failed: no /proc")]
    assert said and words.width(said[0]) <= words.PHONE and "retention failed" in stamp["findings"]
    assert lines[0].startswith(f"{words.NOT_DONE} morning:")
    (priv / "yerkd.toml").write_text("[retention\n")                            # a yerkd.toml that does not parse
    with pytest.raises(Unread, match="^yerkd.toml does not read at line 1$"):       # `yerk retention` ends on it as every command does (cli.main)
        retention.main(priv, state, now=NOW + 120)
    assert capsys.readouterr() == ("", "") and "unread" not in json.loads((state / "retention.json").read_text())
    assert retention.line(state, NOW + 180) == ("retention failed", f"{words.NOT_DONE} retention failed: yerkd.toml does...")      # a phone's width of it


def test_the_days_come_from_yerkd_toml_and_explain_says_them(tmp_path, capsys):
    priv, state, projects, led = layer(tmp_path, '[retention]\nlogs = 3\nledger = "x"\nworkers = -1\ntrash = true\n')
    assert retention.keep({"retention": {"logs": 3, "ledger": "x", "workers": -1, "trash": True, "scratch_mb": 0}}) == {
        "logs": 3, "assembled": 14, "transcripts": 30, "ledger": 90, "jobs": 14, "workers": 30, "pytest": 1, "built": 1, "scratch_workers": 3,
        "scratch": 2, "trash": 7, "scratch_trash": 1, "scratch_mb": 500}
    assert cli.main(["explain", "retention", "--private", str(priv), "--state", str(state)]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"{words.DONE} retention: ") and "Here: logs 3 days, assembled 14 days, transcripts 30 days" in out
    assert "scratch 2 days, trash 7 days, scratch_trash 1 days, a room's scratch at most 500 MB ([retention] in yerkd.toml)" in out


def test_a_rooms_scratch_goes_after_its_days_then_the_oldest_past_the_cap_and_never_the_persons_files(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\nscratch_mb = 0.0005\n")             # 500 bytes
    room = state / "rooms" / "room-a"
    old = put(room / "work" / "outbox" / "old.pdf", "o" * 300, days=3)                      # past its 2 days
    sent = put(room / "outbox" / "20261018-090000-k1-s1-report.pdf", "s" * 200, days=2.5)   # the copy of a file it sent
    p1, p2 = (put(room / "work" / "outbox" / "pages" / f"p{i}.pgm", "p" * 400, days=d) for i, d in ((1, 1.6), (2, 1.5)))
    notes = put(room / "work" / "notes.txt", "n" * 300, days=1)                             # under the cap once p1 and p2 left
    fresh = put(room / "work" / "outbox" / "fresh.png", "f" * 100, days=0.5 / 24)
    own = [put(room / "work" / ".claude" / "settings.json", "{}", days=10), put(room / "work" / ".bashrc", "", days=10)]
    photo = room / "work" / "inbox" / "m1" / "photo.png"                                     # the person's, 400 days old
    target = put(tmp_path / "elsewhere" / "keep.txt", "k", days=10)
    (link := room / "work" / "outbox" / "link.txt").symlink_to(target)
    os.utime(link, (NOW - 3 * DAY, NOW - 3 * DAY), follow_symlinks=False)
    (room / "work" / "linked-folder").symlink_to(target.parent, target_is_directory=True)   # never walked into
    mid = put(state / "rooms" / "room-b" / "work" / "outbox" / "old.bin", "b" * 50, days=5)   # its room has a turn in flight
    render = put(room / "work" / "renders" / "r1.pgm", "r", days=4)                          # its folder empties and stays
    tiny, young = put(state / "rooms" / "room-d" / "work" / "tiny.txt", "t", days=2.1), put(state / "rooms" / "room-d" / "work" / "young.txt", "y", days=1.9)
    with open(put(room / "work" / "outbox" / "held.log", "h", days=3), "a"):                  # a process holds it open
        dry = retention.run(priv, state, dry=True, now=NOW)
        r = retention.run(priv, state, now=NOW)
    assert "error" not in r and dry["kinds"]["scratch"] == r["kinds"]["scratch"] == [7, 1302]   # a link moves as itself: 0 bytes
    assert not any(p.exists() or p.is_symlink() for p in (old, sent, p1, p2, link, render, tiny))   # tiny: past its days, under the cap
    assert not (room / "work" / "outbox" / "pages").exists() and (room / "work" / "renders").is_dir()
    assert all(p.exists() for p in (notes, fresh, *own, photo, target, mid, young, room / "work" / "outbox" / "held.log"))
    gone = state / "trash" / "scratch" / retention.day(NOW) / "rooms" / "room-a"
    assert (gone / "outbox" / sent.name).read_text() == "s" * 200 and (gone / "work" / "outbox" / "pages" / "p2.pgm").exists()
    assert (gone / "work" / "outbox" / "link.txt").is_symlink() and (room / "work" / "linked-folder").is_symlink()


def test_a_room_yerkd_says_is_busy_or_waiting_keeps_all_and_a_yerkd_that_does_not_answer_keeps_every_room(tmp_path, monkeypatch):
    priv, state, projects, led = layer(tmp_path)
    led.inbound_set("m9", state="answered")                                       # no open row: yerkd's word alone
    render = put(state / "rooms" / "room-a" / "work" / "render.pgm", "r", days=5)
    log = put(state / "logs" / "room-a.jsonl", '{"t": 1}\n', days=1)
    monkeypatch.setattr(retention.status, "alive", lambda s: True)
    for said in ({"rooms": [{"room": "room-a", "busy": True, "waiting": 0}]}, {"rooms": [{"room": "room-a", "busy": False, "waiting": 2}]},
                 None):                                                          # running, and not answering
        monkeypatch.setattr(retention.status, "ask", lambda s, said=said: said)
        assert "error" not in retention.run(priv, state, now=NOW) and render.exists() and log.exists(), said
    monkeypatch.setattr(retention.status, "ask", lambda s: {"rooms": [{"room": "room-a", "busy": False, "waiting": 0}]})
    retention.run(priv, state, now=NOW)
    assert not render.exists() and not log.exists()                               # quiet: swept


def test_a_trash_folder_holding_an_open_file_and_a_folder_a_process_runs_in_stay(tmp_path):
    priv, state, projects, led = layer(tmp_path)
    held = put(state / "trash" / retention.day(NOW - 9 * DAY) / "logs" / "room-a.jsonl", "h")
    deep = put(state / "rooms" / "room-a" / "work" / "renders" / "run1" / "r.pgm", "r", days=5)
    proc = tmp_path / "proc"
    for d in (proc / "self" / "fd", proc / "4242" / "fd"):
        d.mkdir(parents=True)
    (proc / "4242" / "cwd").symlink_to(deep.parent)                               # a process runs in the folder the sweep empties
    (proc / "4242" / "fd" / "3").symlink_to(held)                                  # and holds a file in a week-old trash folder
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert held.exists() and "trash" not in r["kinds"] and not deep.exists() and deep.parent.is_dir()


def test_a_file_written_in_the_last_hour_stays_whatever_the_cap(tmp_path):
    priv, state, projects, led = layer(tmp_path, "[retention]\nscratch_mb = 0.0005\n")
    work = state / "rooms" / "room-c" / "work"
    older = put(work / "render-1.pgm", "r" * 100, days=2 / 24)
    newest = put(work / "render-2.pgm", "r" * 2000, days=10 / 1440)                         # ten minutes old, over the cap alone
    r = retention.run(priv, state, now=NOW)
    assert not older.exists() and newest.exists() and r["kinds"]["scratch"] == [1, 100]


def test_a_folder_with_a_keep_file_never_moves_by_age_or_cap_and_its_size_is_said(tmp_path, capsys):
    """Seen live: the sweep took the eleven offer drafts a room wrote and cited in its
    facts, past their two days, and later the room told the owner they were held. A top folder of work/ holding a file named
    KEEP is the room's own work: never moved by age or by the cap, and not counted toward the cap."""
    priv, state, projects, led = layer(tmp_path, "[retention]\nscratch_mb = 0.0005\n")             # 500 bytes
    work = state / "rooms" / "room-a" / "work"
    why = put(work / "offer-2026-10-28" / "KEEP", "the drafts the owner holds\n", days=3)
    drafts = [put(work / "offer-2026-10-28" / "FIVERR.md", "f" * 400, days=3),                # 727 bytes kept: past the cap alone
              put(work / "offer-2026-10-28" / "replies" / "github.txt", "g" * 300, days=5)]
    old = put(work / "old.bin", "o" * 200, days=3)                                          # past its days: moves as before
    deeper = [put(work / "renders" / "run1" / "KEEP", "k", days=3), put(work / "renders" / "run1" / "r.pgm", "r" * 100, days=3)]
    linked = [put(work / "linked-keep" / "a.txt", "a" * 50, days=3), work / "linked-keep" / "KEEP"]
    linked[1].symlink_to(put(tmp_path / "elsewhere" / "KEEP", "k"))                          # a KEEP that is a link keeps nothing
    (folder := work / "linked-folder").symlink_to(tmp_path / "elsewhere", target_is_directory=True)   # and a linked folder
    for link in (linked[1], folder):
        os.utime(link, (NOW - 3 * DAY, NOW - 3 * DAY), follow_symlinks=False)
    notes = put(work / "notes.txt", "n" * 300, days=1)        # under the cap once the old ones left, the kept bytes not counted
    dry = retention.run(priv, state, dry=True, now=NOW)
    r = retention.run(priv, state, now=NOW)
    assert "error" not in r and dry["kinds"]["scratch"] == r["kinds"]["scratch"] == [6, 351]
    assert [p.read_text() for p in (why, *drafts)] == ["the drafts the owner holds\n", "f" * 400, "g" * 300] and notes.exists()
    assert not any(p.exists() or p.is_symlink() for p in (old, *deeper, *linked, folder))
    assert r["kept"] == dry["kept"] == 300 + 27 + 400 + 300                              # the inbox's photo and the KEEP folder
    assert cli.main(["retention", "--dry-run", "--private", str(priv), "--state", str(state)]) == 0
    assert "inbox and KEEP folders: 1 KB, kept" in capsys.readouterr().out


def test_the_morning_line_names_the_rooms_and_top_folders_the_sweep_took(tmp_path):
    """The same morning's diff said "swept: scratch 11 MB" and no more: which room lost which folder is now on the line,
    the biggest first, six top folders at most; a sweep kept before that says its kinds as it did."""
    priv, state, projects, led = layer(tmp_path)
    a, c = (state / "rooms" / name / "work" for name in ("room-a", "room-c"))
    for i in range(11):
        put(a / "offer-2026-10-28" / f"draft-{i}.md", "d" * 100, days=3)
    for i in range(3):
        put(a / "videos" / "reel" / f"frame-{i}.jpg", "v" * 1000, days=3)
    for i in range(31):
        put(c / "voice" / f"note-{i}.ogg", "o" * 10, days=3)
    put(c / "young.txt", "y", days=1)
    assert retention.main(priv, state, now=NOW) == 0
    assert json.loads((state / retention.LAST).read_text())["scratch"] == {
        "room-a": {"offer-2026-10-28": [11, 1100], "videos": [3, 3000]}, "room-c": {"voice": [31, 310]}}
    said = f"{words.PLAIN} swept: scratch 4 KB; scratch: room-a videos (3 files), offer-2026-10-28 (11); room-c voice (31)"
    accounts, cool = load_accounts(priv / "accounts.toml"), Cooldowns(state / "cooldowns.json")
    lines, _ = morning.build(priv, state, accounts, cool, led, {"started": NOW - DAY, "units": []}, NOW + 7200)
    assert retention.line(state, NOW + 60) == ("", said) and said in lines
    many = {f"room-{k}": {f"folder-{k}{j}": [j + 1, 1000 * (k + 1) + j] for j in range(2)} for k in range(4)}   # eight top folders
    (state / retention.LAST).write_text(json.dumps({"at": NOW, "dry": False, "kinds": {"scratch": [12, 9000]}, "scratch": many}))
    assert retention.line(state, NOW + 60) == ("", f"{words.PLAIN} swept: scratch 9 KB; scratch: room-3 folder-31 (2 files), folder-30 (1); "
                                                   "room-2 folder-21 (2), folder-20 (1); room-1 folder-11 (2), folder-10 (1), and 2 more")
    (state / retention.LAST).write_text(json.dumps({"at": NOW, "dry": False, "kinds": {"logs": [1, 2048], "scratch": [11, 11 << 20]}, "inbox": 300}))
    assert retention.line(state, NOW + 60) == ("", f"{words.PLAIN} swept: scratch 11 MB, logs 2 KB")       # as before the rooms
    (state / retention.LAST).write_text(json.dumps({"at": NOW, "dry": False, "kinds": {k: [1, 1 << 30] for k in retention.DAYS}, "inbox": 0}))
    assert words.width(retention.line(state, NOW + 60)[1]) <= words.PHONE                                  # and held to a phone line


def test_a_swept_room_finds_retention_md_in_its_work_folder_and_an_untouched_room_does_not(tmp_path):
    """Nothing the room read said what the sweep took, so it told the owner the drafts were held: the room's own work
    folder now says what went, where it waits and for how long, and how to keep a folder."""
    priv, state, projects, led = layer(tmp_path, "[retention]\nscratch_trash = 3\n")
    room, work = state / "rooms" / "room-a", state / "rooms" / "room-a" / "work"
    put(work / "offer-2026-10-28" / "FIVERR.md", "f" * 100, days=3)
    sent = put(room / "outbox" / "20261018-090000-k1-s1-offer.pdf", "s" * 50, days=3)       # the copy of a file it sent
    put(state / "rooms" / "room-c" / "work" / "young.txt", "y", days=1)                     # nothing past its days
    busy = put(state / "rooms" / "room-b" / "work" / "old.txt", "b", days=5)               # a turn in flight: never swept
    retention.run(priv, state, dry=True, now=NOW)
    assert not list(state.glob("rooms/*/work/RETENTION.md"))                                # a dry run writes none
    retention.run(priv, state, now=NOW)
    note, today = work / "RETENTION.md", retention.day(NOW)
    text = note.read_text()
    assert list(state.glob("rooms/*/work/RETENTION.md")) == [note] and stat.S_IMODE(note.stat().st_mode) == 0o600
    assert f"The sweep of {time.strftime('%a %Y-%m-%d %H:%M', time.localtime(NOW))} moved these" in text
    assert f"\n- offer-2026-10-28/FIVERR.md -> trash/scratch/{today}/rooms/room-a/work/offer-2026-10-28/FIVERR.md\n" in text
    assert f"\n- ../outbox/{sent.name} -> trash/scratch/{today}/rooms/room-a/outbox/{sent.name}\n" in text
    assert "\nThe trash keeps them 3 days after that day" in text and text.endswith("\nA folder under work/ with a file named KEEP is never swept.\n")
    assert (state / "trash" / "scratch" / today / "rooms" / "room-a" / "work" / "offer-2026-10-28" / "FIVERR.md").read_text() == "f" * 100
    before = ago(note, 10).read_text(), note.stat().st_mtime                                # ten days old, and never scratch
    r = retention.run(priv, state, now=NOW + 60)
    assert "scratch" not in r["kinds"] and (note.read_text(), note.stat().st_mtime) == before   # moved nothing: left alone
    put(work / "renders" / "r1.pgm", "r", days=3)
    retention.run(priv, state, now=NOW + DAY)
    assert "- renders/r1.pgm -> " in note.read_text() and "FIVERR" not in note.read_text() and busy.exists()   # rewritten whole
    told = [x for x in context.MECHANICS.read_text().splitlines() if "KEEP" in x]                # and every room is told both
    assert len(told) == 1 and "a folder under work/ with a file named `KEEP` is never swept until its `KEEP` is removed, so" in told[0] and "RETENTION.md at the top of work/" in told[0]


MB = 1_000_000
DAY_ROWS = (("inbound", 100, {"room": "room-a", "state": "answered"}),            # a busy room's day in the ledger: 1,610 rows
            ("turns", 100, {"room": "room-a", "outcome": "ok", "models": "claude-opus-5-5"}),
            ("deliveries", 200, {"room": "room-a", "kind": "reply", "state": "sent"}),
            ("outbound", 200, {"room": "room-a", "kind": "reply", "chars": 900}),
            ("hook_calls", 400, {"room": "room-a", "event": "PostToolUse", "ms": 3.0}),
            ("tool_times", 300, {"room": "room-a", "tool": "Bash", "ms": 410}),
            ("evidence", 300, {"room": "room-a", "tool": "Read", "target": "plans/roof.pdf"}),
            ("shadow", 10, {"room": "room-a", "rule": "figure", "detail": "57 MB"}))
STAMP = {"inbound": "received", "turns": "started", "deliveries": "created", "outbound": "sent"}     # else "t"
KEY = {"inbound": "message_id", "deliveries": "key", "tool_times": "tool_use_id"}


def sparse(path, nbytes, at):
    """A file of `nbytes` that takes no disk (one hole), last written at `at`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(nbytes)
    os.utime(path, (at, at))
    return path


def on_disk(*roots, skip=()):
    """The size of every file under the roots, links never followed, the `skip` folders left out."""
    n = 0
    for root in roots:
        for d, ds, fs in os.walk(root):
            ds[:] = [x for x in ds if Path(d, x) not in skip]
            n += sum(s.st_size for f in fs if stat.S_ISREG((s := Path(d, f).lstat()).st_mode))
    return n


def test_a_busy_month_stays_under_one_fixed_bound_from_day_3_to_day_30(tmp_path):
    """The owner's pass mark (a room should run every day for a month and be as clean as it was on
    day 1): 30 days of a busy room at the shipped defaults, the shape a work room had that day at full size, in
    sparse files: 5 page renders of 60 MB a day in the work folder, 900 MB more in seven minutes on day 10 (one PDF's
    page cuts), 2 sends of 10.6 MB, 40 MB of the person's attachments, 40 KB of stream log and 4 KB assembled, a 10 MB
    transcript of a new session each day, a finished worker every third day, 1,610 ledger rows; the sweep at 04:20 the
    next morning. Everything but the memory tree and work/inbox, measured before and after every sweep, stays under one
    bound fixed before the month starts, while the month writes more than twice that bound. Each worker is a builder and
    leaves what a builder's run builds, at the box's size on Nov 20 (31.8 GB in 130 environments, 11.4 GB of cache folders
    beside them): a 245 MB environment and 88 MB of cache folders in its worktree; on_disk counts a file's length, so sparse."""
    priv, state, projects, led = layer(tmp_path)
    (proc := tmp_path / "proc" / "self" / "fd").mkdir(parents=True)        # a /proc in which nothing holds a file open
    (state / "logs").mkdir()
    room, before = state / "rooms" / "room-a", files(priv)
    work = room / "work"
    t0 = time.mktime((2027, 1, 4, 0, 0, 0, 0, 0, -1))                     # a Monday, a month with no clock change
    RENDER, SEND, INBOX, TRANSCRIPT, WORKER, LOG, ASM, LEDGER = 60 * MB, 10_600_000, 40 * MB, 10 * MB, 3 * MB, 40_000, 4_000, 32 * MB
    DAILY, BURST = 5 * RENDER + 2 * SEND, 15 * RENDER
    BUILT = {".venv/pyvenv.cfg": 200, ".venv/lib/python3.13/site-packages/numpy/_core/_multiarray_umath.so": 245 * MB - 200,
             ".mypy_cache/3.13/yerk_ai/daemon.data.json": 60 * MB, "yerk_ai/__pycache__/daemon.cpython-313.pyc": 20 * MB,
             ".ruff_cache/0.17.1/package-cache": 4 * MB, ".pytest_cache/v/cache/nodeids": 4 * MB}
    BUILD = sum(BUILT.values())                                           # 333 MB a builder
    # The bound, one reason a term:
    # 5 * DAILY: a day's scratch leaves its room by the sweep 3 days on (2 days, and the first sweep past them), and its
    #   folder in trash/scratch/ is deleted 2 sweeps after that (scratch_trash, 1 day): on the disk 5 days at most, wherever it sits.
    # BURST: day 10's page cuts are scratch too, on the disk those 5 days, once in the month.
    # 30 * TRANSCRIPT: a session's transcript keeps 30 days, as long as the month: every one of them.
    # 10 * WORKER: a worker's record and its transcript keep 30 days, as long as the month: all 10.
    # BUILD: a builder's environment and caches are deleted where they stand at the second sweep after its afternoon (built,
    #   1 day), never through the trash: under 2 days on the disk, so one of the workers of every third day at a time.
    # 31 * (LOG + ASM): a day's log raw, 14 gzipped and 8 of each in the trash (31, at most raw size each).
    # LEDGER + MB: the ledger's rows, kept 90 days, longer than the month, and one MB for the tables beside them.
    bound = 5 * DAILY + BURST + 30 * TRANSCRIPT + 10 * WORKER + BUILD + 31 * (LOG + ASM) + LEDGER + MB
    written, seen = 0, []
    for k in range(1, 31):
        day0, sid = t0 + (k - 1) * DAY, f"{k:08x}-0000-4000-8000-{k:012x}"
        for i, h in enumerate((10, 11.5, 13, 14.5, 16)):
            sparse(work / "outbox" / f"day-{k}" / f"render-{i}.pgm", RENDER, day0 + h * 3600)
        for i in range(15 if k == 10 else 0):                             # 900 MB in seven minutes
            sparse(work / "outbox" / "spec-pages" / f"page-{i}.pgm", RENDER, day0 + 11.9 * 3600 + i * 28)
        for i, h in enumerate((12, 15)):
            sparse(room / "outbox" / f"{k:02d}{h}0000-k{k}-s{i}-plan.pdf", SEND, day0 + h * 3600)
        sparse(work / "inbox" / f"m{k}" / "drawing.pdf", INBOX, day0 + 9 * 3600)
        for path, n in ((state / "logs" / "room-a.jsonl", LOG), (room / "assembled.jsonl", ASM)):
            with open(path, "a") as f:
                f.write((json.dumps({"t": day0, "type": "stream_event", "text": "a line the room streamed"}) + "\n") * (n // 80))
            os.utime(path, (day0 + 17 * 3600, day0 + 17 * 3600))
        sparse(project(projects, state, "room-a") / f"{sid}.jsonl", TRANSCRIPT, day0 + 17 * 3600)
        (state / "sessions.json").write_text(json.dumps({"room-a": {"session_id": sid, "account": "one"}}))
        if k % 3 == 0:                                                     # a worker, finished the same afternoon
            folder = sparse(state / "workers" / f"w{k:05d}" / "REPORT.md", 2 * MB, day0 + 15 * 3600).parent
            sparse(projects / project_dir(folder.resolve()) / f"{sid}.jsonl", MB, day0 + 15 * 3600)
            for rel, n in BUILT.items():                                   # what its run built, in its worktree
                sparse(folder / "wt" / rel, n, day0 + 15 * 3600)
            led.worker_add(id=f"w{k:05d}", room="room-a", staging=str(folder), started=day0 + 14 * 3600, finished=day0 + 15 * 3600)
        led.many([(t, {**row, STAMP.get(t, "t"): day0 + 9 * 3600 + i, **({KEY[t]: f"{t}-{k}-{i}"} if t in KEY else {})})
                  for t, n, row in DAY_ROWS for i in range(n)])
        written += DAILY + (BURST if k == 10 else 0) + TRANSCRIPT + (WORKER + BUILD if k % 3 == 0 else 0) + LOG + ASM
        late = on_disk(state, projects, skip={state / "memory", work / "inbox"})       # the day's end, before its sweep
        r = retention.run(priv, state, now=(sweep := day0 + DAY + 4 * 3600 + 20 * 60), proc=proc.parent.parent)
        early = on_disk(state, projects, skip={state / "memory", work / "inbox"})
        seen.append((k, late, early))
        assert "error" not in r, r
        left = retention.scratch(room)                                    # the sweep's own rules, held every morning
        assert sum(s.st_size for _, s in left) <= 500 * MB and all(s.st_mtime >= sweep - 2 * DAY for _, s in left), k
        assert len(list((work / "inbox").glob("m*/drawing.pdf"))) == k and len(list((work / "outbox").iterdir())) <= 3, k
        assert all(d.name >= retention.day(sweep - 7 * DAY) for d in (state / "trash").glob("????-??-??")), k
        assert all(d.name >= retention.day(sweep - DAY) for d in (state / "trash" / "scratch").glob("????-??-??")), k
        assert k < 3 or max(late, early) <= bound, (k, late, early, bound, seen)
    assert written > 2 * bound and files(priv) == before, (written, bound)             # the bound means something; the layer as it was
    assert on_disk(work / "inbox") == 30 * INBOX + 300                                   # every attachment, kept (the fixture's photo too)
