"""Checks the machine's hold (hold.py): the one reader of [needs] hold's file and the waiter a need worker runs its tests
through. Every hold file here is under the test's own temporary folder, and every time a made-up one."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from yerk_ai import hold, needs, words, workers
from yerk_ai.config import REPO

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


# the waiter: `python -m yerk_ai.hold --file F --minutes M --wait W -- COMMAND`, a need worker's every test run
def wrote(out) -> list[str]:
    """A command that writes `out` and exits 3, so a test sees both that it ran and its status passed on."""
    return [sys.executable, "-c", f"open({str(out)!r}, 'w').write('ran'); raise SystemExit(3)"]


def test_the_waiter_runs_the_command_and_passes_its_status_when_not_held(tmp_path):
    out = tmp_path / "out"
    assert hold.main(["--file", str(tmp_path / "none"), "--", *wrote(out)]) == 3 and out.read_text() == "ran"
    out.unlink()
    assert hold.main(["--", *wrote(out)]) == 3 and out.read_text() == "ran"          # no file named: never held
    out.unlink()
    p = subprocess.run([sys.executable, "-m", "yerk_ai.hold", "--file", str(tmp_path / "none"), "--", *wrote(out)],
                       capture_output=True, text=True, timeout=60)
    assert (p.returncode, p.stdout, out.read_text()) == (3, "", "ran")                 # the command Yerk ships, as a worker runs it


def test_the_waiter_held_looks_every_30_s_and_past_its_wait_says_one_line_and_exits_75_running_nothing(tmp_path, capsys):
    f, out, clock, looks = tmp_path / "hold", tmp_path / "out", [NOW], []

    def sleep(s: float) -> None:                         # the writer keeps the file fresh as the clock goes on
        looks.append(s)
        clock[0] += s
        f.write_text(f"{int(clock[0])}\nin use\n")
    f.write_text(f"{int(NOW)}\nin use\n")
    code = hold.main(["--file", str(f), "--minutes", "10", "--wait", "15", "--", *wrote(out)], sleep=sleep, clock=lambda: clock[0])
    assert code == hold.WAITED == 75 and not out.exists()
    assert looks == [30.0] * 30 and clock[0] == NOW + 15 * 60
    assert capsys.readouterr().out == words.HOLD_WAITED.format(span="15 min", code=75) + "\n"
    assert words.HOLD_WAITED.format(span="15 min", code=75) == "nothing was started: the machine is held, and still was after 15 min of waiting (exit 75)"


def test_the_waiter_runs_the_command_once_the_hold_ends_inside_its_wait(tmp_path, capsys):
    f, out, clock = tmp_path / "hold", tmp_path / "out", [NOW]
    f.write_text(f"{int(NOW)}\n")                        # its writer stopped: stale ten minutes on

    def sleep(s: float) -> None:
        clock[0] += s
    assert hold.main(["--file", str(f), "--minutes", "10", "--wait", "15", "--", *wrote(out)], sleep=sleep, clock=lambda: clock[0]) == 3
    assert out.read_text() == "ran" and NOW + 600 < clock[0] <= NOW + 630 and capsys.readouterr().out == ""


def test_the_briefs_of_a_builder_and_a_fix_worker_send_every_test_run_through_the_waiter_and_say_what_75_asks(tmp_path):
    r = {"day": "2026-01-02", "n": 4, "ability": "read a scanned page", "pr": 7, "branch": "need-2026-01-02-4", "head": "a" * 40,
         "asks": [{"room": "example-room", "at": "12:00", "asked": "a", "tried": "b", "needed": "c", "mid": "m-1"}]}
    f = tmp_path / "machine" / "hold"
    conf = {"hold": str(f), "hold_minutes": 12, "hold_wait_minutes": "20"}
    cmd = needs.waiter(conf, REPO)
    assert cmd == f"PYTHONPATH={REPO} {sys.executable} -P -m yerk_ai.hold --file {f} --minutes 12 --wait 20"
    line = needs.waits(cmd)
    assert line == (f"- The machine this runs on gives way while its owner uses it: run every test command (the suite, one test, the "
                    f"pr-check) through `{cmd} -- <command>`, as `{cmd} -- uv run pytest -q`. Its exit 75 means the machine is held "
                    "and nothing was started: wait five minutes and run it again, up to three times; if it still holds, go on with "
                    "everything that needs no test run and say in REPORT.md's first line that the tests could not run because the "
                    "machine was held.\n")
    for text in (needs.brief(r, REPO, "", wait=cmd), needs.fix_brief(r, REPO, "", "- ci/a: failure (x)", wait=cmd)):
        assert f"\n{line}- Never amend" in text
    assert needs.waiter({"hold": "", "hold_minutes": 12}, REPO) == "" and needs.waits("") == ""        # no hold: as before
    assert needs.brief(r, REPO, "") == needs.brief(r, REPO, "", wait="") and "yerk_ai.hold" not in needs.brief(r, REPO, "")
    assert "yerk_ai.hold" not in needs.fix_brief(r, REPO, "", "x") and "yerk_ai.hold" not in needs.read_brief(r, REPO, "")
    assert needs.waiter({"hold": str(f), "hold_minutes": "x"}, REPO).endswith(" --minutes 10 --wait 15")      # their defaults


@pytest.mark.parametrize("home", ["open", "hidden"])
def test_a_workers_unit_sees_the_hold_files_folder_read_only_whatever_else_it_hides_and_nothing_with_no_hold(tmp_path, home):
    state, folder = tmp_path / "state", tmp_path / "state" / "workers" / "abc123"
    folder.mkdir(parents=True)
    (folder / "worker.json").write_text(json.dumps({"room": "r"}))
    f = tmp_path / "machine" / "hold"
    hidden = (state / "rooms",)
    plain = workers.Systemd(state, hidden, workers.MEMORY_MAX, home, list).sandbox(folder, {})
    empty = workers.Systemd(state, hidden, workers.MEMORY_MAX, home, list, lambda: "").sandbox(folder, {})
    props = workers.Systemd(state, hidden, workers.MEMORY_MAX, home, list, lambda: str(f)).sandbox(folder, {})
    assert empty == plain and props == [*plain, "-p", f"BindReadOnlyPaths=-{f.parent}"]
