"""Checks `yerk setup` (setup.py): the check's lines on a copy of the example layer, a secret never read; the web plug-in's
browser turned on (its steps in order from the plug-in's folder, the server and its four tools under [defaults]), on again,
off and dry runs leaving rooms.toml byte-equal; a server that runs the plug-in under another name; the fake example layer
refused; and the probe against a stand-in MCP server. Every subprocess but the probe's server is a stand-in; every id and
name is made up."""
import builtins
import io
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from yerk_ai import cli, config, setup, words
from yerk_ai.config import EXAMPLE_PRIVATE, REPO

STEP = "run `yerk setup on browser`"
TOOLS = ["mcp__web__web_fetch", "mcp__web__web_search", "mcp__web__web_image", "mcp__web__web_browser"]
PEOPLE_ROOM = '\n[rooms.her-room]\nchannel = "discord:22"\nprivacy = "family"\npeople = [31]\n'


def stand_in(engine: dict | None = None, node: str = "v22.13.0"):
    """The runner setup is given: node's version, the plug-in's engine answer, and every other command said done; each
    command kept with the folder it ran in."""
    def run(cmd, **k):
        run.ran.append((list(cmd), k.get("cwd")))
        if cmd[:2] == ["node", "--version"]:
            return subprocess.CompletedProcess(cmd, 0, node + "\n", "")
        if "--input-type=module" in cmd:
            return subprocess.CompletedProcess(cmd, 0, json.dumps(engine or {"engine": "chromium", "present": True}) + "\n", "")
        return subprocess.CompletedProcess(cmd, 0, "done\n", "")
    run.ran = []
    return run


def which(*have: str):
    return lambda name: f"/usr/bin/{name}" if name in have else None


@pytest.fixture
def layer(tmp_path, monkeypatch):
    """A copy of the example layer, 0700, its one account's config folder there, and a state folder of the test's own."""
    import shutil
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    priv.chmod(0o700)
    monkeypatch.setenv("YERK_CLAUDE", "claude")                      # the program the rooms run, looked up on the PATH
    (tmp_path / "claude-one").mkdir()
    (priv / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{tmp_path / "claude-one"}", order = 1 }}\n')
    return priv, tmp_path / "state"


@pytest.fixture
def bare(tmp_path, monkeypatch):
    """The plug-in's folder as a fresh clone has it: no node_modules."""
    (web := tmp_path / "web").mkdir()
    monkeypatch.setattr(setup, "WEB", web)
    monkeypatch.setattr(setup, "SERVER", web / "server.mjs")
    return web


def packages(web: Path) -> None:
    for p in setup.PACKAGES:
        (web / "node_modules" / p).mkdir(parents=True)
        (web / "node_modules" / p / "package.json").write_text("{}")


def test_check_on_a_fresh_copy_names_each_missing_part_with_its_step_and_the_three_named_lines_never_move_the_exit(layer, bare, monkeypatch, capsys):
    priv, state = layer
    monkeypatch.setattr(setup.shutil, "which", which("claude"))
    assert setup.check(priv, state, run=stand_in({"engine": "chromium", "present": False})) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[3:6] == [
        f"{words.NOT_DONE} the web plug-in's packages: missing, no @modelcontextprotocol/sdk in plugins/web/node_modules; {STEP}",
        f"{words.NOT_DONE} the browser's engine: missing, its engine, chromium, is not installed on this machine; {STEP}",
        f"{words.NOT_DONE} the browser in an owner room: missing, no owner room runs plugins/web/server.mjs with its web_browser allowed; {STEP}"]
    assert out[:3] == [f"{words.DONE} the private folder: ok", f"{words.DONE} Claude Code: ok (1 account(s))", f"{words.DONE} Node 22.13 or newer: ok (v22.13)"]
    assert out[6:] == [
        f"{words.NOTHING} Discord: no bot token file yet ([discord] token_file in yerkd.toml): make the bot as README.md, Install, says; Discord is the way in",
        f"{words.NOTHING} self-upgrades: no GitHub login (secrets/github.token): a filed need waits for `yerk needs build`",
        f"{words.NOTHING} bwrap: not on the PATH: TeX and page runs need it (sudo apt install bubblewrap)"]
    # the three named lines there: the exit stays 1
    (priv / "secrets").mkdir(exist_ok=True)
    (priv / "secrets" / "discord.token").write_text("x")
    (priv / "secrets" / "github.token").write_text("x")
    (priv / "yerkd.toml").write_text('[discord]\ntoken_file = "secrets/discord.token"\nowner = "7"\n')
    monkeypatch.setattr(setup.shutil, "which", which("claude", "bwrap"))
    assert setup.check(priv, state, run=stand_in({"engine": "chromium", "present": False})) == 1
    assert capsys.readouterr().out.splitlines()[6:] == [f"{words.DONE} Discord: the bot's token file is there",
                                                        f"{words.DONE} self-upgrades: a GitHub login is there (secrets/github.token): a filed need starts its builder",
                                                        f"{words.DONE} bwrap: on the PATH"]
    # the six ok and the three named lines not there: 0
    for f in ("discord.token", "github.token"):
        (priv / "secrets" / f).unlink()
    monkeypatch.setattr(setup.shutil, "which", which("claude"))
    packages(bare)
    assert setup.on(priv, state, run=stand_in()) == 0
    capsys.readouterr()
    assert setup.check(priv, state, run=stand_in()) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3:6] == [f"{words.DONE} the web plug-in's packages: ok", f"{words.DONE} the browser's engine: ok (chromium)",
                        f"{words.DONE} the browser in an owner room: ok (example-room, as web)"]
    assert all(x.startswith(words.NOTHING) for x in out[6:]) and len(out) == 9


def test_check_opens_no_secret_file_and_says_none(layer, bare, monkeypatch, capsys):
    priv, state = layer
    canary = "-".join(["canary", "4c1d", "never", "read"])
    (priv / "secrets").mkdir(exist_ok=True)
    for f in ("github.token", "discord.token"):
        (priv / "secrets" / f).write_text(canary + "\n")
    (priv / "yerkd.toml").write_text('[discord]\ntoken_file = "secrets/discord.token"\nowner = "7"\n')
    opened, real = [], builtins.open

    def spy(file, *a, **k):
        opened.append(file)
        return real(file, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(builtins, "open", spy)
        m.setattr(io, "open", spy)
        m.setattr(setup.shutil, "which", which("claude", "bwrap"))
        setup.check(priv, state, run=stand_in())
    out = capsys.readouterr().out
    files = [Path(f) for f in opened if isinstance(f, (str, Path))]
    assert canary not in out and "secrets/github.token" in out
    assert files and not [f for f in files if f.parent.name == "secrets"]
    assert not [f for f in files if f.is_file() and canary in f.read_text(errors="replace")]


def test_check_never_counts_a_room_with_people_as_the_browser_on_even_with_its_own_server_of_the_plugin(layer, monkeypatch, capsys):
    """A room with people whose own mcp table runs this checkout's server.mjs with its web_browser allowed is no owner room:
    the browser-on line stays missing and never names the room."""
    priv, state = layer
    with (priv / "rooms.toml").open("a") as f:
        f.write(PEOPLE_ROOM + 'allow = ["mcp__web__web_browser"]\n[rooms.her-room.mcp.web]\ntype = "stdio"\ncommand = "node"\n'
                f'args = ["{setup.SERVER}", "--private", "{priv}", "--state", "{state}", "--room", "{{room}}"]\n')
    rs = config.rooms(priv)
    assert setup.runs_plugin(rs["her-room"]["mcp"]["web"]) and "mcp__web__web_browser" in rs["her-room"]["allow"]
    monkeypatch.setattr(setup.shutil, "which", which("claude"))
    setup.check(priv, state, run=stand_in())
    out = capsys.readouterr().out.splitlines()
    assert out[5] == f"{words.NOT_DONE} the browser in an owner room: missing, no owner room runs plugins/web/server.mjs with its web_browser allowed; {STEP}"
    assert "her-room" not in "\n".join(out)


def test_on_runs_npm_then_the_installer_from_the_plugins_folder_and_writes_the_server_under_defaults(layer, tmp_path, monkeypatch, capsys):
    priv, state = layer
    monkeypatch.chdir(tmp_path)                                  # a state folder named relative to here: node runs in the plug-in's
    state = Path(state.name)
    with (priv / "rooms.toml").open("a") as f:
        f.write(PEOPLE_ROOM)
    run = stand_in()
    assert setup.on(priv, state, run=run) == 0
    web = [(c, cwd) for c, cwd in run.ran if cwd == setup.WEB]
    assert [c[:3] for c, _ in web] == [["npm", "ci", "--omit=dev"], ["node", str(REPO / "plugins" / "web" / "node_modules" / "playwright-core" / "cli.js"), "install"]]
    assert web[1][0][-2:] == ["--no-shell", "chromium"] and len(run.ran) == 3 and run.ran[0][0] == ["node", "--version"]
    text = (priv / "rooms.toml").read_text()
    assert "# add-on web: yerk add wrote these lines, yerk remove web takes them out\n[defaults.mcp.web]\n" in text
    base = config.load_toml(priv / "rooms.toml")["defaults"]
    assert base["allow"] == TOOLS
    assert base["mcp"]["web"] == {"type": "stdio", "command": "node", "timeout": 180000, "alwaysLoad": True,
                                  "args": [str(REPO / "plugins" / "web" / "server.mjs"), "--private", str(priv.resolve()), "--state", str(tmp_path / "state"), "--room", "{room}"]}
    rs = config.rooms(priv)
    assert rs["example-room"]["mcp"]["web"]["args"][-1] == "example-room" and rs["example-room"]["allow"] == TOOLS
    assert "mcp" not in rs["her-room"] and "allow" not in rs["her-room"]
    out = capsys.readouterr().out.splitlines()
    assert out == [f"{words.DONE} checked Node 22.13 or newer: v22.13", f"{words.DONE} installed the web plug-in's packages (npm ci --omit=dev in plugins/web)",
                   f"{words.DONE} installed playwright-core's own Chromium", f"{words.DONE} wrote [defaults.mcp.web] and 4 allow line(s) in rooms.toml",
                   f"{words.DONE} restart yerkd: the owner rooms get the browser at their next session; `yerk setup probe browser URL` tries it on a public page"]


def test_on_again_writes_nothing_off_puts_rooms_toml_back_byte_for_byte_and_a_dry_run_of_each_runs_and_writes_nothing(layer, capsys):
    priv, state = layer
    path = priv / "rooms.toml"
    before = path.read_bytes()
    dry = stand_in()
    assert setup.on(priv, state, dry=True, run=dry) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [f"{words.PLAIN} would check Node 22.13 or newer", f"{words.PLAIN} would install the web plug-in's packages (npm ci --omit=dev in plugins/web)",
                   f"{words.PLAIN} would install playwright-core's own Chromium",
                   f"{words.PLAIN} would write [defaults.mcp.web] and 4 allow line(s) in rooms.toml", f"{words.PLAIN} dry run: nothing written, nothing run"]
    assert path.read_bytes() == before and dry.ran == []
    assert setup.on(priv, state, run=stand_in()) == 0
    once = path.read_bytes()
    capsys.readouterr()
    assert setup.on(priv, state, run=stand_in()) == 0
    assert capsys.readouterr().out.splitlines()[-1] == \
        f"{words.DONE} the browser is on: rooms.toml's [defaults.mcp.web] runs it with web_browser allowed; nothing written"
    assert path.read_bytes() == once
    assert setup.off(priv, state, dry=True) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{words.PLAIN} would take [defaults.mcp.web] and its allow lines out of rooms.toml" and out[-1] == f"{words.PLAIN} dry run: nothing written, nothing run"
    assert path.read_bytes() == once
    assert setup.off(priv, state) == 0
    assert path.read_bytes() == before
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{words.DONE} took [defaults.mcp.web] and its allow lines out of rooms.toml"
    assert out[1] == f"{words.PLAIN} kept: the plug-in's packages in {setup.WEB / 'node_modules'} and playwright-core's Chromium in its own cache (~/.cache/ms-playwright)"
    assert setup.off(priv, state) == 0 and path.read_bytes() == before
    assert capsys.readouterr().out.splitlines() == [f"{words.PLAIN} the browser is off: rooms.toml holds no lines yerk setup wrote; nothing written"]


def test_off_takes_out_only_what_on_wrote_and_a_room_with_people_keeps_its_own_web_allow(layer):
    """A room with people that runs the plug-in itself under the name web, as abilities.toml's room-browser needs line tells
    it to, its own allow naming mcp__web__web_fetch first and sitting above the [defaults] that on appends. Off took each
    tool's first occurrence anywhere in rooms.toml, so the room lost its own; it now looks in [defaults]' own table only."""
    priv, state = layer
    own = ["mcp__web__web_fetch", "mcp__web__web_browser"]
    with (priv / "rooms.toml").open("a") as f:
        f.write(PEOPLE_ROOM + f'allow = {json.dumps(own)}\n[rooms.her-room.mcp.web]\ntype = "stdio"\ncommand = "node"\n'
                f'args = ["{setup.SERVER}", "--private", "{priv}", "--state", "{state}", "--room", "{{room}}"]\n')
    path = priv / "rooms.toml"
    before = path.read_bytes()
    assert config.rooms(priv)["her-room"]["allow"] == own
    assert setup.on(priv, state, run=stand_in()) == 0
    assert config.rooms(priv)["her-room"]["allow"] == own and config.rooms(priv)["example-room"]["allow"][:4] == TOOLS
    assert setup.off(priv, state) == 0
    assert config.rooms(priv)["her-room"]["allow"] == own and path.read_bytes() == before


LADDER = """
[defaults]
allow = ["mcp__web-ladder__web_fetch", "mcp__web-ladder__web_search", "mcp__web-ladder__web_image"{browser}]
[defaults.mcp.web-ladder]
type = "stdio"
command = "node"
args = ["{server}", "--private", "{priv}", "--state", "{state}", "--room", "{{room}}"]
timeout = 180000
alwaysLoad = true
"""


@pytest.mark.parametrize("browser", [True, False])
def test_a_server_of_defaults_that_runs_the_plugin_under_another_name_is_on_and_gets_only_its_missing_allow_lines(layer, monkeypatch, capsys, browser):
    """The allow line on adds for a server of another name was written bare and off wrote nothing, so the browser stayed
    allowed after off. It now sits inside the marker on gives its own block, and off takes out exactly it: rooms.toml
    comes back byte for byte. A server whose browser was already allowed gets nothing from on, and off leaves it."""
    priv, state = layer
    path = priv / "rooms.toml"
    with path.open("a") as f:
        f.write(LADDER.format(browser=', "mcp__web-ladder__web_browser"' if browser else "", server=REPO / "plugins" / "web" / "server.mjs", priv=priv, state=state))
    before = path.read_text()
    monkeypatch.setattr(setup.shutil, "which", which("claude"))
    setup.check(priv, state, run=stand_in())
    said = capsys.readouterr().out.splitlines()[5]
    assert said == (f"{words.DONE} the browser in an owner room: ok (example-room, as web-ladder)" if browser else
                    f"{words.NOT_DONE} the browser in an owner room: missing, no owner room runs plugins/web/server.mjs with its web_browser allowed; {STEP}")
    assert setup.on(priv, state, run=stand_in()) == 0
    after = path.read_text()
    marked = ('\n# add-on web: yerk add wrote these lines, yerk remove web takes them out\n"mcp__web-ladder__web_browser",\n'
              "# add-on web: end\n")
    assert "[defaults.mcp.web]" not in after
    assert after == (before if browser else before.replace('allow = ["', 'allow = [' + marked + '"', 1))
    assert sorted(config.rooms(priv)["example-room"]["allow"]) == sorted(setup.allow("web-ladder"))       # the marked list reads as TOML
    if not browser:
        assert capsys.readouterr().out.splitlines()[-2] == f"{words.DONE} wrote 1 allow line(s) for [defaults.mcp.web-ladder] in rooms.toml"
        assert setup.off(priv, state, dry=True) == 0 and path.read_text() == after
        assert capsys.readouterr().out.splitlines()[0] == f"{words.PLAIN} would take 1 allow line(s) for [defaults.mcp.web-ladder] out of rooms.toml"
        assert setup.off(priv, state) == 0 and path.read_text() == before
        assert capsys.readouterr().out.splitlines()[0] == f"{words.DONE} took 1 allow line(s) for [defaults.mcp.web-ladder] out of rooms.toml"
    capsys.readouterr()
    assert setup.off(priv, state) == 0 and path.read_text() == before
    assert capsys.readouterr().out.splitlines() == [
        f"{words.PLAIN} rooms.toml's [defaults.mcp.web-ladder] runs the plug-in and yerk setup did not write it: its lines stay; nothing written"]


def test_on_then_off_from_the_example_layer_s_own_defaults_puts_rooms_toml_back_byte_for_byte(layer, capsys):
    """rooms.toml.example's [defaults], the layer a stranger starts from: its web-ladder runs the plug-in without web_browser
    in allow. On adds that one line inside its marker; off takes exactly it out again."""
    priv, state = layer
    rows = [x.removeprefix("# ") for x in (REPO / "rooms.toml.example").read_text().splitlines()]
    at = rows.index("[defaults]")
    text = "\n".join(rows[at:rows.index("", at)]) + "\n"
    args = tomllib.loads(text)["defaults"]["mcp"]["web-ladder"]["args"]
    for was, now in ((args[0], setup.SERVER), (args[2], priv), (args[4], state)):
        text = text.replace(was, str(now))
    path = priv / "rooms.toml"
    with path.open("a") as f:
        f.write("\n" + text)
    before = path.read_bytes()
    assert setup.serving(path.read_text()) == "web-ladder" and "mcp__web-ladder__web_browser" not in config.rooms(priv)["example-room"]["allow"]
    assert setup.on(priv, state, run=stand_in()) == 0
    assert "mcp__web-ladder__web_browser" in config.rooms(priv)["example-room"]["allow"] and path.read_bytes() != before
    assert setup.off(priv, state) == 0 and path.read_bytes() == before
    assert capsys.readouterr().out.splitlines()[-3] == f"{words.DONE} took 1 allow line(s) for [defaults.mcp.web-ladder] out of rooms.toml"


def test_a_failed_step_names_the_installer_s_own_error_line_never_a_stack_frame(layer, capsys):
    """playwright-core's installer, its download refused, ends its output on the stack frames below its own Error: line,
    and the step's line gave the last frame as its reason. It now gives the last line that starts with Error:."""
    priv, state = layer
    path = priv / "rooms.toml"
    before = path.read_bytes()
    said = ("Downloading Chromium\nError: getaddrinfo EAI_AGAIN cdn.example.org\n"
            "    at GetAddrInfoReqWrap.onlookupall [as oncomplete] (node:internal/dns/promises:102:17)\n"
            "    at ChildProcess._handle.onexit (node:internal/child_process:295:12)\n")
    ok = stand_in()

    def run(cmd, **k):
        if cmd[-1] == "chromium":                                   # playwright-core's installer
            run.ran.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, said, "")
        return ok(cmd, **k)
    run.ran = []
    assert setup.on(priv, state, run=run) == 1 and len(run.ran) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{words.NOT_DONE} the browser is not on: chromium failed: Error: getaddrinfo EAI_AGAIN cdn.example.org"
    assert path.read_bytes() == before


def test_on_and_off_on_the_fake_example_layer_are_refused_and_write_nothing(tmp_path, capsys):
    before = (EXAMPLE_PRIVATE / "rooms.toml").read_bytes()
    run = stand_in()
    assert setup.on(EXAMPLE_PRIVATE, tmp_path / "state", run=run) == 2 and run.ran == []
    assert setup.off(EXAMPLE_PRIVATE, tmp_path / "state") == 2
    assert cli.main(["setup", "on", "browser", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path / "state"), "--dry-run"]) == 2
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} {words.NO_LAYER}"] * 3
    assert cli.main(["setup", "probe", "browser", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path / "state")]) == 2
    assert capsys.readouterr().err.splitlines() == [f"{words.NOT_DONE} yerk setup takes check, on browser, off browser or probe browser URL "
                                                    "(a public http or https page: web_browser opens no other)"]
    assert (EXAMPLE_PRIVATE / "rooms.toml").read_bytes() == before


SERVER = r'''
import json, os, sys
args = sys.argv[1:]
state, room, refuse = args[args.index("--state") + 1], args[args.index("--room") + 1], "--refuse" in args
os.makedirs(os.path.join(state, "rooms", room, "work", "browser", "profile"), exist_ok=True)
READ = ("web_browser read tab 4\n<<<EXTERNAL_UNTRUSTED_CONTENT id=\"ab\">>>\nSource: Web Browser\n---\naddress: https://jobs.example.org/\n"
        "title: A job form\n\nApply for the role\n<<<END_EXTERNAL_UNTRUSTED_CONTENT id=\"ab\">>>")
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        r = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "stand-in", "version": "1"}}
    else:
        a = m["params"]["arguments"]
        text = {"open": f"web_browser opened {a.get('url')} in tab 4", "read": READ, "close": "tab 4 closed"}[a["action"]]
        refused = refuse and a["action"] == "open"
        r = {"content": [{"type": "text", "text": "the room's browser is not installed on this machine" if refused else text}], "isError": refused}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


@pytest.mark.parametrize("refuse", [False, True])
def test_the_probe_opens_reads_and_closes_a_page_through_the_server_and_removes_its_room(tmp_path, capsys, refuse):
    (script := tmp_path / "server.py").write_text(SERVER)
    state = tmp_path / "state"
    argv = [sys.executable, str(script), "--state", str(state), "--room", setup.PROBE_ROOM, *(["--refuse"] if refuse else [])]
    code = setup.probe(tmp_path / "private", state, "https://jobs.example.org/", argv=argv)
    out = capsys.readouterr().out.splitlines()
    if refuse:
        assert code == 1 and out == [f"{words.NOT_DONE} the browser did not open https://jobs.example.org/: the room's browser is not installed on this machine"]
    else:
        assert code == 0 and out == [f'{words.DONE} the browser opened https://jobs.example.org/: "A job form", 18 characters']
    assert (state / "rooms").is_dir() and not (state / "rooms" / setup.PROBE_ROOM).exists()
