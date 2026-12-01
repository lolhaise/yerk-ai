"""Checks what a deploy check's unit says of how it ended (workers.checked, workers.ended: the unit kept until its Result is
read, then reset-failed, so none stays loaded), what the card says of it (deploy.step: the memory ceiling, a signal, a
failure's stderr), and the interpreter a check starts on when its environment reaches it through a link the unit hides
(workers.check_props, workers.links: uv's own python). Every path of an install is made up under tmp_path (the system's
/bin/sh and /usr/lib stand for a place no root hides); no test but the two marked starts a unit, and those skip where no
user bus answers and inside a Yerk worker's unit."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_deploy_wall import held, hello, made_up, no_real_unit
from yerk_ai import deploy, words, workers

PY = [sys.executable, "-m", "pytest", "-q"]


def ctl(monkeypatch, show=("exit-code\n", 0), reset=0):
    """workers.systemctl stood in: each call kept; `show` answers (stdout, code) or raises, `reset` answers its code or raises."""
    calls = []

    def answer(*a, **_k):
        calls.append(a)
        got = show if a[0] == "show" else reset if a[0] == "reset-failed" else 0
        if isinstance(got, BaseException):
            raise got
        out, code = got if isinstance(got, tuple) else ("", got)
        return subprocess.CompletedProcess(["systemctl", "--user", *a], code, out, "")
    monkeypatch.setattr(workers, "systemctl", answer)
    return calls


def check(tree, private, state, code, out="", err="", **k):
    """checked with a run stood in that answers `code`, `out` and `err`; (its result, the unit it named)."""
    seen = []

    def run(cmd, **_k):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, code, out, err)
    r = workers.checked(PY, cwd=tree, tree=tree, private=private, state=state, run=run, **k)
    return r, seen[0][5].removeprefix("--unit=")


def test_a_check_that_ends_0_makes_no_call_and_one_that_does_not_is_read_once_and_reset_once(tmp_path, monkeypatch):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    calls = ctl(monkeypatch, show=("oom-kill\n", 0))
    r, unit = check(tree, private, state, 0, "1 passed\n")
    assert (r.returncode, r.word, r.limit, calls) == (0, "", 0, [])         # nothing left to read: a check that ends 0 leaves no unit
    r, unit = check(tree, private, state, 3, "", "boom\n")
    assert (r.returncode, r.stdout, r.stderr, r.word, r.limit) == (3, "", "boom\n", "oom-kill", 0)
    assert calls == [("show", f"{unit}.service", "-p", "Result", "--value"), ("reset-failed", f"{unit}.service")]
    calls.clear()
    assert check(tree, private, state, 1)[0].word == "oom-kill" and [c[0] for c in calls] == ["show", "reset-failed"]   # never a stop


@pytest.mark.parametrize("show", [("", 1), ("success\n", 0), ("Failed to connect to bus\n", 0), OSError(2, "no systemctl"),
                                  subprocess.TimeoutExpired("systemctl", 30)])
def test_a_read_that_fails_raises_or_times_out_is_no_word_and_the_reset_is_still_tried(tmp_path, monkeypatch, show):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    calls = ctl(monkeypatch, show=show)
    times = iter([1000.0, 1120.0])
    r, unit = check(tree, private, state, 1, "1 failed\n", "a warning\n", timeout=120, clock=lambda: next(times))
    assert (r.returncode, r.stdout, r.stderr, r.limit, r.word) == (1, "1 failed\n", "a warning\n", 120, "")   # never NoWall
    assert [c[0] for c in calls] == ["show", "reset-failed"] and calls[1][1] == f"{unit}.service"


@pytest.mark.parametrize("reset", [1, OSError(2, "no systemctl"), subprocess.TimeoutExpired("systemctl", 30)])
def test_a_reset_that_fails_changes_nothing_else(tmp_path, monkeypatch, reset):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    calls = ctl(monkeypatch, show=("timeout\n", 0), reset=reset)
    r, _ = check(tree, private, state, 1, "", "late\n")
    assert (r.returncode, r.stderr, r.word, r.limit, len(calls)) == (1, "late\n", "timeout", 0, 2)


def test_ctrl_c_stops_the_unit_then_resets_it_and_is_still_raised(tmp_path, monkeypatch):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    calls = ctl(monkeypatch, reset=OSError(2, "no systemctl"))

    def ctrl_c(cmd, **_k):
        calls.append(("ran", cmd[5].removeprefix("--unit=")))
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        workers.checked(PY, cwd=tree, tree=tree, private=private, state=state, run=ctrl_c)
    unit = calls[0][1]
    assert calls[1:] == [("stop", f"{unit}.service"), ("reset-failed", f"{unit}.service")]


@pytest.mark.parametrize("code, err", [(200, ""), (203, ""), (226, "Failed to set up mount namespacing\n"), (255, ""),
                                       (1, "Failed to connect to bus: No medium found\n"), (1, "Unknown assignment: Made=up\n")])
def test_no_wall_is_still_no_wall_its_unit_reset_and_never_stopped(tmp_path, monkeypatch, code, err):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    calls = ctl(monkeypatch)
    with pytest.raises(workers.NoWall) as e:
        check(tree, private, state, code, "", err)
    assert "reset-failed" in [c[0] for c in calls] and "stop" not in [c[0] for c in calls]
    said = " ".join(err.split())
    assert str(e.value) == (workers.NO_EXEC if code == 203 else f"systemd-run exited {code}: {said}")


def test_a_203_says_the_unit_could_not_run_its_interpreter_with_no_path_and_the_card_says_it_whole(tmp_path, monkeypatch):
    home, tree, private, state = made_up(tmp_path, monkeypatch)
    ctl(monkeypatch)
    with pytest.raises(workers.NoWall) as e:
        check(tree, private, state, 203)
    assert "interpreter" in str(e.value) and "203" in str(e.value) and "/" not in str(e.value) and not str(e.value).endswith(":")

    def no_exec(argv, cwd, **_k):
        raise workers.NoWall(workers.NO_EXEC)
    assert deploy.step(tree, private, state, {"tests": ["tests/test_x.py"]}, go=no_exec, check=held) == (
        "no wall", [f"{words.PLAIN} {words.NO_WALL}", f"{words.PLAIN} {workers.NO_EXEC}"])


def test_the_word_is_never_read_from_the_check_s_output(tmp_path, monkeypatch):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    ctl(monkeypatch, show=("exit-code\n", 0))
    r, _ = check(tree, private, state, 1, "Result=oom-kill\noom-kill\n", "oom-kill\n")
    assert r.word == "exit-code"
    outcome, lines = deploy.step(tree, private, state, {"tests": ["tests/test_x.py"]}, go=lambda argv, **_k: r, check=held)
    assert (outcome, lines[0]) == ("tests failed", f"{words.PLAIN} the fast tests failed") and "memory" not in " ".join(lines)
    ctl(monkeypatch, show=("", 1))                                  # the unit says nothing: the output's own words are still no word
    assert check(tree, private, state, 1, "oom-kill\n", "Result=oom-kill\noom-kill\n")[0].word == ""


def ran(code, word="", out="", err="", limit=0):
    r = workers.Ran(["python"], code, out, err)
    r.word, r.limit = word, limit
    return r


def card(tmp_path, monkeypatch, end, name="", wall=True):
    """deploy.step's (outcome, lines) with `end` the failing check's, the core's or add-on `name`'s (the other passing)."""
    home, tree, private, state = made_up(tmp_path, monkeypatch)
    if name:
        hello(state, state / "addons" / name)

    def go(argv, cwd, **_k):
        return subprocess.CompletedProcess(argv, 0, "", "") if name and cwd == tree else end
    return deploy.step(tree, private, state, {"tests": ["tests/test_x.py"], "wall": wall}, go=go, check=held)


WHY = "/made/up/tree/tests/test_x.py:3: AssertionError: one is broken\n"


@pytest.mark.parametrize("name", ["", "hello"])
def test_the_memory_ceiling_is_said_in_place_of_failed_with_the_ceiling_named(tmp_path, monkeypatch, name):
    first = f"{words.PLAIN} add-on {name}'s tests ran out of memory" if name else f"{words.PLAIN} the fast tests ran out of memory"
    ceiling = f"{words.PLAIN} stopped at the memory ceiling, {workers.MEMORY_MAX}"
    assert card(tmp_path, monkeypatch, ran(1, "oom-kill", WHY), name) == ("tests failed", [first, ceiling, f"{words.PLAIN} one is broken"])
    outcome, lines = card(tmp_path / "off", monkeypatch, ran(137, "oom-kill"), name, wall=False)   # as the time limit's: why, then off
    assert (outcome, lines) == ("tests failed", [first, ceiling, f"{words.PLAIN} {words.WALL_OFF}"])
    assert all(words.width(x) <= words.PHONE for x in lines)


@pytest.mark.parametrize("name", ["", "hello"])
@pytest.mark.parametrize("code, said", [(139, "signal 11, SIGSEGV"), (134, "signal 6, SIGABRT"), (137, "signal 9, SIGKILL")])
def test_a_signal_s_end_is_said_with_its_number_and_name(tmp_path, monkeypatch, name, code, said):
    first = f"{words.PLAIN} a signal ended add-on {name}'s tests" if name else f"{words.PLAIN} a signal ended the fast tests"
    outcome, lines = card(tmp_path, monkeypatch, ran(code, "exit-code", WHY), name)
    assert (outcome, lines) == ("tests failed", [first, f"{words.PLAIN} {said}", f"{words.PLAIN} one is broken"])
    assert all(words.width(x) <= words.PHONE for x in lines)


@pytest.mark.parametrize("end", [ran(128, "exit-code"), ran(128 + 65, "exit-code"), ran(127, "exit-code"), ran(9, "exit-code"),
                                 ran(1, "exit-code", WHY), ran(1, "", WHY), subprocess.CompletedProcess(["p"], 1, WHY, ""),
                                 ran(1, "timeout", WHY), ran(1, "signal")])   # a word that is not the ceiling's, with no limit by the clock
def test_a_code_that_is_no_signal_s_and_a_plain_failure_read_as_on_main(tmp_path, monkeypatch, end):
    why = [f"{words.PLAIN} one is broken"] if end.stdout else []
    assert card(tmp_path, monkeypatch, end) == ("tests failed", [f"{words.PLAIN} the fast tests failed", *why])
    assert card(tmp_path / "a", monkeypatch, end, "hello") == ("tests failed", [f"{words.PLAIN} the fast tests of add-on hello failed", *why])


@pytest.mark.parametrize("word", ["timeout", "oom-kill", "exit-code"])
def test_a_check_past_its_limit_keeps_the_time_lines_whatever_its_code_and_word(tmp_path, monkeypatch, word):
    assert card(tmp_path, monkeypatch, ran(143, word, limit=900)) == (
        "tests failed", [f"{words.PLAIN} the fast tests ran out of time", f"{words.PLAIN} stopped at their limit, 900 s"])


def test_a_failure_with_no_failed_line_gives_its_stderr_s_last_line_with_no_path(tmp_path, monkeypatch):
    err = "Traceback (most recent call last):\n  File \"/made/up/x.py\", line 1\n/made/up/venv/bin/python: No module named pytest.__main__; " \
          "'pytest' is a package and cannot be directly executed\n\n"
    outcome, lines = card(tmp_path, monkeypatch, ran(1, "exit-code", "", err))
    assert outcome == "tests failed" and lines[0] == f"{words.PLAIN} the fast tests failed" and len(lines) == 2
    assert lines[1] == f"{words.PLAIN} python: No module named..." and words.width(lines[1]) <= words.PHONE   # one card line
    assert "/" not in lines[1]
    assert card(tmp_path / "b", monkeypatch, ran(1, "exit-code", WHY, err))[1] == [
        f"{words.PLAIN} the fast tests failed", f"{words.PLAIN} one is broken"]          # a FAILED line: main's card
    assert card(tmp_path / "c", monkeypatch, ran(1, "exit-code", "", ""))[1] == [f"{words.PLAIN} the fast tests failed"]
    dump = "Fatal Python error: Segmentation fault\n\n<truncated rest of calls>\n"      # a fault's dump is no reason: what ended it is said
    for n, end in enumerate((ran(1, "oom-kill", "", "first\nlast\n"), ran(139, "exit-code", "", dump), ran(143, "timeout", "", "late\n", limit=900))):
        assert len(card(tmp_path / f"d{n}", monkeypatch, end)[1]) == 2 and card(tmp_path / f"e{n}", monkeypatch, end)[1][1] != f"{words.PLAIN} last"


def test_each_new_line_fits_a_card_line_and_a_long_add_on_name_is_cut_never_the_fact():
    long = "a-very-long-add-on-name-indeed"
    for template in (words.OF_ADDON_MEMORY, words.OF_ADDON_SIGNAL):
        said = words.named(f"{words.PLAIN} {template}", long)
        assert words.width(said) <= words.PHONE and said.endswith(template.split("{name}")[1]), said
    for template in (words.TESTS_MEMORY, words.TESTS_SIGNAL, words.MEMORY_LIMIT.format(size="1023M"),
                     words.SIGNAL_NAMED.format(n=64, name="SIGRTMAX"), workers.NO_EXEC):
        assert words.width(f"{words.PLAIN} {template}") <= words.PHONE, template


# the interpreter's way (D3): what check_props brings back of the links an interpreter is reached through
def main_props(home, tree, private, state):
    """check_props' answer on main for made_up's layout, an interpreter reached through no link the unit hides, written out."""
    return ["PrivateUsers=yes", f"TemporaryFileSystem={home}:ro", *(f"BindReadOnlyPaths={p}" for p in (tree, sys.prefix, sys.base_prefix,
            private, state)), f"InaccessiblePaths=-{private / 'secrets'}", f"InaccessiblePaths=-{state / 'secrets'}", *workers.doors(),
            *workers.WALLS]


def uv_python(home, at):
    """uv's own python as it lays one out under `at`: the real folder, a link to it named for its minor version, and a venv
    whose bin/python goes through the link (sys.executable, sys.prefix, sys.base_prefix as that venv has them)."""
    real, alias, venv = at / "cpython-3.13.15-linux-x86_64-gnu", at / "cpython-3.13-linux-x86_64-gnu", home / "venv"
    (real / "bin").mkdir(parents=True)
    (real / "bin" / "python3.13").write_text("")
    alias.symlink_to(real.name, target_is_directory=True)
    (venv / "bin").mkdir(parents=True, exist_ok=True)
    (venv / "bin" / "python").symlink_to(alias / "bin" / "python3.13")
    return real, alias, venv / "bin" / "python"


def test_an_interpreter_reached_through_no_link_gives_main_s_answer_byte_for_byte(tmp_path, monkeypatch):
    home, tree, private, state = made_up(tmp_path, monkeypatch)
    (Path(sys.prefix) / "bin").mkdir()
    (Path(sys.prefix) / "bin" / "python").write_text("")           # a plain file: what a copy makes
    monkeypatch.setattr(sys, "executable", str(Path(sys.prefix) / "bin" / "python"))
    assert workers.check_props(tree, private, state, tree) == main_props(home, tree, private, state)
    os.remove(sys.executable)
    os.symlink("/bin/sh", sys.executable)                          # a link out to the system's: every link on its way unhidden
    assert workers.check_props(tree, private, state, tree) == main_props(home, tree, private, state)


def test_a_folder_on_the_way_that_is_a_link_the_unit_hides_comes_back_by_its_own_path_read_only_once(tmp_path, monkeypatch):
    home, tree, private, state = made_up(tmp_path, monkeypatch)
    real, alias, exe = uv_python(home, home / ".local" / "share" / "uv" / "python")
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "prefix", str(exe.parent.parent))
    monkeypatch.setattr(sys, "base_prefix", str(real))
    props = workers.check_props(tree, private, state, tree)
    want = main_props(home, tree, private, state)
    at = want.index(f"BindReadOnlyPaths={state}") + 1
    assert props == [*want[:at], f"BindReadOnlyPaths={alias}", *want[at:]]          # the link's own path, nothing else
    assert workers.links(exe)[0][-2:] == [exe, alias]                                # the venv's own bin/python: already back
    assert not [x for x in props if str(alias) in x and not x.startswith("BindReadOnlyPaths=")]   # never writable
    assert workers.unseen(tree, ["tests"], tree, private, state) is None                # unseen: as on main for this layout
    assert workers.unseen(tree, [str(alias / "lib")], tree, private, state) is None
    monkeypatch.setattr(sys, "base_prefix", str(alias))                               # the link brought back as the base: once
    assert [x for x in workers.check_props(tree, private, state, tree) if str(alias) in x] == [f"BindReadOnlyPaths={alias}"]


@pytest.mark.parametrize("where", ["outside", "in", "through private", "through state", "inside"])
def test_a_link_outside_every_hidden_root_in_or_through_a_secrets_folder_or_already_back_adds_nothing(tmp_path, monkeypatch, where):
    """Each against main's answer for the same input (check_props with no link found): the link under no hidden root; the
    interpreter in the private layer's secrets/; a link that leads into either secrets/; a link inside the tree, brought back."""
    home, tree, private, state = made_up(tmp_path, monkeypatch)
    real = {"through private": private / "secrets", "through state": state / "secrets"}.get(where, home / "uv") / "cpython-3.13.15"
    alias, venv = (tree if where == "inside" else home) / "uv" / "cpython-3.13", (private / "secrets" if where == "in" else home) / "venv"
    for d in (real / "bin", alias.parent, venv / "bin"):
        d.mkdir(parents=True, exist_ok=True)
    (real / "bin" / "python3.13").write_text("")
    alias.symlink_to(real, target_is_directory=True)
    (venv / "bin" / "python").symlink_to(alias / "bin" / "python3.13")
    monkeypatch.setattr(sys, "executable", str(venv / "bin" / "python"))
    monkeypatch.setattr(sys, "prefix", str(venv))
    monkeypatch.setattr(sys, "base_prefix", str(real))
    if where == "outside":                                          # a link there, whose own path no root hides
        monkeypatch.setattr(workers, "links", lambda p: ([Path("/usr/lib")], [Path("/usr"), Path("/usr/lib")]))
    got = workers.check_props(tree, private, state, tree)
    monkeypatch.setattr(workers, "links", lambda p: ([], []))
    assert got == workers.check_props(tree, private, state, tree) and not [x for x in got if x == f"BindReadOnlyPaths={alias}"]


def test_a_link_comes_back_only_when_the_unit_reads_its_target_already_never_as_a_way_in(tmp_path, monkeypatch):
    """A folder link above the tree whose target the unit hides, held by nothing brought back, is not bound: its own path
    would bring every sibling of the tree in under the link's name. A link to a place the unit never hid is: a second name."""
    home, tree, private, state = made_up(tmp_path, monkeypatch)
    disk = home / "disk" / "projects"                                 # hidden with the home; only its `yerk` comes back
    (disk / "yerk" / "venv" / "bin").mkdir(parents=True)
    (disk / "other").mkdir()
    (disk / "yerk" / "venv" / "bin" / "python").write_text("")
    (home / "projects").symlink_to(disk, target_is_directory=True)
    named = home / "projects" / "yerk"                                # the install as its owner names it: through the link
    monkeypatch.setattr(sys, "executable", str(named / "venv" / "bin" / "python"))
    monkeypatch.setattr(sys, "prefix", str(named / "venv"))
    props = workers.check_props(named, private, state, named)
    assert workers.links(sys.executable)[0] == [home / "projects"]
    assert f"BindReadOnlyPaths={named}" in props and not [x for x in props if x.split("=", 1)[-1] in (str(home / "projects"), str(disk))]
    (out := home / "shells").symlink_to("/bin", target_is_directory=True)   # a link the unit hides, to a place it does not
    monkeypatch.setattr(sys, "executable", str(out / "sh"))
    more = workers.check_props(named, private, state, named)
    assert [x for x in more if x not in props] == [f"BindReadOnlyPaths={out}"]
    (home / "tools").mkdir()
    for name in ("python", "beside"):                                 # two links to the same place: one is the interpreter
        (home / "tools" / name).symlink_to("/bin/sh")
    monkeypatch.setattr(sys, "executable", str(home / "tools" / "python"))
    assert [x for x in workers.check_props(named, private, state, named) if x not in props] == [f"BindReadOnlyPaths={home / 'tools' / 'python'}"]


def test_a_way_that_loops_or_cannot_be_read_has_no_links(tmp_path):
    (tmp_path / "a").symlink_to(tmp_path / "b")
    (tmp_path / "b").symlink_to(tmp_path / "a")
    assert workers.links(tmp_path / "a" / "python") == ([], [])
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "d").symlink_to("../e")
    (tmp_path / "e").write_text("")
    found, way = workers.links(tmp_path / "c" / "d")
    assert found == [tmp_path / "c" / "d"] and way[-1] == tmp_path / "e"


# the two real units (each skipped with its reason where no user bus answers and inside a Yerk worker's unit)
def units_of(names):
    """The test's own deploy-check units systemd still holds, loaded in any state."""
    p = workers.systemctl("list-units", f"{workers.CHECK_UNIT}*", "--all", "--plain", "--no-legend", "--no-pager")
    return {u.removesuffix(".service") for u in p.stdout.split() if u.removesuffix(".service") in names}


def recorded(names):
    def run(cmd, **k):
        names.append(cmd[5].removeprefix("--unit="))
        return subprocess.run(cmd, **k)
    return run


def cleared(names):
    for u in names:
        workers.systemctl("stop", f"{u}.service", timeout=30)
        workers.systemctl("reset-failed", f"{u}.service", timeout=30)


@pytest.mark.skipif(bool(why := no_real_unit()), reason=why or "-")
def test_a_real_check_the_ceiling_ends_reads_oom_kill_one_that_ends_3_reads_exit_code_and_neither_stays(tmp_path, monkeypatch):
    tree, private, state = tmp_path / "tree", tmp_path / "private", tmp_path / "state"
    for d in (tree, private, state):
        d.mkdir(mode=0o700)
    monkeypatch.setattr(workers, "MEMORY_MAX", "64M")               # the ceiling lowered for the test
    names, left = [], []
    try:
        hog = workers.checked([sys.executable, "-c", "x = bytearray(400 << 20); print(len(x))"], cwd=tree, tree=tree,
                              private=private, state=state, timeout=60, run=recorded(names))
        left.append(units_of(names))
        three = workers.checked([sys.executable, "-c", "raise SystemExit(3)"], cwd=tree, tree=tree, private=private, state=state,
                                timeout=60, run=recorded(names))
        left.append(units_of(names))
    finally:
        cleared(names)
    assert hog.returncode != 0 and hog.word == "oom-kill" and hog.limit == 0
    assert (three.returncode, three.word) == (3, "exit-code")
    assert left == [set(), set()] and units_of(names) == set()


@pytest.mark.skipif(bool(why := no_real_unit()), reason=why or "-")
def test_a_real_check_whose_interpreter_goes_through_a_link_the_unit_hides_starts_and_on_main_s_props_does_not(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    tree, private, state = home / "tree", home / "private", home / "state"
    for d in (tree, private, state, home / "pythons"):
        d.mkdir(mode=0o700, parents=True)
    base, exe_real = Path(os.path.realpath(sys.base_prefix)), Path(os.path.realpath(sys.executable))
    if not exe_real.is_relative_to(base):
        pytest.skip(f"this interpreter's file is not in its base prefix: {exe_real.name}")
    (alias := home / "pythons" / "alias").symlink_to(base, target_is_directory=True)    # a link in a folder the unit hides
    exe = alias / exe_real.relative_to(base)
    monkeypatch.setattr(sys, "executable", str(exe))                 # the init's interpreter and the check's, through the link
    argv, names = [str(exe), "-I", "-c", "print('ran')"], []
    props = workers.check_props
    try:
        r = workers.checked(argv, cwd=tree, tree=tree, private=private, state=state, timeout=60, run=recorded(names))
        monkeypatch.setattr(workers, "check_props", lambda *a, **k: [x for x in props(*a, **k) if x != f"BindReadOnlyPaths={alias}"])
        with pytest.raises(workers.NoWall) as e:                     # main's answer: the link not brought back
            workers.checked(argv, cwd=tree, tree=tree, private=private, state=state, timeout=60, run=recorded(names))
    finally:
        cleared(names)
    assert (r.returncode, r.stdout.strip(), r.word) == (0, "ran", "") and str(e.value) == workers.NO_EXEC
    assert units_of(names) == set()
