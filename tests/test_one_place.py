"""Checks of the functions that stand where several were written by hand, each for every place that uses it now: the reader of a
JSON file Yerk AI keeps for itself (config.kept_json), the close of a room's process (Room._closed) and the reader of a verdict on
an older rule (curate.settled)."""
from __future__ import annotations

import threading
from types import SimpleNamespace as NS

import pytest

from yerk_ai import curate
from yerk_ai.config import kept_json
from yerk_ai.room import Room


@pytest.mark.parametrize("held, table, rows", [
    (b'{"a": 1}', {"a": 1}, []), (b'[{"a": 1}]', {}, [{"a": 1}]), (b'"a"', {}, []), (b"null", {}, []), (b'{"a": 1', {}, []), (b"", {}, []),
    (b"\xff\xfe", {}, []), (None, {}, [])])
def test_a_kept_file_reads_as_the_kind_asked_for_or_as_an_empty_one(tmp_path, held, table, rows):
    file = tmp_path / "kept.json"
    if held is not None:
        file.write_bytes(held)
    assert kept_json(file) == table and kept_json(file, list) == rows


def test_a_close_that_raises_still_lets_the_next_start_go():
    at = NS(exited=threading.Event())

    def close():
        raise OSError("it would not end")
    with pytest.raises(OSError):
        Room._closed(at, NS(close=close))
    assert at.exited.is_set()


def test_a_verdict_is_read_by_the_one_that_asks_for_it_alone():
    older = ["rules.md:3 | kept: it still holds", "rules.md:5 | dropped: its job is gone", "rules.md:7 | superseded: said anew since"]
    assert curate.dropped(older) == {"rules.md:5": "its job is gone"}
    assert curate.settled(older) == {"rules.md:3": ("kept", "it still holds"), "rules.md:7": ("superseded", "said anew since")}
