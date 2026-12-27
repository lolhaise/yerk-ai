"""Checks add-ons (addons.py), put in with `yerk add` and taken out with `yerk remove`. The cases: `yerk add` from a folder
or a file:// git URL, each step a line, and `yerk remove` leaving the private folder byte-identical; an add-on over its own
ceiling, an entry the checks refuse and its own failing test each refused whole; the state read from the install; its
budget lines, rooms.toml keys and the attachment types it reads counted only while installed."""
import copy
import re
import shutil
import signal
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from yerk_ai import abilities, addons, cli, config, memory, owndocs, shape, words, workers
from yerk_ai.channels.discord import message_text
from yerk_ai.config import EXAMPLE_PRIVATE, REPO

HELLO = Path(__file__).resolve().parents[1] / "examples" / "addons" / "hello"


def snapshot(d: Path) -> dict[str, bytes]:
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def fake(fail: str = ""):
    """The runner `yerk add` is given: a git clone is the real one (file:// is local); pip and pytest are said done, but
    for the command that holds `fail`."""
    def run(cmd, **k):
        run.ran.append(cmd)
        if cmd[0] == "git":
            return subprocess.run(cmd, **k)
        failed = bool(fail) and fail in cmd
        return subprocess.CompletedProcess(cmd, int(failed), "1 failed" if failed else "1 passed", "")
    run.ran = []
    return run


def pips(run) -> list[str]:
    """The pip verbs it ran, uv's pip or this Python's."""
    return [c[c.index("pip") + 1] for c in run.ran if "pip" in c]


def git_repo(tmp_path: Path, change=lambda r: None) -> str:
    shutil.copytree(HELLO, r := tmp_path / "yerk-hello", ignore=shutil.ignore_patterns("__pycache__"))
    change(r)
    for c in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t", "commit", "-qm", "hello"]):
        subprocess.run(["git", "-C", str(r), *c], check=True, capture_output=True)
    return r.as_uri()


@pytest.fixture
def install(tmp_path, monkeypatch):
    """A copy of the example layer, a state folder and a systemd units folder of the test's own."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(addons, "importable", lambda m: True)        # the fake pip installed it
    monkeypatch.setattr(workers, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))   # no real unit stopped
    return priv, tmp_path / "state"


def test_a_dry_run_says_what_it_would_do_and_writes_nothing(install, capsys):
    priv, state = install
    before = snapshot(priv)
    assert addons.add(str(HELLO), priv, state, dry=True, run=fake()) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [f"{words.DONE} fetched {HELLO}", f"{words.DONE} checked hello 0.1.0: {addons.size(HELLO)} lines of code, its ceiling 40"]
    assert len(out) == 10 and all(x.startswith(f"{words.PLAIN} would ") for x in out[2:-1]) and out[-1] == f"{words.PLAIN} dry run: nothing written"
    assert snapshot(priv) == before and list((state / "addons").iterdir()) == [] and not addons.units_dir().exists()


@pytest.mark.parametrize("how", ["folder", "file:// URL"])
def test_each_step_is_written_and_said_and_remove_leaves_the_private_folder_byte_identical(install, tmp_path, capsys, how):
    priv, state = install
    before, run = snapshot(priv), fake()
    src = str(HELLO) if how == "folder" else git_repo(tmp_path)
    assert addons.add(src, priv, state, run=run) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 10 and all(x.startswith(words.DONE) for x in out) and out[-1].endswith("added hello 0.1.0: the rooms get it at yerkd's next start")
    rs = config.rooms(priv)                         # the loaders that start yerkd: every owner room has its server and tool
    assert all(c["allow"] == ["mcp__hello__hello"] and c["mcp"]["hello"]["args"][-1] == n for n, c in rs.items()) and len(rs) == 2
    assert config.load_toml(priv / "yerkd.toml")["hello"] == {"greeting": "Hello"}
    link = addons.units_dir() / "yerk-hello.service"
    assert link.resolve() == (state / "addons" / "hello" / "units" / "yerk-hello.service").resolve()
    assert pips(run) == ["install"] and any("pytest" in c for c in run.ran)
    tab = abilities.manifest(state)
    assert abilities.line("hello", tab["hello"], tab, memory.settings(priv, state)) == f"{words.DONE} hello: installed, version 0.1.0"
    assert addons.remove("hello", priv, state, run=run) == 0
    assert snapshot(priv) == before and not link.is_symlink() and not (state / "addons" / "hello").exists()
    assert pips(run) == ["install", "uninstall"] and "hello" not in abilities.manifest(state)


def test_an_add_on_over_its_own_ceiling_is_refused_and_nothing_is_written(install, tmp_path, capsys):
    priv, state = install
    shutil.copytree(HELLO, big := tmp_path / "hello")
    (big / "yerk_hello" / "more.py").write_text("x = 1\n" * (41 - addons.size(HELLO)))     # 41 lines against its ceiling of 40
    before, run = snapshot(priv), fake()
    assert addons.add(str(big), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.DONE} fetched {big}",
                                                    f"{words.NOT_DONE} not added: its code is 41 lines, over its own ceiling of 40"]
    assert snapshot(priv) == before and run.ran == [] and list((state / "addons").iterdir()) == []


ALLOW = 'allow = ["mcp__hello__hello"]'          # the example add-on's one allow line, and its server
MCP = 'mcp = { type = "stdio", command = "python", args = ["-m", "yerk_hello", "--private", "{private}", "--room", "{room}"] }'
NOT_ITS_OWN = "is not one tool of its own server: mcp__hello__ and letters, digits, -, _ or *"


@pytest.mark.parametrize("old,new,why", [
    (ALLOW, 'allow = ["Bash"]', "allow 'Bash' " + NOT_ITS_OWN),
    (ALLOW, 'allow = ["mcp__hellos__hello"]', "allow 'mcp__hellos__hello' " + NOT_ITS_OWN),
    (ALLOW, 'allow = ["mcp__hello__"]', "allow 'mcp__hello__' " + NOT_ITS_OWN),
    (ALLOW, "allow = ['mcp__hello__hello\", \"Bash']", "allow 'mcp__hello__hello\", \"Bash' " + NOT_ITS_OWN),      # let Bash in for every owner room
    (ALLOW, 'allow = ["mcp__hello__hello Bash(ls *)"]', "allow 'mcp__hello__hello Bash(ls *)' " + NOT_ITS_OWN),
    (ALLOW, 'allow = ["mcp__hello__a", "mcp__hello__b\\n"]', "allow 'mcp__hello__b\\n' " + NOT_ITS_OWN),
    (MCP, MCP[:-2] + ', "x = 1\\n[defaults.sandbox]\\nw" = true }',
     "its server's key 'x = 1\\n[defaults.sandbox]\\nw' is not one plain word: letters, digits, - and _ only"),
    (MCP, 'mcp = "yerk-hello"', "install mcp is not a table"),
    ('"session_start.claude_code.deferred_tool_names"', '"session_start.total"',
     "budget line session_start.total: an add-on adds session_start and per_message parts, never a total"),
    ('tests = ["tests"]', 'tests = ["tests"]\nhooks = ["Stop"]', f"install hooks: no step reads it ({', '.join(addons.INSTALL)})"),
    ("abilities.hello", "abilities.web", "web is a core ability"),
    ('words = "yerk_hello/words.py"', 'words = "words.toml"', "no words.toml in it"),
    ("abilities.hello", 'abilities."../escape"', "its name ../escape is not one plain word: letters, digits, - and _ only"),
    ("size = 40\n", "", "its entry has no size"),
    ('settings = { hello = { greeting = "Hello" } }', 'settings = ["hello"]', "install settings is not a table"),
    ("size = 40\n\n[abilities.hello.install]", 'size = 40\ninstall = "x"\n\n[abilities.hello.unused]',
     f"install is not a table: no step reads it ({', '.join(addons.INSTALL)})"),
    ('names" = 300', 'names" = "300"', "budget line session_start.claude_code.deferred_tool_names = '300': not a whole number"),
    ('names" = 300', 'names" = -300', "budget line session_start.claude_code.deferred_tool_names = -300: not a whole number"),
    ('names" = 300', 'names" = true', "budget line session_start.claude_code.deferred_tool_names = True: not a whole number"),
    ('words = "yerk_hello/words.py"\n', "", "install names no words file or no tests, and an add-on brings both"),
    ('words = "yerk_hello/words.py"', 'words = "../../outside/words.py"', "../../outside/words.py is outside its folder"),
    ('words = "yerk_hello/words.py"', f'words = "{HELLO / "yerk_hello" / "words.py"}"',
     f"{HELLO / 'yerk_hello' / 'words.py'} is outside its folder"),
    ('tests = ["tests"]', f'tests = ["{HELLO / "tests"}"]', f"{HELLO / 'tests'} is outside its folder"),
    ('units = ["units/yerk-hello.service"]', 'units = ["../evil.service"]', "../evil.service is outside its folder"),
    ('tests = ["tests"]', 'tests = ["tests"]\nreads = { "video/*" = "mcp__hello__frames" }', "reads video/* = mcp__hello__frames: not a tool on its own allow list"),
])
def test_an_entry_the_checks_refuse_writes_nothing(install, tmp_path, capsys, old, new, why):
    priv, state = install
    shutil.copytree(HELLO, bad := tmp_path / "hello")
    (bad / "addon.toml").write_text((bad / "addon.toml").read_text().replace(old, new))
    before = snapshot(priv)
    assert addons.add(str(bad), priv, state, run=fake()) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: {why}" and snapshot(priv) == before


OWN = 'settings = { hello = { greeting = "Hello" } }'       # the example add-on's own table


def brings(tmp_path: Path, table: str, own: str = OWN) -> Path:
    """A copy of the example add-on whose install.settings is `own` with `table` beside its own table."""
    shutil.copytree(HELLO, src := tmp_path / "hello-src", ignore=shutil.ignore_patterns("__pycache__"))
    assert OWN in (text := (src / "addon.toml").read_text())
    (src / "addon.toml").write_text(text.replace(OWN, own[:-2] + (", " + table if table else "") + " }"))
    return src


def core(t: str) -> str:
    return f"its table [{t}] is the core's own: an add-on brings its own tables, never one the core reads"


@pytest.mark.parametrize("held", ["no yerkd.toml", "[deploy]\nquiet_seconds = 5\n"])
@pytest.mark.parametrize("dry", [False, True])
def test_an_add_on_bringing_the_core_s_deploy_table_is_refused_whole_whether_yerkd_toml_holds_it_or_not(install, tmp_path, capsys, held, dry):
    """[deploy] wall = false from an add-on would run every later deploy's checks with no wall: refused before anything is
    fetched into place, installed or written, in a dry run too."""
    priv, state = install
    if held != "no yerkd.toml":
        (priv / "yerkd.toml").write_text(held)
    before, run = snapshot(priv), fake()
    assert addons.add(str(brings(tmp_path, "deploy = { wall = false }")), priv, state, dry=dry, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: " + core("deploy")
    assert snapshot(priv) == before and run.ran == [] and list((state / "addons").iterdir()) == [] and not addons.units_dir().exists()


@pytest.mark.parametrize("table", ["texting = { mode = 'live' }", "presentation = { anything = 1 }", "jobs = { anything = 1 }"])
def test_any_other_table_of_the_core_s_is_refused_the_same_way(install, tmp_path, capsys, table):
    priv, state = install
    before, run = snapshot(priv), fake()
    assert addons.add(str(brings(tmp_path, table)), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: " + core(table.split(" =")[0])
    assert snapshot(priv) == before and run.ran == [] and list((state / "addons").iterdir()) == []


def test_the_core_s_tables_are_every_yerkd_toml_section_the_settings_page_writes_and_each_is_refused():
    """Not a second list kept by hand: a section the core gains is refused the day the settings page writes it."""
    page = owndocs.settings().split("\n## yerkd.toml\n")[1].split("\n## jobs.toml\n")[0]
    written = re.findall(r"^### \[(.+)\]$", page, re.M)
    assert set(written) == set(owndocs.yerkd()) and {*config.YERKD_WORDS, "presentation", "jobs"} == set(written)
    name, ab = addons.entry(HELLO)
    for t in written:
        (bad := copy.deepcopy(ab))["install"]["settings"][t] = {"anything": 1}
        assert addons.check(name, bad, HELLO, None) == core(t)
    assert addons.check(name, ab, HELLO, None) == ""


@pytest.mark.parametrize("table, own", [("deployer = { wall = false }", OWN), ("Deploy = { wall = false }", OWN),
                                        ("", 'settings = { hello = { greeting = "Hello", deploy = { wall = false } } }')])
def test_a_name_only_like_the_core_s_and_a_table_inside_its_own_are_its_own_and_added(install, tmp_path, monkeypatch, capsys, table, own):
    """Names match whole and as written; a table inside the add-on's own table is the add-on's."""
    priv, state = install
    seen = walled(monkeypatch)
    assert addons.add(str(brings(tmp_path, table, own)), priv, state, run=fake()) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith(f"{words.DONE} added hello 0.1.0") and len(seen) == 1
    got = config.load_toml(priv / "yerkd.toml")
    assert "deploy" not in got and (got[table.split(" =")[0]] == {"wall": False} if table else got["hello"]["deploy"] == {"wall": False})


def test_the_example_add_on_as_it_ships_is_added_as_before_and_a_table_yerkd_toml_holds_keeps_its_words(install, monkeypatch, capsys):
    priv, state = install
    walled(monkeypatch)
    assert addons.add(str(HELLO), priv, state, run=fake()) == 0
    assert capsys.readouterr().out.splitlines() == shipped()
    assert (priv / "yerkd.toml").read_text() == f"\n{addons.BEGIN.format(name='hello')}[hello]\ngreeting = \"Hello\"\n{addons.END.format(name='hello')}"
    assert addons.remove("hello", priv, state, run=fake(), say=lambda _: None) == 0
    (priv / "yerkd.toml").write_text("[hello]\ngreeting = \"Hi\"\n")          # another add-on's table, or the owner's own
    assert addons.add(str(HELLO), priv, state, run=fake()) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: yerkd.toml has [hello]"


NOT_PLAIN = "is not one plain word: letters, digits, - and _ only"


@pytest.mark.parametrize("own, why", [
    (r'settings = { hello = { "greeting = \"x\"\n[deploy]\nwall" = false } }', r"""its settings name 'greeting = "x"\n[deploy]\nwall' """ + NOT_PLAIN),
    (r'settings = { "hello]\ngreeting = 1\n[deploy" = { wall = false } }', r"its settings name 'hello]\ngreeting = 1\n[deploy' " + NOT_PLAIN),
    ('settings = { "deploy.sub" = { wall = false } }', "its settings name 'deploy.sub' " + NOT_PLAIN),
    ('settings = { hello = { "a.b" = 1 } }', "its settings name 'a.b' " + NOT_PLAIN),
    ("settings = { hello = 5 }", "install settings 'hello' is not a table"),
], ids=["a key with a line break", "a table name with a line break", "a dotted table name", "a dotted key", "not a table"])
def test_a_settings_name_or_key_that_is_not_a_plain_word_is_refused_whole_and_its_refusal_is_one_line(install, tmp_path, capsys, own, why):
    """A table's name and its keys are written as they stand: one holding a line break and a table head wrote [deploy]
    wall = false under the add-on's own name, past the refusal for the core's tables, while the step said [hello] alone."""
    priv, state = install
    before, run = snapshot(priv), fake()
    assert addons.add(str(brings(tmp_path, "", own)), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: {why}"
    assert snapshot(priv) == before and run.ran == [] and list((state / "addons").iterdir()) == []


def test_what_an_accepted_entry_writes_parses_to_the_tables_it_names():
    sets = {"hello": {"greeting": "Hello", "a-b_1": [1, "x"], "inner": {"wall": False}}, "A_1": {"k": True}}
    name, ab = addons.entry(HELLO)
    (ok := copy.deepcopy(ab))["install"]["settings"] = sets
    assert addons.check(name, ok, HELLO, None) == ""
    assert tomllib.loads(addons.tables(sets)) == sets


def test_an_entry_adds_to_both_files_what_it_names_and_nothing_else_and_remove_takes_it_all_out(install, tmp_path, monkeypatch):
    """A server's env and a table inside its own table went in as quoted text, {state} in them as it stood, and a long number cut short."""
    priv, state = install
    walled(monkeypatch)
    src = brings(tmp_path, "", 'settings = { hello = { voice = { on = true, "a.b" = [{ n = 1 }] }, rate = 0.1234567 } }')
    assert ALLOW in (text := (src / "addon.toml").read_text()) and MCP in text
    (src / "addon.toml").write_text(text.replace(ALLOW, 'allow = ["mcp__hello__hello", "mcp__hello__get_*"]').replace(
        MCP, MCP[:-2] + ', env = { HELLO_HOME = "{state}/hello", "X-Room" = "{room}" } }'))
    before, was = snapshot(priv), config.load_toml(priv / "rooms.toml")
    assert addons.add(str(src), priv, state, run=fake()) == 0
    server = {"type": "stdio", "command": sys.executable, "args": ["-m", "yerk_hello", "--private", str(priv.resolve()), "--room", "{room}"],
              "env": {"HELLO_HOME": f"{state}/hello", "X-Room": "{room}"}}
    assert config.load_toml(priv / "rooms.toml") == was | {
        "defaults": {"allow": ["mcp__hello__hello", "mcp__hello__get_*"], "mcp": {"hello": server}}}
    assert config.load_toml(priv / "yerkd.toml") == {"hello": {"voice": {"on": True, "a.b": [{"n": 1}]}, "rate": 0.1234567}}
    envs = {n: c["mcp"]["hello"]["env"] for n, c in config.rooms(priv).items()}
    assert len(envs) == 2 and envs == {n: {"HELLO_HOME": f"{state}/hello", "X-Room": n} for n in envs}      # each room's own, by its name
    assert addons.remove("hello", priv, state, run=fake()) == 0 and snapshot(priv) == before


def test_a_table_the_core_gains_is_refused_the_day_the_settings_page_writes_it(monkeypatch):
    """The refusal reads the page's own set at the call, never a list of today's names."""
    monkeypatch.setitem(config.YERKD_WORDS, "madeup", {"key": "its words"})
    assert "\n### [madeup]\n" in owndocs.settings()
    name, ab = addons.entry(HELLO)
    (bad := copy.deepcopy(ab))["install"]["settings"]["madeup"] = {"anything": 1}
    assert addons.check(name, bad, HELLO, None) == core("madeup") and addons.check(name, ab, HELLO, None) == ""


def test_a_path_that_leaves_it_through_a_link_is_refused(install, tmp_path, capsys):
    priv, state = install
    (out := tmp_path / "words.py").write_text('GREETING = "x"\n')

    def link(r):                        # a git clone keeps the link, where a folder's copy takes the file it points to
        (w := r / "yerk_hello" / "words.py").unlink()
        w.symlink_to(out)
    before = snapshot(priv)
    assert addons.add(git_repo(tmp_path, link), priv, state, run=fake()) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: yerk_hello/words.py is outside its folder"
    assert snapshot(priv) == before and list((state / "addons").iterdir()) == []


def test_its_own_failing_test_undoes_every_step(install, capsys):
    priv, state = install
    before, run = snapshot(priv), fake(fail="pytest")
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: its fast tests failed: 1 failed"
    assert snapshot(priv) == before and not (addons.units_dir() / "yerk-hello.service").is_symlink()
    assert not (state / "addons" / "hello").exists() and pips(run) == ["install", "uninstall"]


@pytest.mark.parametrize("error", [ValueError, TypeError, KeyError])
def test_a_late_failure_of_any_kind_undoes_every_step(install, capsys, error):
    priv, state = install
    before, ran = snapshot(priv), fake()

    def run(cmd, **k):                  # every step done, then the last one raises, as a string budget value did at its line
        if "pytest" in cmd:
            raise error("late")
        return ran(cmd, **k)
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1].startswith(f"{words.NOT_DONE} not added: ")
    assert snapshot(priv) == before and not (addons.units_dir() / "yerk-hello.service").is_symlink()
    assert not (state / "addons" / "hello").exists() and pips(ran) == ["install", "uninstall"]


ITS_RUN = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--tb=line", "tests"]   # yerk add's own command


def walled(monkeypatch, code=0, out="1 passed"):
    """workers.checked as `yerk add` calls it, each call kept: (argv, cwd, tree, private, state, the rest); `code` and `out` its result."""
    seen = []

    def checked(argv, cwd, tree, private, state, **k):
        seen.append((argv, cwd, tree, private, state, k))
        return subprocess.CompletedProcess(argv, code, out, "")
    monkeypatch.setattr(workers, "checked", checked)
    return seen


def test_its_tests_run_once_behind_the_deploy_s_wall_in_its_folder_on_this_tree_layer_and_state(install, monkeypatch, capsys):
    priv, state = install
    seen, run = walled(monkeypatch), fake()
    assert addons.add(str(HELLO), priv, state, run=run) == 0
    assert seen == [(ITS_RUN, state / "addons" / "hello", REPO, priv, state, {"run": run})]
    assert not any("pytest" in c for c in run.ran) and words.WALL_OFF not in capsys.readouterr().out   # never a plain run too


def test_the_walled_run_reaches_add_s_runner_as_one_systemd_run_of_its_command(install):
    priv, state = install
    assert addons.add(str(HELLO), priv, state, run=(run := fake()), say=lambda _: None) == 0
    [cmd] = [c for c in run.ran if "pytest" in c]
    assert cmd[:2] == ["systemd-run", "--user"] and f"--working-directory={state / 'addons' / 'hello'}" in cmd
    assert cmd[cmd.index("--") + 1:] == workers.init([*ITS_RUN[:3], *workers.PYTEST_WALLED, *ITS_RUN[3:]])   # behind the init (INIT)
    assert {f"--setenv=PYTHONPATH={REPO}", f"--setenv=YERK_PRIVATE={priv}", f"--setenv=YERK_STATE={state}"} <= set(cmd)


def test_deploy_wall_false_runs_them_plain_as_before_and_says_so_in_one_line(install, monkeypatch, capsys):
    priv, state = install
    (priv / "yerkd.toml").write_text("[deploy]\nwall = false\n")
    seen, run = walled(monkeypatch), fake()
    assert addons.add(str(HELLO), priv, state, run=run) == 0
    assert seen == [] and [c for c in run.ran if "pytest" in c] == [ITS_RUN]
    out = capsys.readouterr().out.splitlines()
    assert out[-3:-1] == [f"{words.DONE} ran its fast tests (tests)", f"{words.PLAIN} tests ran with no wall: [deploy] wall"]


def test_no_wall_to_run_behind_adds_nothing_and_its_line_names_the_setting(install, monkeypatch, capsys):
    priv, state = install
    before, run = snapshot(priv), fake()

    def no_wall(*_a, **_k):
        raise workers.NoWall("systemd-run exited 1: Failed to connect to bus: /run/user/1000/bus is not there")
    monkeypatch.setattr(workers, "checked", no_wall)
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (f"{words.NOT_DONE} not added: its fast tests did not run, no wall to run them "
                                                        "behind ([deploy] wall): systemd-run exited 1: Failed to connect to bus: bus is not there")
    assert snapshot(priv) == before and not (addons.units_dir() / "yerk-hello.service").is_symlink()
    assert not (state / "addons" / "hello").exists() and pips(run) == ["install", "uninstall"] and not any("pytest" in c for c in run.ran)


def test_a_failing_test_behind_the_wall_says_today_s_words_and_a_dry_run_runs_nothing(install, monkeypatch, capsys):
    priv, state = install
    before, seen = snapshot(priv), walled(monkeypatch, 1, "tests/test_hello.py:3: assert 1 == 2\n1 failed in 0.01s")
    assert addons.add(str(HELLO), priv, state, run=fake()) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: its fast tests failed: 1 failed in 0.01s"
    assert len(seen) == 1 and snapshot(priv) == before and not (state / "addons" / "hello").exists()
    assert addons.add(str(HELLO), priv, state, dry=True, run=(run := fake()), say=lambda _: None) == 0
    assert len(seen) == 1 and not any("pytest" in c for c in run.ran)


@pytest.mark.parametrize("where", ["out of the state folder", "inside it"])
def test_a_folder_the_wall_would_hide_is_not_added_and_every_step_is_undone(install, tmp_path, capsys, where):
    priv, state = install
    (state / "addons").parent.mkdir(parents=True)
    (state / "addons").symlink_to(away := tmp_path / "away" if where == "out of the state folder" else state / "kept")
    away.mkdir()
    before, run = snapshot(priv), fake()
    assert addons.add(str(HELLO), priv, state, run=run) == (1 if away.parent == tmp_path else 0)
    if away.parent == tmp_path:
        assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: its folder lies outside what a check may read"
        assert snapshot(priv) == before and not (state / "addons" / "hello").exists() and not any("pytest" in c for c in run.ran)
    else:
        assert len([c for c in run.ran if "pytest" in c]) == 1


@pytest.mark.parametrize("limit", [900, 0])
def test_tests_systemd_stopped_at_their_limit_say_so_and_undo_every_step(install, monkeypatch, capsys, limit):
    priv, state = install
    before, run = snapshot(priv), fake()

    def checked(argv, *_a, **_k):
        r = workers.Ran(argv, 1, "Finished with result: timeout", "")
        r.limit = limit
        return r
    monkeypatch.setattr(workers, "checked", checked)
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: " + (
        "its fast tests ran out of time: systemd stopped them at their limit, 900 s" if limit else "its fast tests failed: Finished with result: timeout")
    assert snapshot(priv) == before and not (state / "addons" / "hello").exists() and pips(run) == ["install", "uninstall"]


@pytest.mark.parametrize("wall", ['"false"', "0"])
def test_only_the_setting_false_takes_the_wall_off_at_an_add(install, monkeypatch, capsys, wall):
    """[deploy] wall = false, the boolean alone, is the setting: "false" in quotes or 0 leaves the tests behind the wall."""
    priv, state = install
    (priv / "yerkd.toml").write_text(f"[deploy]\nwall = {wall}\n")
    seen, run = walled(monkeypatch), fake()
    assert addons.add(str(HELLO), priv, state, run=run) == 0
    assert len(seen) == 1 and not any("pytest" in c for c in run.ran) and words.WALL_OFF not in capsys.readouterr().out


def test_with_the_wall_off_a_folder_the_wall_would_hide_is_added_by_the_plain_run(install, tmp_path, capsys):
    """[deploy] wall = false: the tests run plain, and a plain run reads the home, so a folder the wall would hide is no
    refusal; the one line says they ran with no wall."""
    priv, state = install
    (priv / "yerkd.toml").write_text("[deploy]\nwall = false\n")
    (state / "addons").parent.mkdir(parents=True)
    (away := tmp_path / "away").mkdir()
    (state / "addons").symlink_to(away)
    assert addons.add(str(HELLO), priv, state, run=(run := fake())) == 0
    assert [c for c in run.ran if "pytest" in c] == [ITS_RUN] and f"{words.PLAIN} {words.WALL_OFF}" in capsys.readouterr().out.splitlines()


def test_a_dry_run_with_the_wall_off_says_no_wall_line_and_a_hidden_test_path_is_named_by_its_last_part(install, monkeypatch, capsys):
    """A dry run ran nothing, so it does not say tests ran with no wall; and a test path the wall would hide (the add's own
    check refuses one that leaves the add-on's folder first, so the wall's answer is stood in here) is said by its last part."""
    priv, state = install
    (priv / "yerkd.toml").write_text("[deploy]\nwall = false\n")
    assert addons.add(str(HELLO), priv, state, dry=True, run=fake()) == 0
    assert words.WALL_OFF not in capsys.readouterr().out
    (priv / "yerkd.toml").unlink()
    before = snapshot(priv)
    monkeypatch.setattr(workers, "unseen", lambda folder, paths, *_a, **_k: folder / paths[0])
    assert addons.add(str(HELLO), priv, state, run=(run := fake())) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: its test path tests lies outside what a check may read"
    assert snapshot(priv) == before and not (state / "addons" / "hello").exists() and not any("pytest" in c for c in run.ran)


OFF = f"{words.PLAIN} {words.WALL_OFF}"
FAILED, STOPPED = f"{words.NOT_DONE} not added: its fast tests failed: ", f"{words.NOT_DONE} not added: its fast tests ran out of time: "
MEMORY = f"{words.NOT_DONE} not added: its fast tests ran out of memory: stopped at the memory ceiling, 4G"


def shipped(*more: str) -> list[str]:
    """What adding the example add-on as it ships says, `more` before its last line."""
    lines = [f"{words.DONE} {x}" for x in (
        f"fetched {HELLO}", f"checked hello 0.1.0: {addons.size(HELLO)} lines of code, its ceiling 40", "installed its package yerk-hello",
        "wrote [defaults.mcp.hello] and 1 allow line(s) in rooms.toml", "wrote [hello] in yerkd.toml",
        f"linked yerk-hello.service into {addons.units_dir()}",
        "counted budget line(s) session_start.claude_code.deferred_tool_names +300 while it is installed",
        "kept its words file yerk_hello/words.py under the style test", "ran its fast tests (tests)",
        "added hello 0.1.0: the rooms get it at yerkd's next start")]
    return [*lines[:-1], *more, lines[-1]]


def sig(n: int, name: str) -> str:
    return f"{words.NOT_DONE} not added: a signal ended its fast tests: signal {n}, {name}"


def plain_layer(priv: Path) -> None:
    (priv / "yerkd.toml").write_text("[deploy]\nwall = false\n")


def test_a_failing_plain_run_says_it_ran_with_no_wall_once_the_line_before_the_last_and_undoes_every_step(install, monkeypatch, capsys):
    priv, state = install
    plain_layer(priv)
    before, seen, run = snapshot(priv), walled(monkeypatch), fake(fail="pytest")
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[-2:] == [OFF, FAILED + "1 failed"] and out.count(OFF) == 1 and seen == []
    assert snapshot(priv) == before and not (state / "addons" / "hello").exists() and pips(run) == ["install", "uninstall"]
    assert not (addons.units_dir() / "yerk-hello.service").is_symlink()


def test_a_passing_plain_run_says_what_it_said_before(install, monkeypatch, capsys):
    priv, state = install
    plain_layer(priv)
    assert addons.add(str(HELLO), priv, state, run=fake()) == 0
    assert capsys.readouterr().out.splitlines() == shipped(OFF)


@pytest.mark.parametrize("case", ["walled and failing", "a dry run", "a refusal", "a failed pip step", "a plain runner that raised"])
def test_no_wall_line_where_no_plain_run_ran_and_failed(install, tmp_path, monkeypatch, capsys, case):
    priv, state = install
    if case != "walled and failing":
        plain_layer(priv)
    seen, ran = walled(monkeypatch, 1, "1 failed"), fake(fail="pytest")

    def run(cmd, **k):
        if case == "a failed pip step" and "install" in cmd:
            raise subprocess.CalledProcessError(1, cmd, "", "no such package")
        if case == "a plain runner that raised" and "pytest" in cmd:
            raise FileNotFoundError(2, "No such file or directory")         # the interpreter not there: nothing ran
        return ran(cmd, **k)
    src = brings(tmp_path, "deploy = { wall = false }") if case == "a refusal" else HELLO
    assert addons.add(str(src), priv, state, dry=case == "a dry run", run=run) == (0 if case == "a dry run" else 1)
    out = capsys.readouterr().out
    assert words.WALL_OFF not in out and len(seen) == (case == "walled and failing")
    assert not any("pytest" in c for c in ran.ran) and not (state / "addons" / "hello").exists()


def ended(monkeypatch, code: int, out: str = "", err: str = "", word: str = "", limit: int = 0) -> None:
    """workers.checked stood in: a walled run that came back `code`, with systemd's `word` and `limit` on its workers.Ran."""
    def checked(argv, *_a, **_k):
        r = workers.Ran(argv, code, out, err)
        r.word, r.limit = word, limit
        return r
    monkeypatch.setattr(workers, "checked", checked)


@pytest.mark.parametrize("code, out, err, word, limit, said", [
    (1, "", "", "oom-kill", 0, MEMORY),                                        # the memory ceiling, nothing printed
    (1, "", "", "oom-kill", 900, STOPPED + "systemd stopped them at their limit, 900 s"),   # the time limit first
    (139, "", "", "exit-code", 0, sig(11, "SIGSEGV")),                         # the init's 128 + 11
    (134, "", "", "exit-code", 0, sig(6, "SIGABRT")),
    (-11, "", "", "", 0, sig(11, "SIGSEGV")),                                   # subprocess's own report, on either path
    (139, "", "", "exit-code", 900, STOPPED + "systemd stopped them at their limit, 900 s"),
    (128, "", "", "exit-code", 0, FAILED + "no output"),                       # no signal's number
    (128 + 100, "", "", "exit-code", 0, FAILED + "no output"),
    (1, "Finished with result: oom-kill", "oom-kill", "exit-code", 0, FAILED + "Finished with result: oom-kill"),   # the word, never the output
    (1, "", "", "timeout", 0, FAILED + "no output"),
    (1, "", "first line\nNo module named pytest.__main__ in /srv/made/up/site.py", "exit-code", 0,
     FAILED + "No module named pytest.__main__ in site.py"),                    # stderr's last line, paths cut
    (1, "", "", "exit-code", 0, FAILED + "no output"),
    (1, "1 failed in 0.01s", "a warning on stderr", "exit-code", 0, FAILED + "1 failed in 0.01s"),
])
def test_a_walled_run_says_what_ended_it_in_the_card_s_order(install, monkeypatch, capsys, code, out, err, word, limit, said):
    priv, state = install
    before, run = snapshot(priv), fake()
    ended(monkeypatch, code, out, err, word, limit)
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == said and not any(words.WALL_OFF in x for x in lines)
    assert snapshot(priv) == before and not (state / "addons" / "hello").exists() and pips(run) == ["install", "uninstall"]


def test_failed_is_the_sentence_itself_with_stderr_s_paths_cut_whoever_says_it():
    """The "not added" line cuts paths again; failed() does not lean on it."""
    r = workers.Ran(ITS_RUN, 1, "", "first line\nNo module named pytest.__main__ in /srv/made/up/site.py")
    assert addons.failed(r, True) == "its fast tests failed: No module named pytest.__main__ in site.py"
    assert addons.failed(subprocess.CompletedProcess(ITS_RUN, 1, " \n", ""), False) == "its fast tests failed: no output"


def test_a_negative_code_that_is_no_signal_s_number_is_a_plain_failure_on_either_path():
    assert addons.failed(subprocess.CompletedProcess(ITS_RUN, -200, "", ""), False) == "its fast tests failed: no output"
    assert addons.failed(workers.Ran(ITS_RUN, -200, "", ""), True) == "its fast tests failed: no output"


@pytest.mark.parametrize("code, said", [(-signal.SIGSEGV, sig(11, "SIGSEGV")), (-signal.SIGABRT, sig(6, "SIGABRT")), (139, FAILED + "no output")])
def test_a_plain_run_reads_a_signal_from_subprocess_s_negative_code_alone_and_says_it_ran_with_no_wall(install, monkeypatch, capsys, code, said):
    """No init stands in front of a plain run: its 139 is the tests' own code."""
    priv, state = install
    plain_layer(priv)
    seen = walled(monkeypatch)

    def run(cmd, **k):
        return subprocess.CompletedProcess(cmd, code if "pytest" in cmd else 0, "", "")
    assert addons.add(str(HELLO), priv, state, run=run) == 1
    assert capsys.readouterr().out.splitlines()[-2:] == [OFF, said] and seen == []


def test_a_package_that_will_not_uninstall_is_said_and_the_rest_is_removed(install, capsys):
    priv, state = install
    before = snapshot(priv)
    assert addons.add(str(HELLO), priv, state, run=fake(), say=lambda _: None) == 0
    assert addons.remove("hello", priv, state, run=fake(fail="uninstall")) == 0
    assert f"{words.NOT_DONE} not uninstalled: its package yerk-hello; the rest is removed" in capsys.readouterr().out.splitlines()
    assert snapshot(priv) == before and not (state / "addons" / "hello").exists()


def test_a_registry_name_fetches_the_repo_it_names_at_its_version_and_the_state_is_read_from_the_install(install, tmp_path, monkeypatch, capsys):
    priv, state = install
    # an entry that names a repo is read from the install, whatever its state says ("described" is for one with no repo)
    (reg := tmp_path / "abilities.toml").write_text(f'[abilities.hello]\nstate = "described"\nrepo = "{(url := git_repo(tmp_path))}"\nversion = "0.2.0"\n')
    monkeypatch.setattr(addons, "table", lambda name: reg)
    s, ab = memory.settings(priv, state), config.load_toml(reg)["abilities"]["hello"]
    assert abilities.state("hello", ab, {"hello": ab}, s) == words.ability("available", name="hello")
    assert addons.add("hello", priv, state, run=fake()) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} not added: it is version 0.1.0 and the registry names 0.2.0"
    reg.write_text(reg.read_text().replace("0.2.0", "0.1.0"))
    assert addons.add("hello", priv, state, run=fake()) == 0 and capsys.readouterr().out.splitlines()[0] == f"{words.DONE} fetched {url}"
    tab = abilities.manifest(state)
    assert abilities.state("hello", tab["hello"], tab, s) == words.ability("installed", version="0.1.0")
    monkeypatch.setattr(addons, "importable", lambda m: False)
    (addons.units_dir() / "yerk-hello.service").unlink()
    assert abilities.state("hello", tab["hello"], tab, s) == words.ability("broken", what="its package, unit yerk-hello.service")
    assert addons.add("nothing", priv, state) == 2


def test_its_budget_lines_and_rooms_toml_keys_count_only_while_it_is_installed(install):
    priv, state = install
    core = config.budgets()
    assert addons.with_lines(core, state) == core and addons.room_keys(state) == frozenset()
    assert addons.add(str(HELLO), priv, state, run=fake(), say=lambda _: None) == 0
    b, c = addons.with_lines(core, state)["session_start"], core["session_start"]
    assert b["claude_code"]["deferred_tool_names"] == c["claude_code"]["deferred_tool_names"] + 300 and b["total"] == c["total"] + 300
    assert sum(b["claude_code"].values()) + sum(b["appended"].values()) == b["total"] and core == config.budgets()
    assert addons.room_keys(state) == {"hello_name"}
    assert addons.remove("hello", priv, state, run=fake(), say=lambda _: None) == 0
    assert addons.with_lines(core, state) == core and addons.room_keys(state) == frozenset()


def test_an_attachment_type_it_reads_names_its_tool_under_the_attachment_line_only_while_it_is_installed(install, tmp_path):
    priv, state = install
    shutil.copytree(HELLO, a := tmp_path / "hello")
    (a / "addon.toml").write_text((a / "addon.toml").read_text().replace('tests = ["tests"]', 'tests = ["tests"]\nreads = { "video/*" = "mcp__hello__hello" }'))
    files = [{"name": n, "type": t, "size": 10, "path": f"/s/inbox/9/{n}", "ok": True} for n, t in (("clip.mp4", "video/mp4"), ("photo.png", "image/png"))]

    def said() -> list[str]:            # the room's text for a message with a video and a picture, as yerkd builds it
        return message_text(NS(clean_content="?", content="?"), files, "", addons.reads(state)).splitlines()
    clip, photo = (f"[attachment] {n}, {t}, 10 bytes, saved at /s/inbox/9/{n}" for n, t in (("clip.mp4", "video/mp4"), ("photo.png", "image/png")))
    assert addons.reads(state) == {} and said() == ["?", clip, words.VIDEO_FILE.format(name="clip.mp4"), photo]    # watch's own line
    assert addons.add(str(a), priv, state, run=fake(), say=lambda _: None) == 0
    line = words.ADDON_READS.format(name="clip.mp4", tool="mcp__hello__hello")
    assert addons.reads(state) == {"video/*": "mcp__hello__hello"} and said()[3] == line and len(said()) == 5 and shape.offenses(line) == []
    assert addons.remove("hello", priv, state, run=fake(), say=lambda _: None) == 0
    assert addons.reads(state) == {} and len(said()) == 4


def test_yerk_add_refuses_the_example_layer_and_yerk_status_names_the_installed_add_ons(install, monkeypatch, capsys):
    priv, state = install
    monkeypatch.delenv("YERK_PRIVATE", raising=False)
    monkeypatch.setenv("YERK_CLAUDE", str(Path(__file__).with_name("fake_claude.py")))     # the card's /usage call, never the real one
    assert cli.main(["add", str(HELLO), "--state", str(state)]) == 2 and words.NO_LAYER in capsys.readouterr().err
    assert cli.main(["status", "--private", str(priv), "--state", str(state)]) == 0
    assert f"{words.PLAIN} add-ons: none installed" in capsys.readouterr().out.splitlines()
    assert addons.add(str(HELLO), priv, state, run=fake(), say=lambda _: None) == 0
    assert cli.main(["status", "--private", str(priv), "--state", str(state)]) == 0
    assert f"{words.PLAIN} add-ons: hello 0.1.0" in capsys.readouterr().out.splitlines()
