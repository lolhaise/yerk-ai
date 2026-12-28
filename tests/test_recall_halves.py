"""Checks that a memory search runs its two halves at once, the meaning half asked first, and says of each half's failure what it said when
one came after the other: a meaning half that is slow, that fails, that is gone or that answers too late leaves the answer and the log line it
left before, and no thread behind it; a keyword read that fails is answered at once, with the meaning half still out; a search of keywords
alone starts no thread. No provider is ever called: a stand-in answers. Every value here is a placeholder."""
import json
import os
import socket
import sqlite3
import threading
import time

import pytest

from yerk_ai import memindex, memory
from test_embeddings import tree

NAME, SIDE = "what colour is the example kettle", "yerk-recall-meaning"
WAIT = 10.0          # seconds a stand-in waits for the other half to begin, or a test for a thread to end: never reached by a green run


@pytest.fixture
def s(tmp_path):
    s = tree(tmp_path)
    idx = memindex.Index(s.index_db, s.scope)
    idx.sync()
    idx.close()
    before = set(threading.enumerate())
    yield s
    assert not [t.name for t in threading.enumerate() if t not in before and t.is_alive()], "a thread is left running"


def out() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == SIDE]


def near(s) -> list[dict]:
    """The meaning half's rows: the day log's chunk, which the keywords place below the fact's."""
    conn = memindex.connect(s.index_db, readonly=True)
    try:
        return [{"id": i, "path": p, "line": lo, "lines": f"{lo}-{hi}", "text": b, "score": 0.9} for i, p, lo, hi, b in
                conn.execute("SELECT id, path, lo, hi, body FROM chunks WHERE path LIKE '%2026-01-05.md'")]
    finally:
        conn.close()


def names(r: dict) -> list[str]:
    return [h["path"].rpartition("/")[2] for h in r["hits"]]


def test_the_meaning_half_is_asked_first_and_each_half_runs_while_the_other_does(s, monkeypatch):
    """Neither stand-in ends before the other has begun, so one after the other they would never both end."""
    rows, real, asked, read, seen = near(s), memindex.search, threading.Event(), threading.Event(), []

    def meaning(s, q, **how):
        seen.append(("meaning", threading.current_thread().name, how))
        asked.set()
        return ("ok", rows) if read.wait(WAIT / 4) else ("late", [])

    def search(*a, **k):
        assert asked.wait(WAIT / 4), "the keywords were read before the meaning half was asked"
        seen.append(("keywords", threading.current_thread().name))
        read.set()
        return real(*a, **k)
    monkeypatch.setattr(memory, "meaning", meaning)
    monkeypatch.setattr(memindex, "search", search)
    r = memory.ranked(s, NAME, 6, wait=7.0)
    assert out() == []
    assert seen == [("meaning", SIDE, {"pool": memory.POOL, "deadline_s": 7.0}), ("keywords", threading.current_thread().name)]
    assert r["meaning"] == "ok" and names(r) == ["kettle.md", "2026-01-05.md"]


def test_a_search_of_keywords_alone_starts_no_thread(s, monkeypatch):
    monkeypatch.setattr(memory, "meaning", lambda *a, **k: pytest.fail("the meaning half was asked"))
    monkeypatch.setattr(threading, "Thread", lambda *a, **k: pytest.fail("a thread was started"))
    r = memory.ranked(s, NAME, 6, wide=False)
    assert r["ok"] and r["meaning"] == "off" and names(r)[0] == "kettle.md"
    assert memory.lines_on(s, "kettle")                                  # deep recall reads keywords alone


def test_a_slow_meaning_half_is_waited_for_and_its_rows_are_in_the_answer(s, monkeypatch, caplog):
    rows, real, read = near(s), memindex.search, threading.Event()

    def search(*a, **k):
        try:
            return real(*a, **k)
        finally:
            read.set()                                                   # the keywords are read, and only then does the other half answer
    monkeypatch.setattr(memindex, "search", search)
    monkeypatch.setattr(memory, "meaning", lambda s, q, **k: ("ok", rows) if read.wait(WAIT) else ("late", []))
    r = memory.ranked(s, "painted teal", 6)
    assert out() == [] and caplog.messages == [] and r["meaning"] == "ok"
    assert names(r) == ["kettle.md", "2026-01-05.md"] and names(memory.ranked(s, "painted teal", 6, wide=False)) == ["kettle.md"]


@pytest.mark.parametrize("state", ["provider-timeout", "provider-error", "index-timeout", "failure"])
def test_a_meaning_half_that_fails_leaves_the_keywords_and_one_log_line(s, monkeypatch, caplog, state):
    monkeypatch.setattr(memory, "meaning", lambda s, q, **k: (state, []))
    r = memory.ranked(s, NAME, 6)
    assert out() == [] and r == {**memory.ranked(s, NAME, 6, wide=False), "meaning": state}
    assert [(x.name, x.levelname, x.getMessage()) for x in caplog.records] == [
        ("yerk.memory", "WARNING", f"recall: meaning search skipped ({state}); keywords only for this query")]


def test_a_meaning_half_that_breaks_raises_where_it_always_did_and_never_over_a_keyword_failure(s, monkeypatch, caplog):
    """A fault `meaning` does not know (an answer cut off in the middle) goes to who asked for the search, and is nobody's when the keyword
    read, which came first, had failed."""
    monkeypatch.setattr(memory, "meaning", lambda s, q, **k: {}["port"])
    with pytest.raises(KeyError, match="port"):
        memory.ranked(s, NAME, 6)
    os.replace(memindex.live(s.index_db), s.index_db.with_name("away.sqlite"))
    assert memory.ranked(s, NAME, 6) == {"ok": False, "status": "failure", "error": f"no memory index at {s.index_db}; is yerk-index running?"}
    for t in out():
        t.join(WAIT)
    assert caplog.messages == []


def test_a_meaning_half_that_is_gone_is_said_once_for_the_searches_it_misses(s, monkeypatch, caplog):
    monkeypatch.setattr(memory, "_GONE", set())
    gone = threading.get_native_id() + 2**22                             # past any pid Linux gives
    s.index_status.write_text(json.dumps({"pid": gone, "port": 1, "embeddings": {"key": True, "vectors": 3}}))
    got = [memory.ranked(s, NAME, 6) for _ in range(3)]
    assert out() == [] and got == [{**memory.ranked(s, NAME, 6, wide=False), "meaning": "no-index"}] * 3
    assert caplog.messages == ["recall: meaning search skipped (no-index); keywords only until yerk-index answers"]


@pytest.fixture
def silent(s):
    """A yerk-index that takes each call and never answers one: (the settings, the connections it took)."""
    srv, taken, over = socket.create_server(("127.0.0.1", 0)), [], threading.Event()

    def take() -> None:
        while not over.is_set():
            try:
                taken.append(srv.accept()[0])
            except OSError:
                return
    (t := threading.Thread(target=take, name="silent-index")).start()
    s.index_status.write_text(json.dumps({"pid": os.getpid(), "port": srv.getsockname()[1], "embeddings": {"key": True, "vectors": 3}}))
    yield s, taken
    over.set()
    srv.shutdown(socket.SHUT_RDWR)
    srv.close()
    for c in taken:
        c.close()
    for x in [t, *out()]:
        x.join(WAIT)


def test_a_meaning_half_that_answers_too_late_is_waited_for_as_long_as_said_and_no_longer(silent, caplog):
    s, taken = silent
    t = time.monotonic()
    r = memory.ranked(s, NAME, 6, wait=0.3)
    assert out() == [] and time.monotonic() - t >= 0.3 and len(taken) == 1
    assert r == {**memory.ranked(s, NAME, 6, wide=False), "meaning": "index-timeout"}
    assert caplog.messages == ["recall: meaning search skipped (index-timeout); keywords only for this query"]


def test_an_answer_that_comes_a_byte_at_a_time_holds_no_search_past_its_wait(silent, monkeypatch, caplog):
    """Each byte comes inside the call's own wait, so the call goes on; the search does not."""
    s, taken = silent
    monkeypatch.setattr(memory, "ASIDE_MORE", 0.1)
    over = threading.Event()

    def drip() -> None:
        while not over.wait(0.05):
            for c in taken:
                c.send(b"HTTP/1.0 200 OK\r\nX-Slow: " if not over.is_set() else b"")
    (t := threading.Thread(target=drip, name="drip")).start()
    try:
        r = memory.ranked(s, NAME, 6, wait=0.4)
        assert [x.name for x in out()] == [SIDE]                         # the call itself is still out, and ends with the answer
    finally:
        over.set()
        t.join(WAIT)
    assert r == {**memory.ranked(s, NAME, 6, wide=False), "meaning": "index-timeout"}
    assert caplog.messages == ["recall: meaning search skipped (index-timeout); keywords only for this query"]


@pytest.mark.parametrize("fault, said", [
    (sqlite3.OperationalError("interrupted"), {"status": "timeout", "error": "the index was busy for 3 s; memory is not down, try once more"}),
    (sqlite3.DatabaseError("file is not a database"), {"status": "failure", "error": "the index could not be read: file is not a database"}),
    (FileNotFoundError("no memory index at /x"), {"status": "failure", "error": "no memory index at /x"})])
def test_a_keyword_read_that_fails_is_answered_at_once_while_the_meaning_half_is_still_out(s, monkeypatch, caplog, fault, said):
    done, let = [], threading.Event()

    def broken(*a, **k):
        raise fault
    monkeypatch.setattr(memory, "meaning", lambda s, q, **k: done.append(let.wait(WAIT / 4)) or ("provider-error", []))
    monkeypatch.setattr(memindex, "search", broken)
    r = memory.ranked(s, NAME, 6, deadline_s=3.0)
    still = not done
    let.set()                                                            # it ends by itself, and nobody hears of it
    for t in out():
        t.join(WAIT)
    assert still, "the search waited for the meaning half"
    assert r == {"ok": False, **said} and done == [True] and caplog.messages == []
