"""Checks the machine's hold (hold.py): the one reader of [needs] hold's file and the waiter a need worker runs its tests
through. Every hold file here is under the test's own temporary folder, and every time a made-up one."""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest

from yerk_ai import hold, needs, words, workers
from yerk_ai.config import REPO

NOW = 5000000.0                                          # a made-up now, in seconds since the epoch


HOST_TMP = hold.OWN_TMP                                  # the daemon's own /tmp and /var/tmp, as shipped


@pytest.fixture(autouse=True)
def host_tmp(monkeypatch):
    """The test's temporary folder is under /tmp (or the gate's /var/tmp), which the daemon's unit reads as its own
    (hold.OWN_TMP): here the daemon is this process, sharing its writer's /tmp, so none is refused but where a test asks."""
    monkeypatch.setattr(hold, "OWN_TMP", ())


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
    assert cmd == (f'YERK_HOLD_PYTHONPATH="${{PYTHONPATH-}}" PYTHONPATH={shlex.quote(str(REPO))} {shlex.quote(sys.executable)} -P -m '
                   f"yerk_ai.hold --file {shlex.quote(str(f))} --minutes 12 --wait 20")
    line = needs.waits(cmd)
    assert line == (f"- The machine this runs on gives way while its owner uses it: run every test command (the suite, one test, the "
                    f"pr-check) through `{cmd} -- <command>`, as `{cmd} -- uv run python tests/suite.py`. Its exit 75 means the machine is held "
                    "and nothing was started: wait five minutes and run it again, up to three times; if it still holds, go on with "
                    "everything that needs no test run and say in REPORT.md's first line that the tests could not run because the "
                    "machine was held.\n")
    for text in (needs.brief(r, REPO, "", wait=cmd), needs.fix_brief(r, REPO, "", "- ci/a: failure (x)", wait=cmd)):
        assert f"\n{line}- Never amend" in text
    assert (f"ALL PASS; answer each line it prints that begins `NOTE weaker:` in one sentence in REPORT.md.\n{line}\nYour REPORT.md's "
            "first line is exactly one of") in needs.read_brief(r, REPO, "x-check", wait=cmd)   # the cold read too
    assert needs.read_brief(r, REPO, "x-check") == needs.read_brief(r, REPO, "x-check", wait="")
    assert needs.waiter({"hold": "", "hold_minutes": 12}, REPO) == "" and needs.waits("") == ""        # no hold: as before
    assert needs.brief(r, REPO, "") == needs.brief(r, REPO, "", wait="") and "yerk_ai.hold" not in needs.brief(r, REPO, "")
    assert "yerk_ai.hold" not in needs.fix_brief(r, REPO, "", "x") and "yerk_ai.hold" not in needs.read_brief(r, REPO, "")
    assert needs.waiter({"hold": str(f), "hold_minutes": "x"}, REPO).endswith(" --minutes 10 --wait 15")      # their defaults


SPECS = {"builder": {"need": {"day": "2026-01-02", "n": 4}}, "read": {"need": {"day": "2026-01-02", "n": 4, "role": "read"}},
         "fix": {"need": {"day": "2026-01-02", "n": 4, "role": "fix"}}, "room": {"room": "r"}, "job": {"room": "r", "job": "nightly"},
         "pictures": {"room": "r", "pictures": "a-batch", "bind": "r"}}


@pytest.mark.parametrize("home", ["open", "hidden", "needs"])
@pytest.mark.parametrize("who", list(SPECS))
def test_a_needs_own_workers_unit_sees_the_hold_files_folder_read_only_and_no_other_workers_unit_and_nothing_with_no_hold(tmp_path, home, who):
    state, folder = tmp_path / "state", tmp_path / "state" / "workers" / "abc123"
    folder.mkdir(parents=True)
    (folder / "worker.json").write_text(json.dumps(SPECS[who]))
    f = tmp_path / "machine" / "hold"
    hidden = (state / "rooms",)
    env = {"YERK_TOKEN_FILE": str(tmp_path / "token")}
    plain = workers.Systemd(state, hidden, workers.MEMORY_MAX, home, list).sandbox(folder, env)
    empty = workers.Systemd(state, hidden, workers.MEMORY_MAX, home, list, lambda: "").sandbox(folder, env)
    props = workers.Systemd(state, hidden, workers.MEMORY_MAX, home, list, lambda: str(f)).sandbox(folder, env)
    assert empty == plain
    assert props == ([*plain, "-p", f"BindReadOnlyPaths=-{f.parent}"] if who in ("builder", "read", "fix") else plain)


def cut(path: str | Path) -> str:
    """A path as a refusal's why names it: cut to hold.NAMED columns, as words.line cuts."""
    return words.line(str(path), hold.NAMED)


def refused(tmp_path: Path) -> dict[str, tuple[str, str]]:
    """Each shape of [needs] hold that cannot be safe, as (path, why); the daemon's state, private and hidden folders made
    (HIDDEN), a FIFO and a folder at the hold's own path. A folder holding more than the hold is `alone`'s, never this."""
    state, private, home = tmp_path / "state", tmp_path / "private", Path.home()
    (tmp_path / "to-home").symlink_to(home)
    for d in (state / "workers" / "w1", state / "memory", private / "memory", state / "rooms" / "a", tmp_path / "secret" / "pages" / "a",
              tmp_path / "fifo", tmp_path / "dir" / "hold"):
        d.mkdir(parents=True, exist_ok=True)
    os.mkfifo(tmp_path / "fifo" / "hold")
    own = "one of the daemon's own"
    return {"relative": ("machine/hold", "it is not an absolute path"),
            "tilde": ("~/machine/hold", "it is not an absolute path"),
            **{f"char {c!r}": (str(tmp_path / f"ma{c}chine" / "hold"), "it holds a space, a quote, a backslash, a colon or a comma")
               for c in (" ", "\t", "'", '"', "\\", ":", ",")},
            "root": ("/hold", "its folder / is the root"),
            "home": (str(home / "x.hold"), f"its folder {cut(home)} is the home"),
            "above the home": (str(home.parent / "x.hold"), f"its folder {cut(home.parent)} holds the home"),
            "the home by a link": (str(tmp_path / "to-home" / "x.hold"), f"its folder {cut(home)} is the home"),
            "home by dots": (f"{tmp_path}/{os.path.relpath(home / 'x.hold', tmp_path)}", f"its folder {cut(home)} is the home"),
            "state": (str(state / "x.hold"), f"its folder {cut(state)} is {own}"),
            "above the state": (str(tmp_path / "x.hold"), f"its folder {cut(tmp_path)} holds {own}"),
            "private": (str(private / "x.hold"), f"its folder {cut(private)} is {own}"),
            "the state's workers": (str(state / "workers" / "x.hold"), f"its folder {cut(state / 'workers')} is inside {own}"),
            "the state's memory": (str(state / "memory" / "x.hold"), f"its folder {cut(state / 'memory')} is inside {own}"),
            "the private memory": (str(private / "memory" / "x.hold"), f"its folder {cut(private / 'memory')} is inside {own}"),
            "a new folder in the state": (str(state / "machine" / "hold"), f"its folder {cut(state / 'machine')} is inside {own}"),
            "hidden": (str(state / "rooms" / "x.hold"), f"its folder {cut(state / 'rooms')} is one no worker sees"),
            "inside a hidden one in the state": (str(state / "rooms" / "a" / "x.hold"), f"its folder {cut(state / 'rooms' / 'a')} is inside {own}"),
            "holds a hidden one": (str(tmp_path / "secret" / "x.hold"), f"its folder {cut(tmp_path / 'secret')} holds pages, which no worker sees"),
            "inside a hidden one": (str(tmp_path / "secret" / "pages" / "a" / "x.hold"),
                                    f"its folder {cut(tmp_path / 'secret' / 'pages' / 'a')} is inside one no worker sees"),
            "a FIFO": (str(tmp_path / "fifo" / "hold"), "it is there and is not a regular file"),
            "a folder": (str(tmp_path / "dir" / "hold"), "it is there and is not a regular file")}


def hidden(tmp_path: Path) -> tuple[Path, ...]:
    """The hidden paths `refused` names: one inside the state folder, one outside it."""
    return (tmp_path / "state" / "rooms", tmp_path / "secret" / "pages")


def test_a_hold_path_that_cannot_be_safe_is_refused_with_why_and_a_folder_of_its_own_is_not(tmp_path):
    state, private = tmp_path / "state", tmp_path / "private"
    for name, (path, why) in refused(tmp_path).items():
        assert hold.usable(path, (state, private), hidden(tmp_path)) == why, name
    for d, names in (("alone", ["hold"]), ("with-temp", ["hold", "hold.tmp", "hold.x1y2"]), ("empty", [])):
        (tmp_path / d).mkdir()
        for n in names:
            (tmp_path / d / n).write_text(f"{int(NOW)}\nin use\n")
    for ok in (tmp_path / "alone" / "hold", tmp_path / "with-temp" / "hold", tmp_path / "empty" / "hold", tmp_path / "not-yet" / "hold",
               tmp_path / "rooms-not" / "hold"):
        assert hold.usable(str(ok), (state, private), hidden(tmp_path)) == "", ok
    assert hold.usable("", (state,)) == hold.usable("   ", (state,)) == ""          # none set: nothing to refuse


def test_a_hold_folder_that_cannot_be_listed_is_not_shown_and_one_not_there_yet_is(tmp_path):
    shut = tmp_path / "shut"
    shut.mkdir()
    shut.chmod(0o300)                                    # entered, never listed: what it holds cannot be known
    try:
        assert hold.alone(str(shut / "hold")) == f"its folder {cut(shut)} cannot be listed" and hold.usable(str(shut / "hold")) == ""
    finally:
        shut.chmod(0o700)
    assert hold.alone(str(shut / "hold")) == "" and hold.alone(str(tmp_path / "not" / "yet" / "hold")) == ""


def test_a_hold_under_the_daemons_own_tmp_or_var_tmp_is_refused_and_the_writers_own_folder_is_not(tmp_path, monkeypatch):
    monkeypatch.setattr(hold, "OWN_TMP", HOST_TMP)
    assert HOST_TMP == ("/tmp", "/var/tmp")
    assert "\nPrivateTmp=yes\n" in (Path(REPO) / "units" / "yerkd.service").read_text()    # why: the daemon's are its own
    for t, path in (("/tmp", "/tmp/hold"), ("/tmp", "/tmp/yerk-hold/hold"), ("/var/tmp", "/var/tmp/hold"), ("/var/tmp", "/var/tmp/a/b/hold")):
        folder = os.path.dirname(path)
        assert hold.usable(path) == f"its folder {folder} is in {t}, and the daemon has a {t} of its own (PrivateTmp)", path
    for path in ("/tmpx/hold", "/var/tmpx/hold", "/var/hold-not-tmp/hold"):
        assert "PrivateTmp" not in hold.usable(path), path
    assert needs.waiter({"hold": "/tmp/yerk-hold/hold"}, REPO) == ""     # never a waiter line in a brief


@pytest.mark.parametrize("home", ["open", "needs"])
def test_a_refused_hold_path_binds_nothing_into_a_needs_own_workers_unit(tmp_path, home):
    state, folder = tmp_path / "state", tmp_path / "state" / "workers" / "abc123"
    folder.mkdir(parents=True)
    (folder / "worker.json").write_text(json.dumps(SPECS["fix"]))
    env = {"YERK_TOKEN_FILE": str(tmp_path / "token")}
    plain = workers.Systemd(state, hidden(tmp_path), workers.MEMORY_MAX, home, list).sandbox(folder, env)
    for name, (path, _) in refused(tmp_path).items():
        if "private" not in name:                        # the launcher knows no private folder: the daemon's reading refuses it
            assert workers.Systemd(state, hidden(tmp_path), workers.MEMORY_MAX, home, list, lambda p=path: p).sandbox(folder, env) == plain, name


def test_the_waiters_command_quotes_every_part_and_a_shell_runs_it_waiting_and_giving_75(tmp_path, monkeypatch):
    f, out = tmp_path / "machine" / "hold", tmp_path / "out"
    f.parent.mkdir()
    conf = {"hold": str(f), "hold_minutes": 10, "hold_wait_minutes": 0}
    with monkeypatch.context() as m:                     # undone alone: host_tmp's own patch stays
        m.setattr(sys, "executable", "/opt/a python/bin/py'3")
        assert needs.waiter(conf, Path("/opt/the tree")) == ('YERK_HOLD_PYTHONPATH="${PYTHONPATH-}" PYTHONPATH=\'/opt/the tree\' '
                                                             "'/opt/a python/bin/py'\"'\"'3' -P -m yerk_ai.hold --file "
                                                             f"{f} --minutes 10 --wait 0")
    cmd = needs.waiter(conf, REPO)
    f.write_text(f"{int(time.time())}\nin use\n")
    p = subprocess.run(["bash", "-c", f"{cmd} -- {shlex.join(wrote(out))}"], capture_output=True, text=True, timeout=60)
    assert (p.returncode, p.stdout, out.exists()) == (75, words.HOLD_WAITED.format(span="0 s", code=75) + "\n", False)
    f.unlink()
    p = subprocess.run(["bash", "-c", f"{cmd} -- {shlex.join(wrote(out))}"], capture_output=True, text=True, timeout=60)
    assert (p.returncode, out.read_text()) == (3, "ran")
    for bad in ("machine/hold", str(tmp_path / "ma chine" / "hold"), str(tmp_path / "it's" / "hold")):
        assert needs.waiter({**conf, "hold": bad}, REPO) == ""          # never a broken command in a brief


@pytest.mark.parametrize("caller", [None, "", "/the/callers/own"])
def test_a_command_run_through_the_waiter_gets_the_callers_own_pythonpath_and_never_imports_the_daemons_checkout(tmp_path, caller):
    tree = tmp_path / "daemon-tree"                     # the daemon's checkout: Yerk's own package and one module only it has
    tree.mkdir()
    (tree / "yerk_ai").symlink_to(Path(REPO) / "yerk_ai")
    (tree / "only_in_the_daemons_tree.py").write_text("")
    cmd = needs.waiter({"hold": str(tmp_path / "machine" / "hold")}, tree)
    probe = [sys.executable, "-c", "import os, sys; print(os.environ.get('PYTHONPATH')); import only_in_the_daemons_tree"]
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", hold.CALLER)} | ({} if caller is None else {"PYTHONPATH": caller})
    p = subprocess.run(["bash", "-c", f"{cmd} -- {shlex.join(probe)}"], capture_output=True, text=True, timeout=60, env=env, cwd=tmp_path)
    assert p.stdout == f"{caller or None}\n" and p.returncode == 1 and "No module named 'only_in_the_daemons_tree'" in p.stderr


def test_the_reader_never_raises_and_a_first_line_of_more_than_20_digits_holds_nothing(tmp_path):
    f = tmp_path / "hold"
    for digits, held in ((20, True), (21, False), (5000, False)):      # leading zeros: the same time, more digits
        f.write_text("0" * (digits - len(str(int(NOW)))) + f"{int(NOW)}\nin use\n")
        assert hold.held(f, 10, NOW) is held, digits
    f.write_text("9" * 20 + "\n")                                     # a time past any clock: future, never held
    assert hold.held(f, 10, NOW) is False


def test_the_readers_parse_is_inside_its_try_even_without_the_digit_bound(tmp_path, monkeypatch):
    f = tmp_path / "hold"
    f.write_text("1" * 5000 + "\n")                     # past Python's own digit limit for int(): a raise, were it outside
    monkeypatch.setattr(hold, "WHOLE", re.compile(r"[0-9]+"))
    assert hold.held(f, 10, NOW) is False


def test_the_reader_and_the_waiter_answer_at_once_on_a_fifo_a_device_or_a_folder_and_hold_nothing(tmp_path):
    fifo, folder, out = tmp_path / "fifo", tmp_path / "folder", tmp_path / "out"
    os.mkfifo(fifo)
    folder.mkdir()
    code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from yerk_ai import hold; t = time.monotonic(); "
            "print([hold.held(p, 10) for p in sys.argv[2:]], time.monotonic() - t < 3)")
    p = subprocess.run([sys.executable, "-I", "-c", code, str(REPO), str(fifo), "/dev/zero", str(folder)],
                       capture_output=True, text=True, timeout=30)        # an open that waits on a writer never returns
    assert p.stdout == "[False, False, False] True\n", p.stderr
    waiter = "import sys; sys.path.insert(0, sys.argv[1]); from yerk_ai import hold; sys.exit(hold.main(sys.argv[2:]))"
    p = subprocess.run([sys.executable, "-I", "-c", waiter, str(REPO), "--file", str(fifo), "--wait", "1", "--", *wrote(out)],
                       capture_output=True, text=True, timeout=30)
    assert (p.returncode, out.read_text()) == (3, "ran")
    assert hold.usable("/dev/zero") != "" and hold.usable(str(fifo)) != ""
    w = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)         # a writer with a fresh time in the pipe: still never read
    try:
        os.write(w, f"{int(NOW)}\nin use\n".encode())
        assert hold.held(fifo, 10, NOW) is False
    finally:
        os.close(w)


def test_the_waiter_says_a_command_it_cannot_find_or_run_in_one_line_with_a_shells_127_or_126(tmp_path, capsys):
    script = tmp_path / "not-runnable"
    script.write_text("#!/bin/sh\necho ran\n")
    script.chmod(0o600)
    for cmd, code, line in ((["echo hi there"], 127, words.HOLD_NOT_FOUND.format(command="'echo hi there'", code=127)),
                            (["YERK_CLAUDE=/bin/false", "echo", "hi"], 127, words.HOLD_NOT_FOUND.format(command="YERK_CLAUDE=/bin/false", code=127)),
                            ([str(script)], 126, words.HOLD_NOT_RUN.format(command=str(script), why="Permission denied", code=126))):
        assert hold.main(["--file", "", "--", *cmd]) == code, cmd
        assert capsys.readouterr() == ("", line + "\n"), cmd
    assert line == f"nothing was run: the command {script} cannot be run: Permission denied (exit 126)"
    assert words.HOLD_NOT_FOUND.format(command="'echo hi there'", code=127) == "nothing was run: the command 'echo hi there' was not found (exit 127)"


# fix round 3: what the hold's folder holds decides only whether a worker is shown it and waits on it, and a tick lists it once
@pytest.mark.parametrize("stray", ["id_key", "holder", "tmpk2j9x_qa", ".hold.swp", "#hold#", "sedAbC123"])
def test_a_folder_holding_more_than_the_hold_is_never_shown_and_never_ends_the_hold_itself(tmp_path, stray):
    d = tmp_path / "machine"
    d.mkdir()
    (d / "hold").write_text(f"{int(NOW)}\nin use\n")
    (d / stray).write_text("a writer's file, or the owner's\n")
    why = f"its folder {cut(d)} holds more than the hold file and its writer's temporary files"
    assert hold.alone(str(d / "hold")) == why and hold.usable(str(d / "hold")) == "" and hold.held(d / "hold", 10, NOW)
    assert needs.waiter({"hold": str(d / "hold")}, REPO) == ""
    (d / stray).unlink()
    assert hold.alone(str(d / "hold")) == "" and needs.waiter({"hold": str(d / "hold")}, REPO) != ""
    for names in (["hold"], ["hold", "hold.tmp", "hold.x1y2"], []):
        e = tmp_path / f"alone-{len(names)}"
        e.mkdir()
        for n in names:
            (e / n).write_text(f"{int(NOW)}\nin use\n")
        assert hold.alone(str(e / "hold")) == "", names
    assert hold.alone("") == hold.alone("machine/hold") == ""          # none set, or relative: `usable` refuses the second


def test_one_reading_lists_each_hold_folder_once_and_a_closed_one_never_answers_again(tmp_path):
    import contextvars
    d = tmp_path / "machine"
    d.mkdir()
    (d / "hold").write_text(f"{int(NOW)}\nin use\n")
    (d / "tmpk2j9x_qa").write_text("1")
    why = f"its folder {cut(d)} holds more than the hold file and its writer's temporary files"
    with hold.once():
        assert hold.alone(str(d / "hold")) == why
        (d / "tmpk2j9x_qa").unlink()                     # gone inside the reading: every later ask the same answer
        assert hold.alone(str(d / "hold")) == hold.alone(f"{d}/./hold") == why
        with hold.once():                                # inside another: the outer one's
            assert hold.alone(str(d / "hold")) == why
        begun = contextvars.copy_context()               # as a task begun inside carries it
    assert hold.alone(str(d / "hold")) == "" and begun.run(hold.alone, str(d / "hold")) == ""   # closed: listed again


# fix round 3: the reader reads the first line's time whatever the rest of the file holds, in UTF-8 with or without a BOM
# or in UTF-16 by its BOM (Windows' own writers); the bytes after the first line are never decoded
TIME = f"{int(NOW)}"
WHYS = {"short latin-1 why": (TIME + "\n").encode() + "café".encode("latin-1"),
        "BOM then time": b"\xef\xbb\xbf" + (TIME + "\nin use\n").encode(),
        "BOM, CRLF": b"\xef\xbb\xbf" + (TIME + "\r\nin use\r\n").encode(),
        "UTF-16 LE, CRLF (Out-File)": (TIME + "\r\nin use\r\n").encode("utf-16-le").join([b"\xff\xfe", b""]),
        "UTF-16 BE": (TIME + "\nin use\n").encode("utf-16-be").join([b"\xfe\xff", b""]),
        "UTF-16, a long why cut mid-pair": (TIME + "\n" + "\N{LOCK}" * 80).encode("utf-16-le").join([b"\xff\xfe", b""]),
        "long why, CJK 3 bytes, offset 1": (TIME + "\nx" + "\u4f7f\u7528\u4e2d" * 60).encode(),
        "long why, e-acute, cut mid-char": (TIME + "\nx" + "é" * 200).encode(),
        "long why, e-acute, cut at a char": (TIME + "\n" + "é" * 200).encode(),
        "long why, emoji 4 bytes, offset 1": (TIME + "\nx" + "\N{LOCK}" * 80).encode(),
        "long ascii why": (TIME + "\n" + "x" * 400).encode(),
        "a carriage return alone": (TIME + "\rin use\r").encode()}


@pytest.mark.parametrize("name", list(WHYS))
def test_the_reader_reads_the_first_lines_time_whatever_the_rest_of_the_file_holds(tmp_path, name):
    f = tmp_path / "hold"
    f.write_bytes(WHYS[name])
    assert hold.held(f, 10, NOW) and hold.first(WHYS[name][:hold.FIRST]) == TIME, name
    assert not hold.held(f, 10, NOW + 11 * 60)           # its time read, so stale all the same


@pytest.mark.parametrize("data", [b"\xef\xbb\xbfsoon\n", b"\xef\xbb\xbf\xef\xbb\xbf" + TIME.encode(), "soon\r\n".encode("utf-16"),
                                  b"\xff\xfe" + TIME.encode(), b"\xff\xfe" + ("1" * 21 + "\n").encode("utf-16-le"),
                                  TIME.encode() + b"\xe9\n", b"\xe9" + TIME.encode() + b"\n", "﻿﻿".encode() + b"\n"])
def test_the_reader_holds_nothing_on_a_garbled_first_line_in_any_of_its_encodings(tmp_path, data):
    f = tmp_path / "hold"
    f.write_bytes(data)
    assert not hold.held(f, 10, NOW)


# fix round 3: the waiter tells a command that is there and cannot start from one that is not there, as a shell does
def test_the_waiter_gives_126_for_a_missing_interpreter_and_127_only_for_a_missing_command_as_a_shell_does(tmp_path, capsys, monkeypatch):
    s, d, n = tmp_path / "tests.sh", tmp_path / "a-folder", tmp_path / "noexec.sh"
    s.write_text("#!/nonexistent/bin/python9\nprint('hi')\n")
    s.chmod(0o755)
    d.mkdir()
    n.write_text("#!/bin/sh\necho hi\n")
    n.chmod(0o644)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}")
    for cmd, code, why in ((str(s), 126, "bad interpreter: No such file or directory"), ("tests.sh", 126, "bad interpreter: No such file or directory"),
                           (str(d), 126, "Permission denied"), (str(n), 126, "Permission denied"),
                           (str(tmp_path / "gone.sh"), 127, ""), ("no-such-command-here", 127, "")):
        assert hold.main(["--file", "", "--", cmd]) == code, cmd
        line = (words.HOLD_NOT_RUN.format(command=shlex.quote(cmd), why=why, code=126) if why else
                words.HOLD_NOT_FOUND.format(command=shlex.quote(cmd), code=127))
        assert capsys.readouterr() == ("", line + "\n"), cmd
        assert subprocess.run(["bash", "-c", shlex.quote(cmd)], capture_output=True).returncode == code, cmd    # a shell's own
