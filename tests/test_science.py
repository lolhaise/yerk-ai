"""Checks the rooms' data-science Python (science.py): a room's sandbox reaches no package index, so a pip install there is
refused and its python3 had none of numpy, pandas, SciPy or scikit-learn. yerkd builds one environment at the pinned
versions with uv, outside every sandbox, moves it into place whole, and puts its bin first on each shell room's PATH; a
trusted room's wall re-opens it read only once it is there. A script job's PATH starts with the same bin, so a line a room
books finds the python3 it found in that room's shell. No test here reaches the network: uv is a stand-in."""
import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from test_trusted_room import covered, layout

from yerk_ai import daemon, jobrun, science, words
from yerk_ai.daemon import Yerkd


def stand_in(tmp_path: Path, monkeypatch, fail: str = "") -> list[list[str]]:
    """uv as a stand-in executable the build finds, and its runs recorded: `venv` makes the folder's bin, `pip` fails with
    `fail` as its last word when one is given."""
    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir(parents=True, exist_ok=True)
    uv.write_text("#!/bin/sh\nexit 0\n")
    uv.chmod(0o755)
    monkeypatch.setattr(science, "UV", str(uv))
    runs: list[list[str]] = []
    real = subprocess.run

    def run(argv, **kw):
        if argv[1:] == ["-I", "-c", science.SAY]:
            return real(argv, **kw)                                    # the python3 saying what it is (science.said)
        runs.append(list(argv))
        if argv[1] == "venv":
            (Path(argv[-1]) / "bin").mkdir(parents=True)
        if argv[1] == "pip" and fail:
            return subprocess.CompletedProcess(argv, 2, "", f"Resolved 18 packages\n{fail}\n")
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(science.subprocess, "run", run)
    return runs


def test_the_pins_name_each_library_asked_for_at_one_version_each():
    pins = [x for x in science.PINS.read_text().splitlines() if x and not x.startswith("#")]
    assert all(x.count("==") == 1 for x in pins), pins
    assert {"numpy", "pandas", "scipy", "scikit-learn", "matplotlib"} <= {x.split("==")[0] for x in pins}


def test_a_build_makes_the_environment_over_the_rooms_python3_and_moves_it_into_place_whole(tmp_path, monkeypatch):
    """The first build: a venv over the python3 on the PATH that keeps that python's own libraries, then the pins installed
    as copies (uv's cache is behind a trusted room's wall), into a folder of its own that becomes science/ only when whole."""
    runs = stand_in(tmp_path, monkeypatch)
    state = tmp_path / "state"
    state.mkdir()
    assert science.build(state) == (True, "")
    venv, pip = runs
    assert venv[1:3] == ["venv", "--quiet"] and "--system-site-packages" in venv and "--relocatable" in venv
    assert venv[venv.index("--python") + 1] == os.path.realpath(str(science.shutil.which("python3"))) and venv[-1] == str(state / "science.new")
    assert pip[1:3] == ["pip", "install"] and pip[pip.index("--link-mode") + 1] == "copy" and pip[-2:] == ["-r", str(science.PINS)]
    assert pip[pip.index("--python") + 1] == str(state / "science.new" / "bin" / "python")
    assert sorted(p.name for p in state.iterdir()) == ["science"] and science.ready(state, science.said("python3", subprocess.run))
    assert science.reads(state) == [(state / "science").resolve()]


def test_a_built_environment_is_built_again_only_when_its_pins_change(tmp_path, monkeypatch):
    runs = stand_in(tmp_path, monkeypatch)
    state = tmp_path / "state"
    state.mkdir()
    science.build(state)
    (state / "science" / "lib").mkdir()
    assert science.build(state) == (True, "") and len(runs) == 2                   # ready: nothing run
    pins = tmp_path / "science.txt"
    pins.write_text(science.PINS.read_text() + "joblib==9.9.9\n")
    monkeypatch.setattr(science, "PINS", pins)
    assert science.build(state) == (True, "") and len(runs) == 4                   # a changed pin: built again, whole
    assert not (state / "science" / "lib").exists() and sorted(p.name for p in state.iterdir()) == ["science"]


def test_a_failed_install_keeps_the_environment_there_and_says_uvs_own_last_line(tmp_path, monkeypatch):
    stand_in(tmp_path, monkeypatch)
    state = tmp_path / "state"
    state.mkdir()
    science.build(state)
    runs = stand_in(tmp_path, monkeypatch, fail="error: Failed to fetch: `https://pypi.org/simple/numpy/`")
    monkeypatch.setattr(science, "PINS", tmp_path / "science.txt")
    science.PINS.write_text("numpy==9.9.9\n")
    assert science.build(state) == (False, "error: Failed to fetch: `https://pypi.org/simple/numpy/`")
    assert len(runs) == 2 and sorted(p.name for p in state.iterdir()) == ["science"]   # the old one stays, the new one gone


def test_no_uv_on_the_path_tries_nothing(tmp_path, monkeypatch):
    runs = stand_in(tmp_path, monkeypatch)
    monkeypatch.setattr(science, "UV", str(tmp_path / "no-uv"))
    assert science.build(tmp_path) == (False, "") and runs == [] and science.reads(tmp_path) == []


def test_uv_off_the_daemons_path_is_found_where_its_own_installer_puts_it(tmp_path, monkeypatch):
    """A unit's PATH often names no ~/.local/bin, where uv's standalone installer puts it."""
    runs = stand_in(tmp_path, monkeypatch)
    monkeypatch.setattr(science, "UV", "uv")
    monkeypatch.setenv("PATH", str(Path(science.shutil.which("python3") or "/usr/bin/python3").parent))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / ".local").mkdir(parents=True)
    (tmp_path / "home" / ".local" / "bin").symlink_to(tmp_path / "bin")
    state = tmp_path / "state"
    state.mkdir()
    assert science.build(state) == (True, "") and runs[0][0] == str(tmp_path / "home" / ".local" / "bin" / "uv")


def test_a_person_rooms_shell_runs_the_data_science_python_and_its_wall_reopens_it_once_built(tmp_path, monkeypatch):
    """The wall a room hit: a person's room with a trusted shell, whose python3 had none of the libraries and whose sandbox
    refused the package index. Its process's PATH starts with the environment's bin, built or not (a shell finds it at its
    next command); its wall re-opens the environment read only once it is there, never before (a missing path fails the
    sandbox's start), and keeps it denied for writes."""
    home, private, state = layout(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", "/usr/local/bin:/usr/bin:/bin")
    y = Yerkd(private, state)
    spec = y.spec_for("family-room")
    tmp = str((state / "rooms" / "family-room" / "tmp").resolve())       # its own temp folder too (test_room_tmp.py)
    assert spec.env == {"PATH": f"{state / 'science' / 'bin'}:/usr/local/bin:/usr/bin:/bin", "TMPDIR": tmp, "CLAUDE_CODE_TMPDIR": tmp}
    assert [p for p in spec.settings["sandbox"]["filesystem"]["allowRead"] if "science" in p] == []
    (state / "science" / "bin").mkdir(parents=True)
    (state / "science" / science.STAMP).write_text("{}")
    fs = y.spec_for("family-room").settings["sandbox"]["filesystem"]
    env = (state / "science").resolve()
    assert str(env) in fs["allowRead"] and covered(env, fs["denyRead"]) and covered(env, fs["denyWrite"])
    assert y.spec_for("work-room").env["PATH"].startswith(f"{state / 'science' / 'bin'}:")      # an owner room's shell too
    assert y.spec_for("example-room").env == {}                                               # no shell: nothing to run it


def test_the_daemon_says_a_failed_build_in_the_machine_room_with_no_path_and_a_missing_uv_only_in_its_log(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    said: list[str] = []
    monkeypatch.setattr(y, "to_machine", said.append)
    monkeypatch.setattr(science, "build", lambda s: (False, f"error: failed to write to {s}/science.new/lib: No space left"))
    y.science_build()
    assert said == [f"{words.NOT_DONE} {words.SCIENCE_NOT_BUILT}\nerror: failed to write to lib: No space left"]
    monkeypatch.setattr(science, "build", lambda s: (False, ""))
    y.science_build()
    assert len(said) == 1


def test_a_first_build_closes_each_trusted_rooms_process_between_turns_so_its_wall_opens_it_and_a_rebuild_none(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    closed: list[tuple[str, str]] = []

    class Room:
        def __init__(self, name):
            self.name = name

        def respec(self, why):
            closed.append((self.name, why))
            return False
    y.rooms = {n: Room(n) for n in ("family-room", "work-room")}

    def build(s):
        (s / "science").mkdir(exist_ok=True)
        (s / "science" / science.STAMP).write_text("{}")
        return True, ""
    monkeypatch.setattr(science, "build", build)
    y.science_build()
    assert closed == [("family-room", "the rooms' data-science Python was built")]        # the owner room's wall needs no re-open
    y.science_build()
    assert len(closed) == 1                                                                 # there before: nothing closed


def test_build_false_in_yerkd_toml_starts_no_build(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch)
    plain = (private / "yerkd.toml").read_text()
    started: list[str] = []

    class Thread:
        def __init__(self, target, name, daemon):
            self.name = name

        def start(self):
            started.append(self.name)
    monkeypatch.setattr(daemon.threading, "Thread", Thread)
    (private / "yerkd.toml").write_text(plain + "\n[science]\nbuild = false\n")
    asyncio.run(Yerkd(private, state).science_start())
    assert started == []
    (private / "yerkd.toml").write_text(plain)
    asyncio.run(Yerkd(private, state).science_start())
    assert started == ["science"]


def test_a_python3_link_moved_to_another_interpreter_builds_it_again(tmp_path, monkeypatch):
    """A distro's python3 is a link, python3 -> python3.14: an upgrade moves it to python3.15 at the same path, whose python
    never reads the environment's lib/python3.14, so the stamp keys the file the link reaches and the version it says."""
    runs = stand_in(tmp_path, monkeypatch)
    py = tmp_path / "py"
    py.mkdir()
    for v in ("3.14.4", "3.15.0"):
        (py / f"python{v[:4]}").write_text(f"#!/bin/sh\necho {py / f'python{v[:4]}'}\necho {v}\n")
        (py / f"python{v[:4]}").chmod(0o755)
    (py / "python3").symlink_to("python3.14")
    monkeypatch.setenv("PATH", f"{py}:/usr/bin:/bin")
    state = tmp_path / "state"
    state.mkdir()
    assert science.build(state) == (True, "") and len(runs) == 2
    assert science.build(state) == (True, "") and len(runs) == 2                   # the same python3: nothing run
    (py / "python3").unlink()
    (py / "python3").symlink_to("python3.15")
    assert science.build(state) == (True, "") and len(runs) == 4                   # the link moved: built again
    assert runs[2][runs[2].index("--python") + 1] == str(py / "python3.15")       # over the file, not the link that moves


def booked(tmp_path: Path, line: str) -> list[str]:
    """What `line` prints as a script job's command, a line apiece: the run every script job's unit makes (jobrun.run_script)."""
    (folder := tmp_path / "run").mkdir(exist_ok=True)
    done = jobrun.run_script(SimpleNamespace(name="suite", room="work-room", tz="", deliver="", cap=1.0, payload=line), folder)
    assert done["exit"] == 0, done
    return str(done["output"]).splitlines()


def test_a_booked_scripts_python3_is_the_file_its_rooms_shell_finds_and_its_yerk_this_installs(tmp_path, monkeypatch):
    """The wall a room hit: its own checks, green as a line in its shell, were red as the same line in a script job. The job's
    PATH put the folder of Yerk's own interpreter first, a python3 with none of the libraries the shell's has, and the shell's
    PATH the rooms' environment. A script's PATH now starts where a shell room's does, so both find one file, and this install's
    bin stands next, the first that holds a `yerk`."""
    home, private, state = layout(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", "/usr/local/bin:/usr/bin:/bin")
    monkeypatch.setenv("YERK_STATE", str(state))
    (rooms := state / "science" / "bin").mkdir(parents=True)
    (rooms / "python3").write_text("#!/bin/sh\necho the one a room runs\n")
    (rooms / "python3").chmod(0o755)
    shell, own = Yerkd(private, state).spec_for("work-room").env["PATH"], str(Path(sys.executable).parent)
    found, said, path = booked(tmp_path, 'command -v python3; python3 -c "import a_library"; echo "$PATH"')
    assert found == shutil.which("python3", path=shell) == str(rooms / "python3") and said == "the one a room runs"
    assert path == science.path_for(state, f"{own}:/usr/local/bin:/usr/bin:/bin") and path.split(":")[:2] == [str(rooms), own]


def test_a_script_keeps_the_path_it_had_where_no_environment_is_built_and_where_no_state_folder_is_named(tmp_path, monkeypatch):
    """No environment there (`[science] build = false`, or no uv): its bin is named first all the same, as a shell room's PATH
    names it built or not, and holds nothing, so a script finds what it found before. A run told of no state folder gets no such
    entry, and the unit's PATH stays as it is written after this install's bin, an empty entry too."""
    home, private, state = layout(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", "/usr/local/bin:/usr/bin:/bin")
    monkeypatch.delenv("YERK_STATE", raising=False)
    own, before = str(Path(sys.executable).parent), booked(tmp_path, "command -v python3; command -v sh")
    monkeypatch.setenv("YERK_STATE", str(state))
    assert booked(tmp_path, "command -v python3; command -v sh") == before
    assert booked(tmp_path, 'echo "$PATH"') == [f"{state}/science/bin:{own}:/usr/local/bin:/usr/bin:/bin"]
    assert jobrun.path_for("", "/usr/bin::/bin") == f"{own}:/usr/bin::/bin" and jobrun.path_for("", "") == own
    assert jobrun.path_for("/s", "/usr/bin:/s/science/bin:/bin") == f"/s/science/bin:{own}:/usr/bin:/bin"       # first, and once
    assert jobrun.path_for(str(state), "").split(":")[0] == science.path_for(state, "") == str(science.folder(state) / "bin")
