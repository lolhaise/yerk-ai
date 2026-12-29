"""Checks a room's own memory search where one of its halves, the words or the meaning, runs out of time: each has twelve seconds, a late one is waited for, the
half that is in is the answer, and one line before the hits says which was missing. What the prompt hook, the writer's pack and the bench give their searches is
as it was. The two halves are held back by seconds that nobody waits: each is out where it was given less. Every value here is a placeholder."""
import asyncio
import json
import logging
import re
import sqlite3
import threading
import time

import pytest

from yerk_ai import memindex, memory, words
from test_recall_day import DAY, cites, layer, reindex, three_days
from test_room_scope import install, sync

ASK = "example shed key"
WORDS_OUT = "The words were not searched this time.\nOnce more is worth it."
MEANING_OUT = "The meaning was not searched this time.\nA fact in other words may be missing.\nOnce more is worth it."


class Held:
    """The two halves of a search, each held back `words` and `meaning` seconds of a clock of their own: a half given less is out as a real one is, the keyword
    read interrupted, the meaning half with the word `end`. The meaning half finds every chunk of the index but those `but` names. `given`: the seconds each
    search gave each half."""
    def __init__(self, monkeypatch, s, words=0.0, meaning=0.0, end="index-timeout", but=()):
        self.s, self.words, self.meaning, self.end, self.but, self.given, self.left = s, words, meaning, end, but, [], 0.0
        connect, search = memindex.connect, memindex.search

        def opened(db, *, readonly, deadline=None):
            self.left = float("inf") if deadline is None else deadline - time.monotonic()
            return connect(db, readonly=readonly)

        def read(*a, **k):
            self.given.append(("words", round(self.left)))
            if self.words > self.left:
                raise sqlite3.OperationalError("interrupted")
            return search(*a, **k)

        def near(_s, _query, pool=0, deadline_s=0.0):
            self.given.append(("meaning", round(deadline_s)))
            return ("ok", self.rows()) if self.meaning <= deadline_s else (self.end, [])
        monkeypatch.setattr(memindex, "connect", opened)
        monkeypatch.setattr(memindex, "search", read)
        monkeypatch.setattr(memory, "meaning", near)

    def rows(self):
        conn = sqlite3.connect(f"file:{memindex.live(self.s.index_db)}?mode=ro", uri=True)
        try:
            return [{"id": i, "path": p, "line": lo, "lines": f"{lo}-{hi}", "text": b, "score": 0.9} for i, p, lo, hi, b in
                    conn.execute("SELECT id, path, lo, hi, body FROM chunks ORDER BY id") if not any(w in b for w in self.but)]
        finally:
            conn.close()


def asks(y, room="example-room", query=ASK, k=12, since="", until=""):
    return asyncio.run(y.tool_recall(room, query, k, since, until))


@pytest.mark.parametrize(("words_s", "meaning_s"), [(0, 0), (8, 0), (0, 8), (8, 8), (11.5, 11.5)])
def test_a_half_that_is_late_is_waited_for_and_the_answer_is_the_whole_one(tmp_path, monkeypatch, words_s, meaning_s):
    """At five seconds a stall of the disk cost the room one half of its answer. A whole one has no line, as ever."""
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory)
    whole = asks(y)
    held.words, held.meaning = words_s, meaning_s
    r = asks(y)
    assert r == whole and list(r) == ["ok", "status", "hits"] and len(r["hits"]) > 3


def test_the_rooms_own_search_gives_each_half_twelve_seconds_and_no_other_search_does(tmp_path, monkeypatch):
    """What a message starts has ten seconds in all, and the writer's pack waits behind it: neither waits a second longer, nor does a bench's question."""
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory)

    def given(run):
        held.given.clear()
        run()
        return sorted(set(held.given))
    past = "what did we say about the example shed key last week?"
    assert words.PAST.search(past)
    assert given(lambda: asks(y)) == [("meaning", 12), ("words", 12)]
    assert given(lambda: y.recall_for("example-room", past)) == [("meaning", 2), ("words", 3)]
    assert given(lambda: y.search("example-room", ASK, k=6, docs=False)) == [("meaning", 5), ("words", 5)]        # the pack's (texting_recall)
    assert given(lambda: y.texting_recall("example-room", past)) == [("meaning", 2), ("meaning", 5), ("words", 3), ("words", 5)]
    assert given(lambda: memory.lines_on(y.memory, "example kettle")) == [("words", 2)]
    (q := tmp_path / "q.json").write_text(json.dumps({"questions": [{"id": "a", "q": ASK, "answer_tokens": ["key"]}]}))
    assert given(lambda: memory.bench(y.memory, q)) == [("meaning", 5), ("words", 30)]
    assert memory.ROOM_WAIT == 12.0


def test_what_a_message_is_handed_is_no_half_of_a_search_whose_words_ran_out(tmp_path, monkeypatch):
    """The hook has no line to say it in, so a search of its own that ran out of time gives what it gave: no hit, and the replay's fails."""
    y = install(tmp_path)
    Held(monkeypatch, y.memory, words=20)
    assert y.recall_for("example-room", "what did we say about the example shed key last week?")[2] == []
    assert y.search("example-room", ASK, k=6, docs=False) == {"ok": False, "status": "timeout", "error": "the index was busy for 5 s; memory is not down, try once more"}


def test_with_the_words_out_of_time_the_hits_are_the_meanings_and_a_line_says_so(tmp_path, monkeypatch):
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory, words=20, but=("periwinkle",))
    r = asks(y, k=20)
    assert list(r) == ["ok", "status", "line", "hits"] and r["ok"] and r["status"] == "ok" and r["line"] == WORDS_OUT
    assert len(r["hits"]) == len(held.rows()) > 3 and all(set(h) == {"cite", "text"} for h in r["hits"])
    assert "vermilion" in str(r["hits"]) and "periwinkle" not in str(r["hits"])        # the words would have found that one
    held.words = 0.0
    assert "line" not in (r := asks(y, k=20)) and "periwinkle" in str(r["hits"])


@pytest.mark.parametrize("end", ["index-timeout", "provider-timeout", "provider-error", "failure"])
def test_with_the_meaning_out_the_hits_are_the_words_and_a_line_says_what_may_be_missing(tmp_path, monkeypatch, end):
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory, meaning=20, end=end)
    alone = memory.live_first(y.memory, memory.recall(y.memory, ASK, 12, reader=y.reader("example-room")), y.reader("example-room"))
    assert list(alone) == ["ok", "status", "hits"] and alone["hits"]                    # the search itself, asked by who has no use for a line
    r = asks(y)
    assert list(r) == ["ok", "status", "line", "hits"] and r["line"] == MEANING_OUT and r["hits"] == alone["hits"]
    held.meaning = 0.0
    assert "line" not in asks(y)


def test_with_both_out_the_answer_is_the_error_it_was_and_neither_half_is_said_to_be_there(tmp_path, monkeypatch):
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory, words=20, meaning=20)
    busy = {"ok": False, "status": "timeout", "error": "the index was busy for 12 s; memory is not down, try once more"}
    assert asks(y) == asks(y, since=DAY, until=DAY) == busy
    for end in ("no-index", "no-key", "empty", "provider-error"):                       # nor with a meaning half that is not there to ask
        held.end = end
        assert asks(y) == busy


@pytest.mark.parametrize("end", ["no-index", "no-key", "empty"])
def test_a_meaning_half_that_is_not_there_to_ask_is_no_half_that_ran_out(tmp_path, monkeypatch, end):
    """Those say what they said: an install with no key searches words alone every time, and once more would find nothing more."""
    y = install(tmp_path)
    Held(monkeypatch, y.memory, meaning=20, end=end)
    r = asks(y)
    assert list(r) == ["ok", "status", "hits"] and r["hits"]


def test_a_meaning_half_that_breaks_costs_the_room_that_half_alone(tmp_path, monkeypatch):
    """An answer cut off in the middle was a fault of the whole call, the words' hits with it."""
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory)
    monkeypatch.setattr(memory, "meaning", lambda *a, **k: {}["port"])
    assert (r := asks(y))["line"] == MEANING_OUT and r["hits"]
    held.words = 20
    assert asks(y)["status"] == "timeout"


@pytest.mark.parametrize("fault", [sqlite3.DatabaseError("file is not a database"), FileNotFoundError("no memory index at /x")])
def test_an_index_that_is_broken_or_gone_is_said_at_once_with_the_other_half_still_out(tmp_path, monkeypatch, fault):
    y, let, got = install(tmp_path), threading.Event(), []

    def broken(*a, **k):
        raise fault
    monkeypatch.setattr(memory, "ROOM_WAIT", 60.0)
    monkeypatch.setattr(memory, "meaning", lambda *a, **k: let.wait(90) and ("ok", []))
    monkeypatch.setattr(memindex, "search", broken)
    (t := threading.Thread(target=lambda: got.append(asks(y)), daemon=True)).start()
    t.join(20)
    r = got[0] if got else {}
    let.set()
    for x in [t, *(t for t in threading.enumerate() if t.name == "yerk-recall-meaning")]:
        x.join(30)
    assert r and r["status"] == "failure" and str(fault) in r["error"] and set(r) == {"ok", "status", "error"}


@pytest.mark.parametrize("how", ["family", "sealed"])
def test_a_room_that_may_not_read_everything_reads_nothing_more_from_the_meaning_alone(tmp_path, monkeypatch, how):
    """yerk-index knows no room: its rows go through the room's own filter with the words out too, and the line says nothing of whose memory it is."""
    y = install(tmp_path, **{how: True})
    room = {"family": "family-room", "sealed": "frozen-room"}[how]
    y.daily.capture("example-room", "o1", "owner", "the owner's private line about the example shed key")
    y.daily.capture(room, "p1", "person", "this room's own line about the example shed key", who="mom")
    sync(y)
    held = Held(monkeypatch, y.memory, words=20)
    assert "owner's private" in str(held.rows()) and "vermilion" in str(held.rows())
    r = asks(y, room, k=20)
    assert r["line"] == WORDS_OUT and "this room's own line" in str(r["hits"])
    assert "owner's private" not in str(r) and "vermilion" not in str(r) and ("periwinkle" in str(r)) == (how == "sealed")
    held.words, held.meaning = 0.0, 20.0
    r = asks(y, room, k=20)
    assert r["line"] == MEANING_OUT and "this room's own line" in str(r["hits"]) and "owner's private" not in str(r)
    assert not re.search(r"(?i)owner|\bhis\b|\bher\b|your", WORDS_OUT + MEANING_OUT + words.RECALL_WIDENED)


def test_a_range_of_days_with_the_words_out_holds_that_days_files_and_no_doc(tmp_path, monkeypatch):
    s = three_days(tmp_path)
    (folder := s.docs / "yerk" / "changes").mkdir(parents=True)
    (folder / f"kettle-{DAY}.md").write_text(f"### kettle-{DAY} (the kettle)\n\n- A line on the kettle.\n")
    reindex(s)
    held, halves = Held(monkeypatch, s, words=20), []
    r = memory.recall(s, "kettle", 12, 12.0, wait=12.0, since=DAY, until=DAY, halves=halves)
    assert cites(r) == [f"{DAY}.md"] and r["line"] == WORDS_OUT and "widened" not in r and [sorted(h) for h in halves] == [["meaning", "words"]]
    r = memory.recall(s, "kettle", 12, 12.0, wait=12.0, docs=False, halves=[])
    assert r["line"] == WORDS_OUT and cites(r) == ["2026-01-04.md", f"{DAY}.md", "2026-01-06.md"]       # the docs' cut, of the half that knows none
    assert len(held.rows()) == 4


@pytest.mark.parametrize(("outs", "said"), [
    ([("words", 20)], [WORDS_OUT]), ([("meaning", 20)], [MEANING_OUT]), ([(None, 0), ("words", 20)], [WORDS_OUT]), ([("words", 20), (None, 0)], [WORDS_OUT]),
    ([("words", 20), ("meaning", 20)], ["The words were not searched this time.\n" + MEANING_OUT]), ([(None, 0)], [])],
    ids=["words", "meaning", "the-second-search-alone", "the-range-alone", "one-each", "neither"])
def test_an_empty_range_that_lacked_a_half_says_so_beside_its_own_line(tmp_path, monkeypatch, outs, said):
    """That nothing was found in the range is no word on it while half of it went unsearched, even where the search made again without it was whole."""
    s = layer(tmp_path, {"2026-01-04": "- 09:00 a person: the kettle on the low shelf"})
    held, real, runs = Held(monkeypatch, s), memory.ranked, []

    def ranked(*a, **k):
        half, secs = outs[min(len(runs), len(outs) - 1)]
        held.words, held.meaning = secs if half == "words" else 0.0, secs if half == "meaning" else 0.0
        runs.append(k.get("since"))
        return real(*a, **k)
    monkeypatch.setattr(memory, "ranked", ranked)
    r = memory.recall(s, "kettle", 12, 12.0, wait=12.0, since=DAY, until=DAY, halves=[])
    assert runs == [DAY, None] and list(r) == ["ok", "status", "widened", "line", "hits"] and cites(r) == ["2026-01-04.md"]
    assert r["line"] == "\n".join([*said, words.RECALL_WIDENED.format(days=DAY)])


def test_a_line_that_was_replaced_never_stands_alone_in_an_answer_of_the_meaning_half(tmp_path, monkeypatch):
    y = install(tmp_path)
    r = memory.remember(y.memory, y.daily, "example-room", "m1", "Example plant: twice a week now.", "example plant", ("memory/pinned.md:5 | last watered",),
                        y.reader("example-room"))
    assert r["ok"] and r["superseded"]
    sync(y)
    held, every = Held(monkeypatch, y.memory, words=20), Held.rows
    held.rows = lambda: [h for h in every(held) if h["path"].endswith("/pinned.md")]            # the old line's own file, and not its replacement's
    assert "last watered" in str(held.rows()) and "twice a week" not in str(held.rows())
    got = str(asks(y, query="how is the example plant doing?")["hits"])
    assert "twice a week now" in got and got.index("twice a week now") < got.index("last watered")


def test_a_read_the_disk_holds_past_every_deadline_costs_the_words_and_no_second_more(tmp_path, monkeypatch):
    """SQLite looks at its deadline between two steps alone, so one read that blocks held the whole search with the other half long in. The tool's own read is on
    a thread of its own, with what its caller's context says of who asks; every other search reads where it is asked, as before."""
    y, let, got, on = install(tmp_path), threading.Event(), [], []
    held, search = Held(monkeypatch, y.memory), memindex.search

    def blocks(*a, **k):
        on.append((threading.current_thread().name, memory.HEARD_BY.get()))
        assert let.wait(60)
        return search(*a, **k)
    monkeypatch.setattr(memory, "ROOM_WAIT", 0.3)
    monkeypatch.setattr(memory, "ASIDE_MORE", 0.2)
    monkeypatch.setattr(memory, "meaning", lambda *a, **k: ("ok", held.rows()))
    monkeypatch.setattr(memindex, "search", blocks)

    def ask():
        memory.HEARD_BY.set("whoever asks")
        got.append(asks(y))
    (t := threading.Thread(target=ask, name="the-asker", daemon=True)).start()
    t.join(30)
    left = [x for x in threading.enumerate() if x.name == "yerk-recall-words"]
    let.set()
    for x in [t, *left]:
        x.join(30)
    assert got and got[0]["line"] == WORDS_OUT and got[0]["hits"] and len(left) == 1 and on == [("yerk-recall-words", "whoever asks")]
    assert y.search("example-room", ASK, k=6, docs=False)["ok"] and on[1:] == [(threading.current_thread().name, "")]


def test_a_search_whose_halves_are_both_in_waits_for_nothing_more(tmp_path, monkeypatch):
    """The limit is a minute here, and the answer is there long before: no half is waited for past its own end."""
    y, got = install(tmp_path), []
    monkeypatch.setattr(memory, "ROOM_WAIT", 60.0)
    monkeypatch.setattr(memory, "meaning", lambda *a, **k: ("ok", []))
    t = threading.Thread(target=lambda: got.append(asks(y)), daemon=True)
    t.start()
    t.join(30)
    assert got and got[0]["hits"] and "line" not in got[0]


def test_both_halves_are_waited_for_to_one_moment_so_two_late_ones_cost_one_wait(tmp_path, monkeypatch):
    """The meaning's time runs from the search's start, not from when the words are in."""
    y, ends, real = install(tmp_path), {}, memory.aside
    Held(monkeypatch, y.memory)

    def seen(ask, late, name="yerk-recall-meaning"):
        half = real(ask, late, name)
        return lambda until: (ends.update({name: until}), half(until))[1]
    monkeypatch.setattr(memory, "aside", seen)
    assert asks(y)["ok"] and len(ends) == 2 and len(set(ends.values())) == 1, ends


def test_the_journal_says_how_each_half_ended_and_in_how_long(tmp_path, monkeypatch, caplog):
    """So a week's searches are counted off it: how many ran out, and which half."""
    y = install(tmp_path)
    held = Held(monkeypatch, y.memory)

    def said(**k):
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="yerk.daemon"):
            asks(y, **k)
        lines = [r.getMessage() for r in caplog.records if r.name == "yerk.daemon" and r.getMessage().startswith("recall: ")]
        assert len(lines) == 1
        return re.sub(r"\d+\.\d s", "N s", re.sub(r"\d+ hit", "N hit", lines[0]))
    assert said() == "recall: example-room, N hit(s), words ok N s, meaning ok N s"
    held.words = 20
    assert said() == "recall: example-room, N hit(s), words timeout N s, meaning ok N s"
    held.meaning, held.end = 20, "provider-timeout"
    assert said() == "recall: example-room, N hit(s), words timeout N s, meaning provider-timeout N s, timeout"
    held.words = 0
    assert said() == "recall: example-room, N hit(s), words ok N s, meaning provider-timeout N s"
    assert said(since="2001-01-01", until="2001-01-01") == ("recall: example-room, N hit(s), words ok N s, meaning provider-timeout N s, words ok N s, "
                                                            "meaning provider-timeout N s, widened")
    assert said(since="Friday") == "recall: example-room, N hit(s), refused"
    real = memory.aside                                  # the meaning half still out at the end of its time: as long as it was waited for
    monkeypatch.setattr(memory, "aside", lambda ask, late, *name: real(ask, late, *name) if name else lambda until: late)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="yerk.daemon"):
        asks(y)
    assert [r.getMessage() for r in caplog.records if "hit(s)" in r.getMessage()][0].endswith("meaning index-timeout 13.0 s")


def test_the_lines_are_plain_and_a_phone_line_each():
    lines = [x for t in (WORDS_OUT, MEANING_OUT) for x in t.splitlines()]
    assert all(words.width(x) <= words.PHONE and x.endswith(".") for x in lines)
    assert [*words.RECALL_HALF["words"].splitlines(), words.RECALL_AGAIN] == WORDS_OUT.splitlines()
    assert [*words.RECALL_HALF["meaning"].splitlines(), words.RECALL_AGAIN] == MEANING_OUT.splitlines()
