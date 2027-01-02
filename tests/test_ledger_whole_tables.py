"""Checks that five questions the daemon asks on its event loop read their own rows and never a whole table: the files sent for a message, a room's last reply,
what a room last said, and what a turn cut by a restart did and when it was cut. Each answers row for row what it answered in the words it was asked in before
(OLD), on a made-up ledger of many rooms with ties and empty answers in it; each is served by its index (sqlite's own plan of the very text the code sends);
and what it reads off the disk is counted in pages, by the kernel's count for this thread, never in seconds. The three indexes are made at a daemon's start,
by no migration, and a card's edit is no entry of one. A sixth question, what a room was handed in place of its newest need (handed), is new with its index,
the fourth, so it has no words of before; it is served and counted as the five are. Every row is made up."""
import random
import re
from pathlib import Path

import pytest

from yerk_ai.ledger import MIGRATIONS, RUN_INDEXES, START_INDEXES, Ledger

THREE = {"deliveries_replied", "outbound_said", "gates_turn"}
MADE = THREE | {"gates_met"}                                 # what a start makes beside the runs' own
ROOMS = [f"room-{i}" for i in range(7)]                       # the last two have nothing on file
IO = Path("/proc/thread-self/io")

# the questions in the words of the release before
FILES = ("SELECT DISTINCT d.* FROM deliveries d JOIN message_links l ON l.tbl = 'deliveries' AND l.col = 'inbound' AND l.row_key = d.key "
         "WHERE d.kind = 'file' AND d.state = 'sent' AND l.message_id IN ({}) ORDER BY d.created")
LAST_REPLY = "SELECT key FROM deliveries WHERE room = ? AND kind = 'reply' AND state = 'sent' ORDER BY sent DESC LIMIT 1"
PARTS = "SELECT key, message_id, body, sent FROM deliveries WHERE key >= ? AND key < ? AND +state = 'sent'"
LAST_SAID = ("SELECT kind, message_id, body FROM outbound WHERE room = ? AND kind NOT IN ('progress', 'progress-edit') AND message_id IS NOT ? "
             "ORDER BY id DESC LIMIT 1")
CUT = "SELECT t, session_id, detail FROM gates WHERE turn = ? AND gate = 'stop' AND decision = 'cut' ORDER BY id DESC LIMIT 1"
DID = {"parts": "SELECT * FROM deliveries WHERE (key >= ? AND key < ? OR key >= ? AND key < ?) AND state = 'sent' AND kind IN ('reply', 'send', 'file') "
                "ORDER BY created, key",
       "gates": "SELECT * FROM gates WHERE turn = ? AND room = ? ORDER BY id",
       "holds": "SELECT * FROM approvals WHERE room = ? AND gate_id IN (SELECT id FROM gates WHERE turn = ? AND decision = 'hold')",
       "released": "SELECT * FROM approvals WHERE room = ? AND use IS NOT NULL AND released BETWEEN ? AND ? ORDER BY released",
       "workers": "SELECT * FROM workers WHERE room = ? AND job IS NULL AND COALESCE(queued, started) BETWEEN ? AND ? ORDER BY COALESCE(queued, started)"}


class Old:
    """The five as they were, on a ledger with none of the three indexes."""
    def __init__(self, led):
        self.ask = lambda sql, *args: led._select(sql, args)

    def files_sent_for(self, ids):
        want = [m for m in ids if m]
        return self.ask(FILES.format(", ".join("?" * len(want))), *want) if want else []

    def last_reply(self, room):
        if not (r := self.ask(LAST_REPLY, room)):
            return None
        base = r[0]["key"].rsplit(":", 1)[0]
        parts = sorted((p for p in self.ask(PARTS, f"{base}:", f"{base};") if p["key"].rsplit(":", 1)[0] == base), key=lambda p: int(p["key"].rsplit(":", 1)[1]))
        return {"id": str(parts[0]["message_id"]), "sent": float(parts[0]["sent"]), "text": "\n".join(str(p["body"]) for p in parts)}

    def last_outbound(self, room, besides):
        return next(iter(self.ask(LAST_SAID, room, besides)), None)

    def cut_of(self, turn):
        r = self.ask(CUT, turn)
        return {"at": float(r[0]["t"]), "session": str(r[0]["session_id"] or ""), "began": float(str(r[0]["detail"]).split()[-1])} if r else {}

    def did(self, room, turn, began, until):
        args = {"parts": (f"{turn}:", f"{turn};", f"{turn}-s", f"{turn}-t"), "gates": (turn, room), "holds": (room, turn)}
        return {k: self.ask(sql, *args.get(k, (room, began, until))) for k, sql in DID.items()}


def made_up(path, seed, n=900):
    """Every table the five read, in five rooms: times drawn from so few that many rows share one, ids and times that are not there, every kind and state."""
    led, r = Ledger(path), random.Random(seed)
    led.db.execute("BEGIN")
    put = lambda table, **row: led.db.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))  # noqa: E731
    keys = [f"turn{i:03d}{how}:{part}" for i in range(n // 6) for how in ("", "-s1", "-s2", "-n1") for part in range(3)]
    r.shuffle(keys)
    for i, key in enumerate(keys[:n]):
        kind = r.choice(("reply", "reply", "send", "file", "file", "notice", "silent"))
        put("deliveries", key=key, room=r.choice(ROOMS[:5]), kind=kind, body=f"the words of {key}", state=r.choice(("sent", "sent", "sent", "pending", "failed")),
            message_id=f"o{i}", created=r.choice((None, *range(12))), sent=r.choice((None, 4.0, 4.25, 4.5, 7.0, 7.25)))
        for pos, m in enumerate(r.sample(range(40), r.randrange(4))):
            put("message_links", tbl="deliveries", row_key=key, col=r.choice(("inbound", "inbound", "other")), message_id=f"m{m}", pos=pos)
        put("message_links", tbl=r.choice(("turns", "outbound")), row_key=key, col="inbound", message_id=f"m{r.randrange(40)}", pos=0)
    for i in range(n):
        put("outbound", room=r.choice(ROOMS[:5]), kind=r.choice(("progress-edit",) * 6 + ("progress", "reply", "card-note", "file", None)),
            message_id=r.choice((None, f"o{r.randrange(n)}")), body=f"row {i}", sent=float(i))
        put("gates", t=float(i), room=r.choice(ROOMS[:5]), session_id=r.choice((None, "s1", "s2")), turn=f"turn{r.randrange(n // 6):03d}",
            gate=r.choice(("tool", "stop")), decision=r.choice(("pass", "hold", "cut")), detail=f"began {r.randrange(50)}.5")
        put("approvals", room=r.choice(ROOMS[:5]), rule="r", held=float(r.randrange(9)), released=r.choice((None, *map(float, range(9)))), use=r.choice((None, "u")),
            gate_id=r.randrange(1, n))
        put("workers", id=f"w{i:04d}", room=r.choice(ROOMS[:5]), job=r.choice((None, None, "j")), queued=r.choice((None, 3.0)), started=float(r.randrange(9)))
    led.db.execute("COMMIT")
    return led


@pytest.mark.parametrize("seed", range(4))
def test_the_five_answer_row_for_row_what_they_answered_before(tmp_path, seed):
    was, now = Old(made_up(tmp_path / "was.sqlite", seed)), made_up(tmp_path / "now.sqlite", seed)
    now.index_runs()
    r, turns, empty = random.Random(seed), [f"turn{i:03d}" for i in range(152)], 0
    for room in ROOMS:
        assert now.last_reply(room) == was.last_reply(room), room
        for besides in ("", *(f"o{i}" for i in range(0, 900, 60))):
            assert now.last_outbound(room, besides) == was.last_outbound(room, besides), (room, besides)
        for turn in r.sample(turns, 12):
            assert now.did(room, turn, 2.0, 6.0) == was.did(room, turn, 2.0, 6.0), (room, turn)
    for turn in turns:
        assert now.cut_of(turn) == was.cut_of(turn), turn
    for ids in ([], [""], ["none"], *([f"m{i}"] for i in range(40)), *([f"m{i}" for i in r.sample(range(45), k)] for k in (2, 3, 9, 40) for _ in range(5))):
        assert now.files_sent_for(ids) == was.files_sent_for(ids), ids
        empty += not was.files_sent_for(ids)
    assert empty >= 3 and was.last_reply(ROOMS[5]) is None is was.last_outbound(ROOMS[6], "") and was.cut_of("turn151") == {}      # empty answers are among them


def test_of_two_replies_of_one_second_the_later_is_the_last_and_of_two_of_one_moment_the_one_planned_first(tmp_path):
    """As the question answered before: the index alone would give the one written last."""
    led = Ledger(tmp_path / "l.sqlite")
    led.index_runs()
    for key, created, sent in (("b:0", 5.0, 100.25), ("d:0", 6.0, 100.75), ("c:0", 9.0, 100.75), ("a:0", 7.0, 100.5)):
        led.delivery_plan(key, "r", "reply", key)
        led.delivery_set(key, state="sent", message_id=f"m-{key}", created=created, sent=sent)
        assert led.last_reply("r") == Old(led_without(tmp_path, led)).last_reply("r")
    assert led.last_reply("r") == {"id": "m-d:0", "sent": 100.75, "text": "d:0"}


def led_without(tmp_path, led):
    """A copy of the ledger as it stands, without the three."""
    path = tmp_path / f"copy-{len(list(tmp_path.glob('copy-*.sqlite')))}.sqlite"
    led.db.execute("VACUUM INTO ?", (str(path),))
    copy = Ledger(path)
    for name in THREE:
        copy.db.execute(f"DROP INDEX {name}")
    return copy


# what each reads: the text the code sends, sqlite's plan of it, and the pages
ASKED = {"files_sent_for": lambda led: led.files_sent_for(["m-9000"]), "files_sent_for three": lambda led: led.files_sent_for(["m-9000", "m-12", "none"]),
         "last_reply": lambda led: led.last_reply("busy"), "last_outbound": lambda led: led.last_outbound("busy", "none"),
         "did": lambda led: led.did("busy", "turn-7000", 1.0, 2.0), "cut_of": lambda led: led.cut_of("turn-7000"),
         "handed": lambda led: led.handed("busy")}
BY = {"files_sent_for": ["message_links_message"], "files_sent_for three": ["message_links_message"], "last_reply": ["deliveries_replied"],
      "last_outbound": ["outbound_said"], "did": ["gates_turn"], "cut_of": ["gates_turn"], "handed": ["gates_met"]}
OLD_ASKED = {**ASKED, "files_sent_for": lambda led: Old(led).files_sent_for(["m-9000"]),
             "files_sent_for three": lambda led: Old(led).files_sent_for(["m-9000", "m-12", "none"]), "last_reply": lambda led: Old(led).last_reply("busy")}


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """20,000 deliveries and 200,000 outbound rows of 20 rooms. The busy room's last words are 40,000 rows of its cards' edits ago, and what it was
    handed for a need is the oldest gate row of all."""
    led = Ledger(tmp_path_factory.mktemp("big") / "l.sqlite")
    led.db.execute("PRAGMA synchronous=OFF")
    led.gate(room="busy", gate="need", decision="met, not filed", rule="tide-chart", detail="ability: a made-up need")
    led.db.execute("BEGIN")
    room = lambda i: "busy" if i % 2 else f"room-{i % 19}"  # noqa: E731
    led.db.executemany("INSERT INTO deliveries (key, room, kind, body, state, message_id, created, sent) VALUES (?, ?, ?, ?, 'sent', ?, ?, ?)", (
        (f"turn-{i}:0", room(i), "file" if i % 30 == 0 else "reply" if i % 3 else "send", "a made-up line. " * 30, f"o{i}", float(i), i + 0.5) for i in range(20_000)))
    led.db.executemany("INSERT INTO message_links (tbl, row_key, col, message_id, pos) VALUES (?, ?, 'inbound', ?, 0)", (
        (t, f"turn-{i}:0", f"m-{i}") for i in range(20_000) for t in ("deliveries", "turns")))
    led.db.executemany("INSERT INTO outbound (room, kind, message_id, body, sent) VALUES (?, ?, ?, ?, ?)", (
        (room(i), "progress-edit" if i % 20 != 1 or i > 120_000 else "reply", f"o{i}", "a made-up step of a card", float(i)) for i in range(1, 200_001)))
    led.db.executemany("INSERT INTO gates (t, room, turn, gate, decision, detail) VALUES (?, 'busy', ?, 'stop', 'cut', ?)", (
        (float(i), f"turn-{i}", "a made-up reason, " * 5 + "began 1.5") for i in range(15_000)))
    led.db.execute("COMMIT")
    led.checkpoint()
    return led


def pages(led, ask):
    """How many pages of 4 KB this thread read from the ledger's files for `ask`, none of them in sqlite's own memory as it began."""
    size = led.db.execute("PRAGMA page_size").fetchone()[0]
    led.db.execute("PRAGMA shrink_memory")
    was = read()
    out = ask(led)
    return (read() - was) // size, out


def read():
    return int(re.search(r"rchar: (\d+)", IO.read_text())[1])


@pytest.mark.skipif(not IO.is_file(), reason="this kernel keeps no count of a thread's reads")
def test_each_reads_under_60_pages_where_it_read_a_table(big):
    was = {n: pages(big, ask) for n, ask in OLD_ASKED.items()}             # as the release before asked: the count is no blind one
    big.index_runs()
    now = {n: pages(big, ask) for n, ask in ASKED.items()}
    assert {n: x for n, (x, _) in now.items() if x >= 60} == {}
    assert {n: x for n, (x, _) in was.items() if x < 200} == {}
    assert {n: out for n, (_, out) in now.items()} == {n: out for n, (_, out) in was.items()} and all(out for _, out in now.values())


@pytest.mark.parametrize("name", ASKED)
def test_the_text_the_code_sends_is_served_by_its_index_and_walks_none_of_the_tables(big, name):
    big.index_runs()
    sent = []
    big.db.set_trace_callback(sent.append)
    try:
        ASKED[name](big)
    finally:
        big.db.set_trace_callback(None)
    plan = [r[3] for sql in sent for r in big.db.execute(f"EXPLAIN QUERY PLAN {sql}")]
    assert not [x for x in plan if re.search(r"SCAN (d|l|deliveries|message_links|outbound|gates)\b|USING COVERING INDEX sqlite_autoindex_message_links", x)], plan
    assert all(any(i in x for x in plan) for i in BY[name]), plan


def indexes(led):
    return dict(led.db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL").fetchall())


def test_a_ledger_of_the_release_before_opens_and_gains_the_three_at_a_start_and_stays_one_it_can_open(tmp_path):
    led = Ledger(tmp_path / "l.sqlite")
    for name, of in RUN_INDEXES.items():                                     # as that release's own start left it
        led.db.execute(f"CREATE INDEX {name} ON job_runs {of}")
    before, tables = indexes(led), "SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY name"
    shape = led.db.execute(tables).fetchall()
    led.close()
    led = Ledger(tmp_path / "l.sqlite")
    assert led.migrated == [] and indexes(led) == before                     # a command or a run that opens it makes none: the ledger would be held meanwhile
    for _ in range(2):
        led.index_runs()
        after = indexes(led)
        assert set(after) - set(before) == MADE and {n: after[n] for n in before} == before
    assert led.version() == MIGRATIONS[-1][0] == 3 and led.db.execute(tables).fetchall() == shape      # all that release looks at before it opens one
    assert {n: x for _, of in START_INDEXES.values() for n, x in of.items()} == {**RUN_INDEXES, **{n: after[n].split(" ON ")[1].split(" ", 1)[1] for n in MADE}}


def test_a_cards_edit_is_no_entry_of_the_index_and_writes_what_it_wrote(tmp_path):
    """Nine rows of ten in that table are one: each is written on the event loop."""
    wrote = {}
    for name in ("before", "now"):
        led = Ledger(tmp_path / f"{name}.sqlite")
        if name == "now":
            led.index_runs()
        led.outbound(room="r", kind="reply", message_id="o1", body="the reply")
        led.checkpoint()
        for i in range(300):
            led.outbound(room="r", kind="progress-edit" if i % 9 else "progress", message_id="c1", body=f"a made-up step {i} of a card")
        wrote[name] = (tmp_path / f"{name}.sqlite-wal").stat().st_size
        assert name == "before" or led.db.execute("SELECT count(*) FROM outbound INDEXED BY outbound_said WHERE kind NOT IN ('progress', 'progress-edit')").fetchone() == (1,)
        assert led.last_outbound("r", "none")["message_id"] == "o1"
    assert wrote["now"] == wrote["before"] > 0
