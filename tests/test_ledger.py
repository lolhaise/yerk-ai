"""Checks the schema versions and migrations of the ledger, the small database of what ran: a ledger from before versions moves to the current one
in order, order is by the stored time, the indexes exist, a rename is one idempotent step. The step that turned old comma text into rows left in
shrink-1: the one install had run it. This is restart test R4. Every value here is a placeholder."""
import sqlite3
import threading

import pytest

from yerk_ai import ledger as L


def old_ledger(path):
    """A ledger as the code before versions wrote it: the tables, comma text, user_version 0."""
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(L.SCHEMA.split("CREATE TABLE IF NOT EXISTS message_links")[0].rstrip().rstrip(";"))
    L.add_columns(db)
    db.execute("INSERT INTO inbound (message_id, room, channel, sender, received, state, reply_ids) VALUES "
               "('m1', 'r', 'c', 'owner', 100.0, 'answered', 'a,b')")
    db.execute("INSERT INTO inbound (message_id, room, channel, sender, received, state) VALUES ('9', 'r', 'c', 'owner', 200.0, 'answered')")
    db.execute("INSERT INTO inbound (message_id, room, channel, sender, received, state) VALUES ('10', 'r', 'c', 'owner', 150.0, 'answered')")
    db.execute("INSERT INTO turns (room, inbound, outcome, turn_key) VALUES ('r', 'm1', 'ok', 'k1')")
    db.execute("INSERT INTO deliveries (key, room, kind, inbound, state, message_id, created) VALUES "
               "('k1:1', 'r', 'file', 'm1', 'sent', 'o1', 1.0)")
    db.execute("INSERT INTO job_runs (job, message_ids) VALUES ('j', 'x,y,z')")
    db.close()


def links(led, table, row_key, col):
    """The ids of one row's list column, as rows, in order."""
    return [m for (m,) in led.db.execute("SELECT message_id FROM message_links WHERE tbl = ? AND row_key = ? AND col = ? "
                                         "ORDER BY pos", (table, str(row_key), col))]


def test_a_ledger_from_before_versions_migrates_in_order_once(tmp_path):
    old_ledger(tmp_path / "l.sqlite")
    assert sqlite3.connect(tmp_path / "l.sqlite").execute("PRAGMA user_version").fetchone()[0] == 0
    led = L.Ledger(tmp_path / "l.sqlite")
    assert led.migrated == [1, 3] and led.version() == L.MIGRATIONS[-1][0] == 3
    assert led.files_sent_for([]) == [] and led.delivered_for("nobody") == []
    again = L.Ledger(tmp_path / "l.sqlite")
    assert again.migrated == [] and again.version() == 3
    names = {r[0] for r in again.db.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%'")}
    assert {"inbound_room_received", "deliveries_state_key", "message_links_message", "turns_turn_key"} <= names
    assert again.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"             # pull request 12's change stays


def test_order_is_by_the_stored_time_never_by_casting_an_id(tmp_path):
    old_ledger(tmp_path / "l.sqlite")
    led = L.Ledger(tmp_path / "l.sqlite")
    assert led.last_inbound("c") == "9"                      # received 200 > 150, though 10 > 9 as a number
    led.inbound_add("im-abc", "r", "c", "owner", 1, created=300.0)   # a channel whose ids are not numbers
    assert led.last_inbound("c") == "im-abc"
    led.inbound_add("late-replay", "r", "c", "owner", 1, created=50.0)  # received now, made long ago
    assert led.last_inbound("c") == "im-abc"


def test_every_write_of_an_id_list_writes_its_rows(tmp_path):
    led = L.Ledger(tmp_path / "l.sqlite")
    led.inbound_add("m2", "r", "c", "owner", 1)
    led.inbound_set("m2", reply_ids="p,q")
    assert links(led, "inbound", "m2", "reply_ids") == ["p", "q"]
    led.inbound_set("m2", reply_ids="q")
    assert links(led, "inbound", "m2", "reply_ids") == ["q"]
    tid = led.record(room="r", inbound="m2,m3", outcome="ok", turn_key="k2")
    assert links(led, "turns", tid, "inbound") == ["m2", "m3"]
    led.delivery_plan("k2:1", "r", "text", inbound="m2")
    led.delivery_set("k2:1", state="sent", message_id="o2")
    led.delivery_plan("k2:2", "r", "text", inbound="m3")
    led.delivery_set("k2:2", state="sent", message_id="o3")
    led.delivery_plan("k2:1", "r", "text", inbound="other")          # a second plan changes nothing
    assert links(led, "deliveries", "k2:1", "inbound") == ["m2"] and led.delivered_for("m3") == ["o2", "o3"]
    rid = led.job_run_add(job="j", kind="script")
    led.job_run_set(rid, message_ids="a,b")
    assert links(led, "job_runs", rid, "message_ids") == ["a", "b"]


def test_a_ledger_from_before_the_keep_alive_count_gains_it_and_reads_null_where_none_came(tmp_path):
    """Guard: a ledger whose turns table has every column but the keep_alive count (as one made before it) gains each
    column the code has when it opens, its old row reading NULL there; a turn that saw no keep_alive line writes NULL, so
    a row from before and a row with none read alike."""
    from yerk_ai.accounts import Account
    from yerk_ai.engine import RoomProcess, RoomSpec, Turn
    db = sqlite3.connect(tmp_path / "l.sqlite", isolation_level=None)
    db.execute(f"CREATE TABLE turns (id INTEGER PRIMARY KEY, {', '.join(c for c in L.COLUMNS if c != 'keep_alive')})")
    db.execute("INSERT INTO turns (room, outcome, started) VALUES ('r', 'ok', 100.0)")
    db.execute(f"PRAGMA user_version = {L.MIGRATIONS[-1][0]}")
    db.close()
    led = L.Ledger(tmp_path / "l.sqlite")
    assert set(L.COLUMNS) <= {r[1] for r in led.db.execute("PRAGMA table_info(turns)")}
    old = led.rows(1)[0]
    assert (old["room"], old["outcome"], old.get("keep_alive")) == ("r", "ok", None) and set(L.COLUMNS) <= set(old)
    rp = RoomProcess(RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path, ledger=led)
    rp.record(Turn(started=200.0, ended=201.0, outcome="ok", text="done"))
    new = led.rows(1)[0]
    assert (new["started"], new["output_chars"], new.get("keep_alive")) == (200.0, 4, None) and set(L.COLUMNS) <= set(new)


def test_a_ledger_from_before_the_cache_writes_were_counted_apart_gains_the_column_and_every_sum_reads_as_before(tmp_path):
    """tokens_written, the cache writes that tokens_in holds too: a turn's and a worker's, NULL on a row from before. What `usage` reads is the same."""
    from yerk_ai.accounts import Account
    from yerk_ai.engine import RoomProcess, RoomSpec, Turn
    from yerk_ai.workers import run_use
    db = sqlite3.connect(tmp_path / "l.sqlite", isolation_level=None)
    for table, cols, key in (("turns", L.COLUMNS, "id INTEGER PRIMARY KEY"), ("workers", L.WORKERS, "id TEXT PRIMARY KEY")):
        db.execute(f"CREATE TABLE {table} ({key}, {', '.join(c for c in cols if c != 'tokens_written')})")
    db.execute("INSERT INTO turns (room, account, outcome, started, tokens_in, tokens_cached, tokens_out) VALUES ('r', 'one', 'ok', 100.0, 7, 0, 1)")
    db.execute("INSERT INTO workers (id, room, account, started, finished, tokens_in, tokens_cached, tokens_out) VALUES ('w0', 'r', 'one', 100.0, 110.0, 5, 0, 1)")
    db.execute(f"PRAGMA user_version = {L.MIGRATIONS[-1][0]}")
    db.close()
    led = L.Ledger(tmp_path / "l.sqlite")
    assert (led.rows(1)[0]["tokens_in"], led.rows(1)[0]["tokens_written"]) == (7, None) and led.worker_get("w0")["tokens_written"] is None
    rp = RoomProcess(RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path, ledger=led)
    (t := Turn(started=200.0, ended=201.0, outcome="ok", text="done")).result = {
        "type": "result", "subtype": "success", "usage": {"input_tokens": 10, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 3000, "output_tokens": 40}}
    rp.record(t)
    assert [led.rows(1)[0][k] for k in ("tokens_in", "tokens_written", "tokens_cached", "tokens_out")] == [210, 200, 3000, 40]
    (tmp_path / "stdout.jsonl").write_text('{"type": "result", "subtype": "success", "modelUsage": {"a": {"inputTokens": 5, "cacheCreationInputTokens": 50, '
                                           '"cacheReadInputTokens": 500, "outputTokens": 7}, "b": {"inputTokens": 1, "cacheCreationInputTokens": 2, "outputTokens": 1}}}\n')
    led.worker_add(id="w1", room="r", account="one", started=300.0)
    led.worker_set("w1", finished=310.0, **run_use(tmp_path))
    assert [led.worker_get("w1")[k] for k in ("tokens_in", "tokens_written", "tokens_cached", "tokens_out")] == [58, 52, 500, 8]


def test_a_ledger_made_before_the_naming_cards_gains_the_table_when_opened_at_the_version_it_had(tmp_path):
    """A ledger at this code's version made before naming_cards gains the table, its eight columns, when it opens; no step
    is run and its user_version stays as it was, so the code before the table opens it as before."""
    was = L.MIGRATIONS[-1][0]
    db = sqlite3.connect(tmp_path / "l.sqlite", isolation_level=None)
    db.executescript(L.SCHEMA.split("CREATE TABLE IF NOT EXISTS naming_cards")[0].rstrip().rstrip(";"))
    L.add_columns(db)
    db.executescript(L.INDEXES)
    db.execute(f"PRAGMA user_version = {was}")
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'naming_cards'").fetchone()
    db.close()
    led = L.Ledger(tmp_path / "l.sqlite")
    assert [(c[1], c[2], c[5]) for c in led.db.execute("PRAGMA table_info(naming_cards)")] == [
        ("card", "TEXT", 1), ("key", "TEXT", 0), ("first", "TEXT", 0), ("conv", "TEXT", 0), ("name", "TEXT", 0),
        ("asked", "REAL", 0), ("ended", "REAL", 0), ("how", "TEXT", 0)]
    assert (led.version(), led.migrated) == (was, [])
    led.close()
    assert L.Ledger(tmp_path / "l.sqlite").version() == was


def test_a_ledger_ready_made_is_the_one_the_code_makes_on_the_spot(tmp_path, ledgers_ready_made, monkeypatch):
    """Every other test's new ledger is a copy (conftest.ledgers_ready_made): the same tables, rows, version, journal and mode as one made here."""
    def both(n):
        L.Ledger(tmp_path / f"copied-{n}")
        ledgers_ready_made(L.Ledger.__new__(L.Ledger), tmp_path / f"made-{n}")
        return [tmp_path / f"{how}-{n}" for how in ("copied", "made")]

    def held(path):
        db = sqlite3.connect(path)
        return list(db.iterdump()), [db.execute(f"PRAGMA {x}").fetchone() for x in ("user_version", "journal_mode")], path.stat().st_mode
    was, own = map(held, both("now"))
    assert was == own and L.Ledger(tmp_path / "new").migrated == [n for n, _, _ in L.MIGRATIONS] and L.Ledger(tmp_path / "new").migrated == []
    monkeypatch.setattr(L, "ADDED", {t: cols for t, cols in L.ADDED.items() if t != "deploys"})     # a test's own shape, a column short: none is taken out
    now, own = map(held, both("changed"))                                                          # of a ledger as it opens, so its copy is of its own shape
    assert now == own != was and "ran TEXT" in str(was) and "ran TEXT" not in str(now)
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):          # no folder there: the code's own words
        L.Ledger(tmp_path / "nowhere" / "ledger.sqlite")


class Gated(sqlite3.Connection):
    """A connection that waits at its first write of the open it is made in until `gate` lets it: an open that has read what is missing and added nothing."""
    gate = None

    def execute(self, sql, *a):
        if Gated.gate and sql.startswith(("ALTER TABLE", "BEGIN")) and not getattr(self, "through", False):
            self.through = True
            Gated.gate.wait(30)
        return super().execute(sql, *a)


def a_column_behind(path):
    """A ledger from before the code gained its newest column of the workers' table: that column's name."""
    L.Ledger(path).close()
    newest = [*L.ADDED["workers"]][-1]
    db = sqlite3.connect(path)
    db.execute(f"ALTER TABLE workers DROP COLUMN {newest}")
    db.commit()
    db.close()
    return newest


@pytest.mark.parametrize("from_nothing", [False, True], ids=["a-column-the-code-gained", "a-ledger-from-before-versions"])
def test_two_that_open_the_ledger_as_a_column_is_new_both_come_up_and_it_is_there_once(tmp_path, monkeypatch, from_nothing):
    """Each had found it missing and each added it: `duplicate column name`, and the one that died could be yerkd at its start after a deploy."""
    path = tmp_path / "l.sqlite"
    if from_nothing:
        db = sqlite3.connect(path)
        db.executescript(L.SCHEMA)
        db.close()
    newest = [*L.ADDED["workers"]][-1] if from_nothing else a_column_behind(path)
    real, came, died = sqlite3.connect, [], []
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Gated, **k))
    monkeypatch.setattr(Gated, "gate", threading.Barrier(2))

    def open_it():
        try:
            came.append(L.Ledger(path))
        except Exception as e:
            died.append(repr(e))
    two = [threading.Thread(target=open_it) for _ in range(2)]
    for t in two:
        t.start()
    for t in two:
        t.join(60)
    assert died == [] and len(came) == 2
    for led in came:
        cols = [r[1] for r in led.db.execute("PRAGMA table_info(workers)")]
        assert cols.count(newest) == 1 and set(L.ADDED["workers"]) <= set(cols) and led.version() == L.MIGRATIONS[-1][0] and not led.db.in_transaction


def test_an_open_told_that_a_new_ledger_is_locked_as_another_switches_it_to_its_log_asks_again(tmp_path, monkeypatch):
    """SQLite tells one of the two so at once, whatever its timeout: the second of them died of it, on a state folder with no ledger yet or one put back from a copy."""
    real, told, faults = sqlite3.connect, [], [("database is locked", sqlite3.SQLITE_BUSY)] * 3

    class Second(sqlite3.Connection):
        def execute(self, sql, *a):
            if sql == "PRAGMA journal_mode=WAL" and faults:
                what, code = faults.pop()
                told.append(e := sqlite3.OperationalError(what))
                e.sqlite_errorcode = code
                raise e
            return super().execute(sql, *a)
    sqlite3.connect(tmp_path / "l.sqlite").close()
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Second, **k))
    led = L.Ledger(tmp_path / "l.sqlite")
    assert len(told) == 3 and led.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal" and led.version() == L.MIGRATIONS[-1][0]
    faults += [("disk I/O error", sqlite3.SQLITE_IOERR)] * 2                     # any other fault is told at once
    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        L.Ledger(tmp_path / "l.sqlite")
    assert len(told) == 4


def test_an_open_that_misses_nothing_waits_for_no_other_writer(tmp_path):
    """Every hook call opens the ledger, beside a daemon that writes to it all day."""
    L.Ledger(path := tmp_path / "l.sqlite").close()
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")                                  # it holds the write lock for as long as this test runs
    led = L.Ledger(path)
    assert led.migrated == [] and led.version() == L.MIGRATIONS[-1][0] and other.in_transaction
    with pytest.raises(sqlite3.OperationalError, match="locked"):     # held it was
        led.db.execute("PRAGMA busy_timeout=0")
        led.db.execute("BEGIN IMMEDIATE")


def test_a_column_that_cannot_be_added_leaves_none_of_them_half_added(tmp_path, monkeypatch):
    path = tmp_path / "l.sqlite"
    L.Ledger(path).close()
    with monkeypatch.context() as m:
        m.setattr(L, "ADDED", {**L.ADDED, "workers": {**L.ADDED["workers"], "a_new_one": "TEXT", "1 none": "TEXT"}})
        with pytest.raises(sqlite3.OperationalError):
            L.Ledger(path)
    led = L.Ledger(path)
    assert "a_new_one" not in {r[1] for r in led.db.execute("PRAGMA table_info(workers)")} and led.version() == L.MIGRATIONS[-1][0]
