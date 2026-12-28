"""Checks that the keyword search, which ranks in the keyword index alone and then reads only the chunks that made it, gives the very rows,
order, scores and word weights of the search it took the place of (`joined`, kept here): with nothing left out, with the docs folder skipped,
with a room's own filter, within a range of days, and with those together; with many chunks of the same rank, at the pool's edge too. A
filter is shown the same rows, and which words a chunk holds is read as the index itself reads them. Every value here is a placeholder."""
import json
import sqlite3
from itertools import islice, product
from pathlib import Path

import pytest

from yerk_ai import memindex, memory

WORDS = ["kettle", "painted", "teal", "lunch", "weather", "forecast", "novel", "reading", "garden", "bicycle", "café", "running"]
QUERIES = ("kettle painted teal", "the reading of a novel in the garden", "cafe running weather", "lunch", "paint kettles forecasts", "tea_pot lid")
DAY = "2026-01-05"


def joined(conn, query, k=6, pool=80, weights=None, skip=None, keep=None, most=0, only=None):
    """memindex.search as it was: one query joining the keyword index with `chunks`, a row of it read for every match before the sort, and the
    index asked, a word at a time, which rows of the pool hold it."""
    if not (ts := memindex.terms(query)):
        return []
    out, args = "", [" OR ".join(f'"{t}"' for t in ts)]
    if skip:
        out, args = " AND instr(c.path, ?) != 1", [*args, f"{skip}/"]
    if only:
        files = [p for (p,) in conn.execute("SELECT path FROM files") if only(p)]
        out, args = f"{out} AND +c.path IN (SELECT value FROM json_each(?))", [*args, json.dumps(files, ensure_ascii=False)]
    cur = conn.execute("SELECT c.id, c.path, c.lo, c.hi, c.body, bm25(chunks_fts) FROM chunks_fts "
                       f"JOIN chunks c ON c.id = chunks_fts.rowid WHERE chunks_fts MATCH ?{out} "
                       "ORDER BY bm25(chunks_fts) LIMIT ?", (*args, pool + most if keep else pool))
    rows = list(islice((r for r in cur if keep(r[1], r[4])), pool)) if keep else cur.fetchall()
    if not rows:
        return []
    total = int((conn.execute("SELECT value FROM meta WHERE key = 'chunks'").fetchone() or [len(rows)])[0])
    ids = [r[0] for r in rows]
    marks = ",".join("?" * len(ids))
    cover = {}
    for t in ts:
        df = conn.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH ?", (f'"{t}"',)).fetchone()[0]
        w = memindex.rarity(total, df)
        if weights is not None:
            weights[t] = w
        for (rid,) in conn.execute(f"SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? AND rowid IN ({marks})", (f'"{t}"', *ids)):
            cover[rid] = cover.get(rid, 0.0) + w
    ranked = sorted(rows, key=lambda r: (-round(cover.get(r[0], 0.0), 2), r[5]))
    return [{"id": cid, "path": p, "line": lo, "lines": f"{lo}-{hi}", "text": body, "score": round(cover.get(cid, 0.0), 2)}
            for cid, p, lo, hi, body, _ in ranked[:k]]


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    """(settings, a read-only connection): 40 note files and six day logs whose lines share twelve words, so that whole runs of chunks tie, a
    docs folder that says the same words more often than any of them, one doc named for a day, and a root whose name only begins as the docs'."""
    private = (at := tmp_path_factory.mktemp("rank")) / "private"
    for d in ("facts", "daily"):
        (private / "memory" / d).mkdir(parents=True)

    def lines(n: int, of: str) -> str:
        return "\n".join(f"## {of} {i}\n\n- the {WORDS[(n + i) % 12]} and the {WORDS[(n * 3 + i * 5) % 12]} were {WORDS[(n + 2 * i) % 12]} again" for i in range(12))
    for n in range(40):
        (private / "memory" / "facts" / f"n{n:02d}.md").write_text(lines(n, "note") + "\n")
    for n in range(6):
        (private / "memory" / "daily" / f"2026-01-0{n + 1}.md").write_text(lines(n, "day") + "\n- the tea_pot lid is teal\n- the tea was in a pot\n")
    (beside := at / "state" / "docs-old").mkdir(parents=True)
    (beside / "kettle.md").write_text("# kettle\n\nkettle kettle teal, and a word more\n")
    s = memory.settings(private, at / "state", {"timezone": "UTC", "also": [str(beside)]})
    (s.docs / "changes").mkdir()
    for n in range(8):
        (s.docs / f"d{n}.md").write_text("\n".join(f"## kettle {i}\n\nkettle kettle kettle lunch lunch teal {n}\n" for i in range(30)) + "\n")
    (s.docs / "changes" / f"kettle-{DAY}.md").write_text("# kettle\n\nkettle kettle kettle lunch\n")
    idx = memindex.Index(s.index_db, s.scope)
    idx.sync()
    idx.close()
    conn = memindex.connect(s.index_db, readonly=True)
    yield s, conn
    conn.close()


def shapes(s: memory.Settings) -> dict:
    """Every shape of call recall makes (memory.ranked): name -> its arguments past the pool."""
    def own(path: str, text: str) -> bool:
        return "/facts/n0" in path and "novel" not in text

    def day(path: str) -> bool:
        return memory.in_range(path, DAY, "2026-01-06")
    return {"plain": {}, "docs off": {"skip": s.docs}, "a room's filter": {"keep": own, "most": 300}, "a filter that keeps none": {"keep": lambda p, t: False, "most": 50},
            "a range": {"skip": s.docs, "only": day}, "a range of no file": {"skip": s.docs, "only": lambda p: False}, "a range alone": {"only": day},
            "docs off in a filtered room": {"skip": s.docs, "keep": own, "most": 40}, "a range in a filtered room": {"skip": s.docs, "keep": lambda p, t: "novel" in t, "most": 9, "only": day}}


def test_every_shape_of_search_gives_the_rows_order_and_weights_the_joined_query_gave(index):
    s, conn = index
    found = dict.fromkeys(shapes(s), 0)
    for (name, how), query, (k, pool) in product(shapes(s).items(), QUERIES, ((6, 80), (5, 5), (80, 160), (20, 1))):
        now, was = {}, {}
        got = memindex.search(conn, query, k, pool, now, **how)
        assert got == joined(conn, query, k, pool, was, **how) and now == was, (name, query, k, pool)
        assert "skip" not in how or not [h for h in got if h["path"].startswith(f"{s.docs}/")], (name, query)
        found[name] += len(got)
    assert [name for name, n in found.items() if not n] == ["a filter that keeps none", "a range of no file"]       # every other shape found some
    assert memindex.search(conn, "the of and", 6) == []


def test_chunks_of_one_rank_stay_in_the_order_the_index_holds_them_at_the_pools_edge_too(index):
    """Equal ranks go by the row's own number, as they did: the last place of a pool falls among chunks that tie for it here."""
    s, conn = index
    ranks = conn.execute("SELECT rowid, bm25(chunks_fts) FROM chunks_fts WHERE chunks_fts MATCH 'lunch' ORDER BY 2, 1").fetchall()
    edges = [n for n in range(2, 60) if ranks[n - 1][1] == ranks[n][1]]
    assert len(edges) > 30
    for pool in edges:
        got = memindex.search(conn, "lunch", pool, pool)
        assert [h["id"] for h in got] == [i for i, _ in ranks[:pool]] and got == joined(conn, "lunch", pool, pool)


@pytest.mark.parametrize("on", [memindex.SKIP_ON, 1])
def test_a_filter_is_shown_the_rows_it_was_shown_in_their_order_and_not_one_past_its_pool(index, monkeypatch, on):
    """`on` 1: the docs hold so many of the best rows that the rank is read again, deeper, and no row is shown twice."""
    s, conn = index
    monkeypatch.setattr(memindex, "SKIP_ON", on)
    for skip, most, (name, kept) in product((None, s.docs), (0, 7, 250, 5000), (("every", lambda p, t: True), ("few", lambda p, t: "/facts/n00" in p), ("none", lambda p, t: False))):
        seen, was = [], []
        got = memindex.search(conn, "kettle teal lunch", 9, 9, skip=skip, keep=lambda p, t: seen.append((p, t)) or kept(p, t), most=most)
        assert got == joined(conn, "kettle teal lunch", 9, 9, skip=skip, keep=lambda p, t: was.append((p, t)) or kept(p, t), most=most)
        assert seen == was and 0 < len(seen) <= 9 + most, (name, most)
        assert name != "every" or len(seen) == 9


@pytest.mark.parametrize("on", [memindex.SKIP_ON, 1])
def test_the_docs_take_no_place_in_the_pool_where_every_best_row_is_theirs(index, monkeypatch, on):
    """However deep the rank is read at first: past 240 rows of theirs here, from the pool and one more on."""
    s, conn = index
    monkeypatch.setattr(memindex, "SKIP_ON", on)
    assert all(h["path"].startswith(f"{s.docs}/") for h in memindex.search(conn, "kettle", 200, 200))
    for pool in (1, 5, 160, 250, 500):                                   # 250: a first read ends among others' rows, and a second goes on
        assert memindex.search(conn, "kettle", pool, pool, skip=s.docs) == joined(conn, "kettle", pool, pool, skip=s.docs) != []
    got = memindex.search(conn, "kettle", 50, 50, skip=s.docs)
    assert len(got) == 50 and not [h for h in got if h["path"].startswith(f"{s.docs}/")]
    assert got[0]["path"] == f"{s.docs}-old/kettle.md"                    # and a folder whose name only begins as theirs is none of them


def test_the_words_a_chunk_holds_are_read_as_the_index_reads_them(index):
    rows = [(1, "", 1, 1, "The café was painted teal."), (2, "", 1, 1, "Nothing here but kettles, a tea_pot."), (3, "", 1, 1, ""), (9, "", 1, 1, "tea in a pot")]
    assert memindex.holders(rows, ["cafe", "paint", "teal", "kettle", "tea_pot", "lunch"]) == {
        "cafe": [1], "paint": [1], "teal": [1], "kettle": [2], "tea_pot": [2], "lunch": []}
    conn, ts = index[1], [*memindex.terms(" ".join(WORDS)), "tea_pot", "again", "zebra"]
    every = conn.execute("SELECT id, path, lo, hi, body FROM chunks").fetchall()
    assert memindex.holders(every, ts) == {t: [i for (i,) in conn.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY rowid", (f'"{t}"',))] for t in ts}


def test_the_search_does_less_of_the_work_the_joined_query_did(index):
    """SQLite's own count of its steps, never a clock: the read of a chunk's row for every match is gone, and so is each word asked of the
    whole index again. A range keeps the query it had, so one that finds nothing takes the same."""
    s, conn = index

    def steps(search, **how) -> int:
        n = [0]
        conn.set_progress_handler(lambda: n.append(1), 1)
        try:
            search(conn, "kettle painted teal lunch weather", 5, 5, **how)
        finally:
            conn.set_progress_handler(None, 0)
        return len(n)
    for name, how in shapes(s).items():
        assert steps(memindex.search, **how) < steps(joined, **how) + ("only" in how), name


def test_a_search_past_its_deadline_is_interrupted(index):
    s, _ = index
    conn = memindex.connect(s.index_db, readonly=True, deadline=0.0)
    try:
        with pytest.raises(sqlite3.OperationalError, match="interrupted"):
            memindex.search(conn, "kettle painted teal lunch weather", 80, 160)
    finally:
        conn.close()
    assert Path(memindex.live(s.index_db)).is_file()
