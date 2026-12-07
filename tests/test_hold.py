"""Checks the machine's hold (hold.py): the one reader of [needs] hold's file and the waiter a need worker runs its tests
through. Every hold file here is under the test's own temporary folder, and every time a made-up one."""
from __future__ import annotations

import pytest

from yerk_ai import hold

NOW = 5000000.0                                          # a made-up now, in seconds since the epoch


def test_the_reader_holds_on_a_fresh_file_and_at_exactly_its_minutes_old_and_not_one_second_past(tmp_path):
    f = tmp_path / "hold"
    f.write_text(f"{int(NOW)}\nin use\n")
    assert hold.held(f, 10, NOW) and hold.held(str(f), 10, NOW)
    f.write_text(f"{int(NOW) - 600}\n")                  # exactly hold_minutes old: still held
    assert hold.held(f, 10, NOW)
    assert not hold.held(f, 10, NOW + 1)                 # one second past: stale
    assert hold.held(f, 11, NOW + 1)                     # the minutes are the caller's
    f.write_text(f" {int(NOW) - 5} \r\nwhy\n")           # the first line read whole, its blanks aside
    assert hold.held(f, 10, NOW)


@pytest.mark.parametrize("text", ["", "\n", "soon\n", "12ab\n", "-5\n", "+4999990\n", "4999990.5\n", "4_999_990\n",
                                  "in use\n4999990\n", "\N{ARABIC-INDIC DIGIT FOUR}999990\n"])
def test_the_reader_holds_nothing_on_an_empty_or_garbled_first_line(tmp_path, text):
    f = tmp_path / "hold"
    f.write_text(text, encoding="utf-8")
    assert not hold.held(f, 10, NOW)


def test_the_reader_holds_nothing_on_a_missing_an_unreadable_a_future_or_a_stale_file_or_an_empty_path(tmp_path):
    f = tmp_path / "hold"
    assert not hold.held(f, 10, NOW)                     # missing
    f.mkdir()                                            # a folder at the path: unreadable
    assert not hold.held(f, 10, NOW)
    g = tmp_path / "bytes"
    g.write_bytes(b"\xff\xfe5000000\n")                  # not text
    assert not hold.held(g, 10, NOW)
    g.write_text(f"{int(NOW) + 1}\n")                    # one second in the future
    assert not hold.held(g, 10, NOW)
    g.write_text(f"{int(NOW) - 601}\n")                  # stale
    assert not hold.held(g, 10, NOW)
    g.write_text(f"{int(NOW)}\n")
    assert hold.held(g, 10, NOW) and not hold.held("", 10, NOW) and not hold.held("  ", 10, NOW)


@pytest.mark.parametrize("value, want", [(None, 10.0), ("", 10.0), ("x", 10.0), (-1, 10.0), (0, 0.0), ("2.5", 2.5), (30, 30.0)])
def test_a_minutes_key_that_is_no_number_or_below_zero_is_its_default(value, want):
    assert hold.minutes(value, 10.0) == want
