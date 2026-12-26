"""Checks `yerk setup` (setup.py): the check's lines on a copy of the example layer, a secret never read; the web plug-in's
browser turned on (its steps in order from the plug-in's folder, the server and its four tools under [defaults]), on again,
off and dry runs leaving rooms.toml byte-equal; a server that runs the plug-in under another name; the fake example layer
refused; and the probe against a stand-in MCP server. Every subprocess but the probe's server is a stand-in; every id and
name is made up."""
import builtins
import io
import json
import shutil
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
    web = [(c, cwd) for c, cwd in run.ran if cwd == setup.WEB and "--input-type=module" not in c]     # the engine's ask: D6's skip
    assert [c[:3] for c, _ in web] == [["npm", "ci", "--omit=dev"], ["node", str(REPO / "plugins" / "web" / "node_modules" / "playwright-core" / "cli.js"), "install"]]
    assert web[1][0][-2:] == ["--no-shell", "chromium"] and len(run.ran) == 4 and run.ran[0][0] == ["node", "--version"]
    assert "--input-type=module" in run.ran[2][0]                 # after npm, before the installer: chromium, so it runs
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
    assert setup.switch("browser", True, EXAMPLE_PRIVATE, tmp_path / "state", run=run) == 2 and run.ran == []
    assert setup.switch("browser", False, EXAMPLE_PRIVATE, tmp_path / "state") == 2
    assert cli.main(["setup", "on", "browser", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path / "state"), "--dry-run"]) == 2
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} {words.NO_LAYER}"] * 3
    assert cli.main(["setup", "probe", "browser", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path / "state")]) == 2
    assert capsys.readouterr().err.splitlines() == [f"{words.NOT_DONE} yerk setup takes check, own-browser, on browser, off browser or probe browser URL "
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


# `yerk setup list`, `on NAME`, `off NAME` and the restart (abilities.toml's [menu.*]): every key, password and address
# below is a made-up canary; every subprocess a stand-in
KEY, PASSWORD = "not-a-real-key", "canary-" + "pw-q7z"
ADDRESS = "@".join(["someone", "example.org"])
MARK = "# yerk setup {name}: yerk setup on {name} wrote these lines, yerk setup off {name} takes them out\n"
END = "# yerk setup {name}: end\n"


def found(*have: str):
    """shutil.which as abilities.absent calls it, on the daemon's PATH: the programs `have` there."""
    return lambda name, path=None: f"/usr/bin/{name}" if name in have else None


def typed(monkeypatch, *lines: str) -> None:
    """What the person types: one line of stdin each, as a pipe gives it (no terminal, so no getpass)."""
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(f"{x}\n" for x in lines)))


def ladder(priv: Path, state: Path, browser: bool = True) -> None:
    """The browser on as the example's own [defaults] writes it: the plug-in's server named web-ladder."""
    with (priv / "rooms.toml").open("a") as f:
        f.write(LADDER.format(browser=', "mcp__web-ladder__web_browser"' if browser else "", server=setup.SERVER, priv=priv, state=state))


class Quiet:
    """The restart's stand-ins: yerkd running as a unit found from its pid, the waiting run started by systemd-run."""
    def __init__(self, monkeypatch, unit: str = "yerkd-standin", alive: bool = True):
        self.started, self.restarts, self.waiting = [], [], False
        monkeypatch.setattr(setup.status, "alive", lambda state: alive)
        monkeypatch.setattr(setup.deploy, "unit_of", lambda state, *a, **k: unit)
        monkeypatch.setattr(setup, "begin", self.begin)
        q = self

        class Systemd:
            def __init__(self, name):
                self.unit = name

            def active(self):
                return q.waiting and self.unit == setup.UNIT

            def restart(self):
                q.restarts.append(self.unit)
                return True
        monkeypatch.setattr(setup.deploy, "Systemd", Systemd)

    def begin(self, argv):
        self.started.append(argv)
        self.waiting = True
        return subprocess.CompletedProcess(argv, 0, "", "")


def lines(capsys) -> list[str]:
    return capsys.readouterr().out.splitlines()


def test_list_says_each_entry_state_first_browser_off_then_on_research_naming_its_key_and_browser(layer, bare, monkeypatch, capsys):
    priv, state = layer
    monkeypatch.setattr(setup.shutil, "which", found("claude", "node", "bwrap"))
    assert setup.listing(priv, state) == 0
    out = lines(capsys)
    assert len(out) == 14 and out[-1] == ("yerk setup on NAME or off NAME turns one on or off; /setup in Discord shows the same, "
                                          "a button each")
    assert out[0] == f"{words.NOTHING} browser: off. Pages, search and pictures from the web, and a browser that opens, reads and fills pages"
    assert out[1] == (f"{words.NOTHING} research: off, needs browser on; on asks an Exa key. Research with its sources, and a page "
                      "watched until it says yes")
    assert out[3] == (f"{words.DONE} desktop-browser: no switch: set up by hand in the private folder. Your own Chrome, signed in, "
                      "for logins, site accounts and buying")
    assert out[9] == f"{words.NOTHING} motion: off. What moves in a video, its picture and sound read together by Gemini, in your own rooms"
    assert out[12] == (f"{words.WORKING} self-upgrades: no switch: a later build turns it on. Builds its own upgrades from what you "
                       "ask for, each merged after a check")
    assert out[6] == (f"{words.NOTHING} mail-codes: off; on asks a Gmail address made for the codes alone and an app password for "
                      "it, made in that Google account. The codes sites mail a room's person, read from a mailbox of their own, "
                      "never their inbox")
    assert [x.split(":")[0].split(" ")[1] for x in out[:-1]] == ["browser", "research", "live-page", "desktop-browser", "email", "mail-watch",
                                                                 "mail-codes", "texting", "openai", "motion", "voice-notes", "documents", "self-upgrades"]
    packages(bare)
    assert setup.on(priv, state, run=stand_in()) == 0
    capsys.readouterr()
    assert cli.main(["setup", "list", "--private", str(priv), "--state", str(state)]) == 0
    out = lines(capsys)
    assert out[:2] == [f"{words.DONE} browser: on. Pages, search and pictures from the web, and a browser that opens, reads and fills pages",
                       f"{words.NOTHING} research: off; on asks an Exa key. Research with its sources, and a page watched until it says yes"]


@pytest.mark.parametrize("server", ["web", "web-ladder"])
def test_on_research_is_refused_with_the_browser_off_and_then_writes_its_two_tools_between_its_markers_and_its_key_0600(layer, bare, monkeypatch, capsys, server):
    priv, state = layer
    path, key = priv / "rooms.toml", priv / "secrets" / "exa.key"
    quiet = Quiet(monkeypatch)
    typed(monkeypatch, KEY)
    before = path.read_bytes()
    assert setup.switch("research", True, priv, state, restart=False) == 2
    assert lines(capsys) == [f"{words.NOT_DONE} research needs browser on first: yerk setup on browser; nothing written"]
    assert path.read_bytes() == before and not key.exists() and not (state / "setup.json").exists()
    if server == "web":
        packages(bare)
        assert setup.on(priv, state, run=stand_in()) == 0
    else:
        ladder(priv, state)
    capsys.readouterr()
    was = path.read_text()
    assert setup.switch("research", True, priv, state, restart=False) == 0
    assert lines(capsys) == [f"{words.DONE} read an Exa key (one line of stdin), never an argument",
                             f"{words.DONE} wrote secrets/exa.key, 0600",
                             f"{words.DONE} wrote 2 allow line(s) for [defaults.mcp.{server}] in rooms.toml",
                             f"{words.DONE} research is on",
                             f"{words.DONE} restart yerkd: the owner rooms have research on from their next session"]
    block = MARK.format(name="research") + f'"mcp__{server}__web_research",\n"mcp__{server}__web_research_result",\n' + END.format(name="research")
    assert path.read_text() == was.replace("allow = [", "allow = [\n" + block, 1)
    assert {f"mcp__{server}__web_research", f"mcp__{server}__web_research_result"} <= set(config.rooms(priv)["example-room"]["allow"])
    assert key.read_text() == KEY + "\n" and (key.stat().st_mode & 0o777) == 0o600
    kept = (state / "setup.json").read_text()
    assert json.loads(kept) == {"research": {"files": ["secrets/exa.key"]}} and KEY not in kept
    assert (state / "setup.json").stat().st_mode & 0o777 == 0o600
    assert quiet.started == []
    assert setup.switch("research", True, priv, state, restart=False) == 0          # a second on writes nothing
    assert lines(capsys) == [f"{words.DONE} research is on: nothing written"]


def test_off_research_puts_rooms_toml_back_byte_for_byte_and_its_key_in_the_trash_and_a_key_there_before_on_stays(layer, monkeypatch, capsys):
    priv, state = layer
    path, key = priv / "rooms.toml", priv / "secrets" / "exa.key"
    ladder(priv, state)
    before = path.read_bytes()
    typed(monkeypatch, KEY)
    assert setup.switch("research", True, priv, state, restart=False) == 0
    capsys.readouterr()
    assert cli.main(["setup", "off", "research", "--no-restart", "--private", str(priv), "--state", str(state)]) == 0
    assert lines(capsys) == [f"{words.DONE} took 2 allow line(s) of research out of rooms.toml",
                             f"{words.DONE} moved secrets/exa.key to the trash",
                             f"{words.DONE} research is off",
                             f"{words.DONE} restart yerkd: the owner rooms have research off from their next session"]
    assert path.read_bytes() == before and not key.exists() and not (state / "setup.json").exists()
    assert [p.read_text() for p in (state / "trash").rglob("exa.key")] == [KEY + "\n"]
    # a key there before on: on asks nothing and records nothing; off leaves it
    key.write_text("an-older-canary\n")
    typed(monkeypatch)
    assert setup.switch("research", True, priv, state, restart=False) == 0
    assert lines(capsys)[0] == f"{words.DONE} wrote 2 allow line(s) for [defaults.mcp.web-ladder] in rooms.toml"
    assert not (state / "setup.json").exists()
    assert setup.switch("research", False, priv, state, restart=False) == 0
    assert path.read_bytes() == before and key.read_text() == "an-older-canary\n"
    assert setup.switch("research", False, priv, state, restart=False) == 0
    assert lines(capsys)[-1] == f"{words.PLAIN} research is off: no lines yerk setup wrote; nothing written"


@pytest.mark.parametrize("had", [False, True])
def test_email_asks_the_address_and_the_password_writes_gmail_between_its_markers_and_off_puts_yerkd_toml_back(layer, monkeypatch, capsys, caplog, had):
    import logging
    caplog.set_level(logging.DEBUG)
    priv, state = layer
    y, pw = priv / "yerkd.toml", priv / "secrets" / "gmail.password"
    if had:
        y.write_text('[presentation]\nstyle = "plain"\n')
        y.chmod(0o640)
    before = y.read_bytes() if had else None
    typed(monkeypatch, ADDRESS, PASSWORD)
    assert setup.switch("email", True, priv, state, restart=False) == 0
    out = lines(capsys)
    assert out == [f"{words.DONE} read your Gmail address (one line of stdin), never an argument",
                   f"{words.DONE} read an app password for it, made in your Google account (one line of stdin), never an argument",
                   f"{words.DONE} wrote secrets/gmail.password, 0600",
                   f"{words.DONE} wrote [gmail] in yerkd.toml",
                   f"{words.DONE} email is on",
                   f"{words.DONE} restart yerkd: the owner rooms have email on from their next session"]
    block = MARK.format(name="email") + f'[gmail]\nuser = "{ADDRESS}"\npassword_file = "secrets/gmail.password"\n' + END.format(name="email")
    assert y.read_text() == (before.decode() if had else "") + "\n" + block
    assert (y.stat().st_mode & 0o777) == (0o640 if had else 0o600) and (pw.stat().st_mode & 0o777) == 0o600
    assert pw.read_text() == PASSWORD + "\n"
    holding = [p for root in (priv, state) for p in root.rglob("*") if p.is_file() and PASSWORD.encode() in p.read_bytes()]
    assert holding == [pw]
    assert PASSWORD not in "\n".join(out) and PASSWORD not in caplog.text
    assert setup.switch("email", False, priv, state, restart=False) == 0
    out = lines(capsys)
    assert out[:3] == [f"{words.DONE} took [gmail] out of yerkd.toml", f"{words.DONE} moved secrets/gmail.password to the trash",
                       f"{words.DONE} email is off"]
    assert (y.read_bytes() == before) if had else not y.exists()
    assert not pw.exists() and [p.read_text() for p in (state / "trash").rglob("gmail.password")] == [PASSWORD + "\n"]
    assert PASSWORD not in "\n".join(out) and PASSWORD not in caplog.text


def test_mail_watch_is_refused_with_email_off_and_on_writes_its_job_between_its_markers_and_syncs(layer, monkeypatch, capsys, tmp_path):
    priv, state = layer
    jobs, synced = priv / "jobs.toml", []
    (tmp_path / "zoneinfo" / "Pacific").mkdir(parents=True)
    (tmp_path / "localtime").symlink_to(tmp_path / "zoneinfo" / "Pacific" / "Auckland")
    monkeypatch.setattr(setup, "LOCALTIME", tmp_path / "localtime")
    before = jobs.read_bytes()

    def sync(p, s):
        synced.append((p, s))
    assert setup.switch("mail-watch", True, priv, state, restart=False, sync=sync) == 2
    assert lines(capsys) == [f"{words.NOT_DONE} mail-watch needs email on first: yerk setup on email; nothing written"]
    typed(monkeypatch, ADDRESS, PASSWORD)
    assert setup.switch("email", True, priv, state, restart=False) == 0
    capsys.readouterr()
    assert setup.switch("mail-watch", True, priv, state, restart=False, sync=sync) == 0
    assert lines(capsys) == [f"{words.DONE} wrote [jobs.mail-watch] in jobs.toml, for example-room in Pacific/Auckland",
                             f"{words.DONE} synced the jobs' timers (yerk jobs sync)",
                             f"{words.DONE} mail-watch is on",
                             f"{words.PLAIN} mail-watch: nothing to restart; a key is read at its next call, a job runs as synced"]
    job = ('[jobs.mail-watch]\nkind = "script"\nschedule = "*-*-* *:00/15:00"\ntz = "Pacific/Auckland"\nroom = "example-room"\ncap = 5\n'
           'deliver = "tell"\ncommand = "yerk mail-watch --room example-room"\n')
    assert jobs.read_text() == before.decode() + "\n" + MARK.format(name="mail-watch") + job + END.format(name="mail-watch")
    assert synced == [(priv, state)]
    assert setup.state("mail-watch", setup.menu()["mail-watch"], priv, state).kind == "on"
    assert setup.switch("mail-watch", False, priv, state, restart=False, sync=sync) == 0
    assert lines(capsys)[:2] == [f"{words.DONE} took [jobs.mail-watch] out of jobs.toml", f"{words.DONE} synced the jobs' timers (yerk jobs sync)"]
    assert jobs.read_bytes() == before and len(synced) == 2


def test_off_is_refused_while_an_entry_that_is_on_requires_it_and_a_file_another_on_entry_asks_is_kept(layer, monkeypatch, capsys):
    priv, state = layer
    typed(monkeypatch, "openai-canary", "fish-canary")
    assert setup.switch("openai", True, priv, state, restart=False) == 0
    assert setup.switch("voice-notes", True, priv, state, restart=False) == 0
    capsys.readouterr()
    files = sorted(p.name for p in (priv / "secrets").iterdir())
    assert setup.switch("openai", False, priv, state, restart=False) == 2
    assert lines(capsys) == [f"{words.NOT_DONE} voice-notes is on and needs openai: yerk setup off voice-notes first; nothing written"]
    assert sorted(p.name for p in (priv / "secrets").iterdir()) == files == ["fish.key", "openai.key"]
    # a stand-in menu: voice-notes asks the OpenAI key too and requires nothing; off openai keeps the file it shares
    tab = setup.menu()
    tab["voice-notes"] = {**tab["voice-notes"], "ask": [*tab["voice-notes"]["ask"], {"field": "openai", "what": "an OpenAI key", "secret": True, "key": "openai"}]}
    del tab["voice-notes"]["requires"]
    monkeypatch.setattr(setup, "menu", lambda: tab)
    assert setup.switch("openai", False, priv, state, restart=False) == 0
    assert lines(capsys)[:2] == [f"{words.PLAIN} kept: secrets/openai.key, which voice-notes asks too", f"{words.DONE} openai is off"]
    assert (priv / "secrets" / "openai.key").read_text() == "openai-canary\n"


def test_the_restart_starts_one_run_for_rooms_toml_none_for_a_key_and_the_by_hand_line_with_no_unit(layer, monkeypatch, capsys):
    priv, state = layer
    ladder(priv, state)
    quiet = Quiet(monkeypatch)
    typed(monkeypatch, KEY)
    assert setup.switch("research", True, priv, state) == 0
    assert lines(capsys)[-1] == (f"{words.DONE} yerkd restarts now, after a memory index rebuild if one runs; a reply it cuts in any room "
                                 "is picked up again after it, and the rooms then have research on")
    assert len(quiet.started) == 1
    argv = quiet.started[0]
    assert argv[:6] == ["systemd-run", "--user", "--collect", "--unit", "yerk-setup-restart", "--"]
    assert argv[-6:] == ["setup", "restart", "--private", str(priv.resolve()), "--state", str(state.resolve())]
    assert setup.waits(state)["unit"] == "yerkd-standin" and [c["op"] for c in setup.waits(state)["changes"]] == ["on"]
    assert setup.switch("research", False, priv, state) == 0                       # a second while it waits
    assert lines(capsys)[-1] == f"{words.DONE} a restart already waits: the rooms have research off with it"
    assert len(quiet.started) == 1 and [c["op"] for c in setup.waits(state)["changes"]] == ["on", "off"]
    (state / setup.WAITS).unlink()
    quiet.waiting = False
    (priv / "secrets" / "openai.key").write_text("openai-canary\n")                 # openai on by its key alone
    typed(monkeypatch, "fish-canary")
    assert setup.switch("voice-notes", True, priv, state) == 0                      # a key only: nothing to restart
    assert lines(capsys)[-1] == f"{words.PLAIN} voice-notes: nothing to restart; a key is read at its next call, a job runs as synced"
    assert len(quiet.started) == 1
    monkeypatch.setattr(setup.deploy, "unit_of", lambda state, *a, **k: "")         # a yerkd with no unit: by hand
    typed(monkeypatch, KEY)
    assert setup.switch("research", True, priv, state) == 0
    assert lines(capsys)[-1] == f"{words.DONE} restart yerkd: the owner rooms have research on from their next session"
    monkeypatch.setattr(setup.status, "alive", lambda state: False)                 # no yerkd: nothing to restart
    assert setup.switch("research", False, priv, state) == 0
    assert lines(capsys)[-1] == f"{words.PLAIN} no yerkd running: nothing to restart; its next start reads research"
    assert len(quiet.started) == 1


def test_yerk_setup_restart_waits_out_a_rebuild_alone_then_restarts_the_unit_it_was_given_once(layer, monkeypatch, capsys):
    """Every room mid-turn with messages waiting and a copy a second old: what holds it is the memory index's rebuild, looked at
    every 5 s, and nothing else."""
    priv, state = layer
    quiet = Quiet(monkeypatch)
    said, asked = iter([True, True]), []
    rows = [{"room": r, "busy": True, "waiting": 3, "copy": 1.0} for r in ("example-room", "example-quiet")]
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: asked.append(1) or {"rooms": rows, "rebuilding": next(said, False)})
    setup.keep_waits(state.mkdir() or state, {"unit": "yerkd-standin", "changes": [{"name": "research", "op": "on", "texts": {}, "written": [], "moved": []}]})
    slept: list[float] = []

    def nap(s):
        slept.append(s)
        assert len(slept) < 9, "still waiting"                                       # never a loop without an end
    su = next(a for a in cli.parser()._actions if a.dest == "cmd").choices["setup"]
    assert "{check,list,own-browser,on,off,probe}" in su.format_usage() and "restart" in next(a for a in su._actions if a.dest == "action").choices
    assert setup.restart(priv, state, sleep=nap) == 0
    assert quiet.restarts == ["yerkd-standin"] and len(asked) == 4 and slept == [5.0, 5.0]      # three looks, then its proof's
    assert lines(capsys) == [f"{words.DONE} restarted yerkd-standin: yerkd answers its status"]
    assert not (state / setup.WAITS).exists()
    assert setup.restart(priv, state) == 0 and lines(capsys) == [f"{words.PLAIN} nothing waits for a restart"]


def test_on_is_refused_when_yerkd_s_people_guard_would_refuse_and_a_restart_with_no_status_puts_every_file_back(layer, monkeypatch, capsys):
    priv, state = layer
    path, key = priv / "rooms.toml", priv / "secrets" / "exa.key"
    ladder(priv, state)
    with path.open("a") as f:
        f.write(PEOPLE_ROOM)                          # a room with people on the private folder's own layer: rooms() passes it
    config.rooms(priv)
    before = path.read_bytes()
    typed(monkeypatch, KEY)
    assert setup.switch("research", True, priv, state, restart=False) == 2
    assert lines(capsys) == [f"{words.NOT_DONE} research is not on: yerkd's start would refuse the files (the people guard: room "
                             "her-room: people needs a `layer` of its own, holding no memory root, secrets/ or state, its files inside it); "
                             "nothing written"]
    assert path.read_bytes() == before and not key.exists() and sys.stdin.read() == KEY + "\n"     # nothing asked either
    path.write_bytes(before.replace(PEOPLE_ROOM.encode(), b""))
    before = path.read_bytes()
    quiet = Quiet(monkeypatch)
    monkeypatch.setattr(setup.deploy, "quiet", lambda *a, **k: (True, ""))
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: None)              # the daemon gives no status after the restart
    typed(monkeypatch, KEY)
    assert setup.switch("research", True, priv, state) == 0 and len(quiet.started) == 1
    assert path.read_bytes() != before and key.exists()
    capsys.readouterr()
    assert setup.restart(priv, state, sleep=lambda s: None, proof=0) == 1
    assert lines(capsys) == [f"{words.NOT_DONE} restarted yerkd-standin and yerkd gave no status in 0 s: put back what on research "
                             "wrote, and restarted yerkd-standin again"]
    assert quiet.restarts == ["yerkd-standin", "yerkd-standin"]
    assert path.read_bytes() == before and not key.exists() and not (state / "setup.json").exists()
    assert [p.read_text() for p in (state / "trash").rglob("exa.key")] == [KEY + "\n"] and not (state / setup.WAITS).exists()


def test_check_on_cloak_needs_the_sdk_alone_and_on_browser_skips_the_chromium_step(layer, bare, monkeypatch, capsys):
    priv, state = layer
    monkeypatch.setattr(setup.shutil, "which", which("claude"))
    sdk = bare / "node_modules" / "@modelcontextprotocol" / "sdk"
    sdk.mkdir(parents=True)
    (sdk / "package.json").write_text("{}")
    cloak = {"engine": "cloak", "present": True}
    setup.check(priv, state, run=stand_in(cloak))
    out = lines(capsys)
    assert out[3:5] == [f"{words.DONE} the web plug-in's packages: ok (cloak: its own module)", f"{words.DONE} the browser's engine: ok (cloak)"]
    setup.check(priv, state, run=stand_in({"engine": "chromium", "present": True}))
    assert lines(capsys)[3] == f"{words.NOT_DONE} the web plug-in's packages: missing, no playwright-core in plugins/web/node_modules; {STEP}"
    run = stand_in(cloak)
    assert setup.on(priv, state, run=run) == 0
    assert [c[:2] for c, _ in run.ran if c[:2] != ["node", "--version"] and "--input-type=module" not in c] == [["npm", "ci"]]
    assert lines(capsys)[1:3] == [f"{words.DONE} installed the web plug-in's packages (npm ci --omit=dev in plugins/web)",
                                  f"{words.NOTHING} skipped playwright-core's own Chromium: the engine is CloakBrowser, and it is there"]


def test_a_dry_run_of_on_and_off_says_every_step_and_writes_and_runs_nothing(layer, monkeypatch, capsys, tmp_path):
    priv, state = layer
    ladder(priv, state)
    quiet, synced = Quiet(monkeypatch), []

    def sync(p, s):
        synced.append(1)

    def files() -> dict[str, bytes]:
        return {str(p): p.read_bytes() for root in (priv, state) if root.exists() for p in sorted(root.rglob("*")) if p.is_file()}
    for name, want in (("research", ["would read an Exa key (one line of stdin), never an argument", "would write secrets/exa.key, 0600",
                                     "would write 2 allow line(s) for [defaults.mcp.web-ladder] in rooms.toml"]),
                       ("email", ["would read your Gmail address (one line of stdin), never an argument",
                                  "would read an app password for it, made in your Google account (one line of stdin), never an argument",
                                  "would write secrets/gmail.password, 0600", "would write [gmail] in yerkd.toml"]),
                       ("mail-codes", ["would read a Gmail address made for the codes alone (one line of stdin), never an argument",
                                       "would read an app password for it, made in that Google account (one line of stdin), never an argument",
                                       "would write secrets/codes.password, 0600", "would write [codes] in yerkd.toml"]),
                       ("mail-watch", ["would write [jobs.mail-watch] in jobs.toml, for example-room in UTC",
                                       "would sync the jobs' timers (yerk jobs sync)"])):
        monkeypatch.setattr(setup, "LOCALTIME", tmp_path / "no-such-link")
        was, started = files(), len(quiet.started)
        typed(monkeypatch)
        assert setup.switch(name, True, priv, state, dry=True, sync=sync) == 0
        assert lines(capsys) == [f"{words.PLAIN} {x}" for x in want] + [f"{words.PLAIN} dry run: nothing written, nothing run"]
        assert files() == was and len(quiet.started) == started and synced == []
        typed(monkeypatch, *([KEY] if name == "research" else [ADDRESS, PASSWORD] if name in ("email", "mail-codes") else []))
        assert setup.switch(name, True, priv, state, sync=sync) == 0
        capsys.readouterr()
        was, n = files(), len(synced)
        assert setup.switch(name, False, priv, state, dry=True, sync=sync) == 0
        said = lines(capsys)
        assert said[-1] == f"{words.PLAIN} dry run: nothing written, nothing run" and all(x.startswith(f"{words.PLAIN} would ") for x in said[:-1])
        assert files() == was and len(synced) == n and len(quiet.started) == 1
    assert [c["name"] for c in setup.waits(state)["changes"]] == ["research", "email", "mail-codes"]    # each on joined research's wait


def snapshot(priv: Path) -> dict[str, bytes]:
    return {str(p.relative_to(priv)): p.read_bytes() for p in sorted(priv.rglob("*")) if p.is_file()}


def own_mail(priv: Path, file: str = "mail/app.password") -> None:
    """An install set up by hand: its own [gmail] (no yerk setup markers) whose password_file is a file of its own choosing,
    that file there with a made-up password, and two jobs that run yerk mail-watch."""
    (priv / "yerkd.toml").write_text(f'[gmail]\nuser = "{ADDRESS}"\npassword_file = "{file}"\n')
    (priv / file).parent.mkdir(parents=True, exist_ok=True)
    (priv / file).write_text(PASSWORD + "\n")
    with (priv / "jobs.toml").open("a") as f:
        for n in ("watch-one", "watch-two"):
            f.write(f'\n[jobs.{n}]\nkind = "script"\nschedule = "*-*-* *:00/15:00"\ntz = "UTC"\nroom = "example-room"\ncap = 5\n'
                    f'deliver = "tell"\ncommand = "yerk mail-watch --room example-room"\n')


def test_an_installs_own_gmail_reads_on_whatever_its_password_file_is_and_on_and_off_leave_it_as_it_is(layer, monkeypatch, capsys):
    priv, state = layer
    own_mail(priv)
    was, tab = snapshot(priv), setup.menu()
    monkeypatch.setattr(setup, "asked", lambda name, a: pytest.fail(f"on asked {a['field']}"))
    assert setup.listing(priv, state) == 0
    out = [x for x in lines(capsys) if x.split(":")[0].split(" ")[-1] in ("email", "mail-watch")]
    assert out == [f"{words.DONE} email: on. Email sent as you from your Gmail, each one after your yes",
                   f"{words.DONE} mail-watch: on. A line in the room when an answer to an email you sent lands"]
    assert setup.wants(tab["email"], priv, setup.settings(priv, state), "email") == []
    assert setup.switch("email", True, priv, state, restart=False) == 0
    assert lines(capsys) == [f"{words.DONE} email is on already, from your own [gmail] in yerkd.toml, which yerk setup did not write; "
                             "nothing written"]
    assert snapshot(priv) == was and not (priv / "secrets" / "gmail.password").exists() and not (state / "setup.json").exists()
    assert setup.switch("mail-watch", True, priv, state, restart=False, sync=lambda p, s: pytest.fail("synced")) == 0
    assert lines(capsys) == [f"{words.DONE} mail-watch is on: nothing written"]
    assert cli.main(["setup", "off", "email", "--no-restart", "--private", str(priv), "--state", str(state)]) == 0
    assert lines(capsys) == [f"{words.PLAIN} yerkd.toml's [gmail] is email's and yerk setup did not write it: its lines stay; nothing written"]
    assert snapshot(priv) == was
    # its password_file named under secrets/ and not there: still the owner's own, so on asks nothing and writes nothing
    own = (priv / "yerkd.toml").read_text().replace("mail/app.password", "secrets/own.password")
    (priv / "yerkd.toml").write_text(own)
    was = snapshot(priv)
    assert setup.state("email", tab["email"], priv, state).kind == "needs"
    assert setup.wants(tab["email"], priv, setup.settings(priv, state), "email") == []
    assert setup.switch("email", True, priv, state, restart=False) == 2
    assert lines(capsys) == [f"{words.NOT_DONE} yerkd.toml has [gmail] already and yerk setup did not write it: mend it by hand; nothing written"]
    assert snapshot(priv) == was and not (state / "setup.json").exists()


def test_a_fresh_install_s_email_keeps_its_ask_and_secrets_gmail_password_and_reads_on_after(layer, monkeypatch, capsys):
    priv, state = layer
    tab = setup.menu()
    assert [a["field"] for a in setup.wants(tab["email"], priv, setup.settings(priv, state), "email")] == ["address", "password"]
    typed(monkeypatch, ADDRESS, PASSWORD)
    assert setup.switch("email", True, priv, state, restart=False) == 0
    assert (priv / "secrets" / "gmail.password").read_text() == PASSWORD + "\n"
    assert setup.state("email", tab["email"], priv, state).kind == "on"
    assert setup.wants(tab["email"], priv, setup.settings(priv, state), "email") == []


def test_research_reads_on_where_the_plugins_server_runs_without_web_browser_and_browser_stays_partly_on(layer, monkeypatch, capsys):
    priv, state = layer
    path, key = priv / "rooms.toml", priv / "secrets" / "exa.key"
    ladder(priv, state, browser=False)
    path.write_text(path.read_text().replace('"mcp__web-ladder__web_image"', '"mcp__web-ladder__web_image", '
                                             '"mcp__web-ladder__web_research", "mcp__web-ladder__web_research_result"'))
    key.parent.mkdir(exist_ok=True)
    key.write_text(KEY + "\n")
    was, tab = snapshot(priv), setup.menu()
    assert setup.state("browser", tab["browser"], priv, state) == (
        "needs", words.WORKING, "partly on: yerk setup on browser writes the rest")
    assert setup.entry_line("research", tab["research"], setup.state("research", tab["research"], priv, state)) == (
        f"{words.DONE} research: on. Research with its sources, and a page watched until it says yes")
    assert setup.switch("research", True, priv, state, restart=False) == 0
    assert lines(capsys) == [f"{words.DONE} research is on: nothing written"]
    assert setup.switch("research", False, priv, state, restart=False) == 0
    assert lines(capsys) == [f"{words.PLAIN} rooms.toml, yerkd.toml or jobs.toml's lines for research stay: yerk setup did not write them"]
    assert snapshot(priv) == was
    # its key gone: research needs it, and on asks it and writes it with the server running and web_browser still not allowed
    key.unlink()
    assert setup.state("research", tab["research"], priv, state).kind == "needs"
    typed(monkeypatch, KEY)
    assert setup.switch("research", True, priv, state, restart=False) == 0
    assert lines(capsys)[-2:] == [f"{words.DONE} research is on",
                                  f"{words.PLAIN} research: nothing to restart; a key is read at its next call, a job runs as synced"]
    assert key.read_text() == KEY + "\n" and path.read_bytes() == was["rooms.toml"]


def test_a_file_of_no_bytes_before_on_is_of_no_bytes_after_off_and_after_the_restart_s_put_back(layer, monkeypatch, capsys):
    priv, state = layer
    y, jobs, synced = priv / "yerkd.toml", priv / "jobs.toml", []
    y.write_bytes(b"")
    jobs.write_bytes(b"")

    def sync(p, s):
        synced.append(p)
    typed(monkeypatch, ADDRESS, PASSWORD)
    assert setup.switch("email", True, priv, state, restart=False) == 0
    assert setup.switch("mail-watch", True, priv, state, restart=False, sync=sync) == 0
    assert y.read_bytes() and jobs.read_bytes() and "made" not in json.loads((state / "setup.json").read_text())["email"]
    assert setup.switch("mail-watch", False, priv, state, restart=False, sync=sync) == 0
    assert setup.switch("email", False, priv, state, restart=False) == 0
    assert (y.is_file(), y.read_bytes(), jobs.is_file(), jobs.read_bytes()) == (True, b"", True, b"")
    # the waiting restart that gets no status puts each back as it was before: of no bytes, not gone
    quiet = Quiet(monkeypatch)
    monkeypatch.setattr(setup.deploy, "quiet", lambda *a, **k: (True, ""))
    monkeypatch.setattr(setup.status, "ask", lambda st, *a, **k: None)
    typed(monkeypatch, ADDRESS, PASSWORD)
    assert setup.switch("email", True, priv, state) == 0 and len(quiet.started) == 1
    assert setup.switch("mail-watch", True, priv, state, restart=False, sync=sync) == 0
    assert y.read_bytes() and jobs.read_bytes()
    assert setup.restart(priv, state, sleep=lambda s: None, sync=sync, proof=0) == 1
    assert (y.is_file(), y.read_bytes(), jobs.is_file(), jobs.read_bytes()) == (True, b"", True, b"")
    assert not (priv / "secrets" / "gmail.password").exists() and synced[-1] == priv


# need-2026-12-20-207: the web settings' own-browser list read for a room by name alone; every name and value is made up
CANARY = "made-up-" + "canary-key-0417"
WEB = {"fetch": {"ownBrowserHosts": [" *.Listed.Example. ", ".jobs.example", "listed.example", 7, "  ", "*."],
                 "browserbaseApiKey": CANARY, "browserHandPublic": "https://front.example.net", "l3FirstHosts": ["first.example"]},
       "search": {"apiKey": CANARY}, "research": {"dailyUsd": 3}}
LISTED = f"{words.DONE} own-browser list: listed.example, jobs.example; a name covers that site and every host under it"


def test_own_browser_says_the_lists_sites_by_name_alone_as_the_plug_in_reads_them_and_nothing_else_of_web_json(layer, capsys):
    """A room asked whether the web settings' own-browser list names a site could not read web.json, which sits in the private
    folder. `yerk setup own-browser`, and the setup tool's op that says the same line, gives the names as the plug-in's util.js
    keeps them (trimmed, lowered, a leading `*.` or `.` and a trailing dot dropped, a name that is no string or comes to
    nothing left out), each once in the file's order, and no other key, setting or value of the file, nor its path."""
    priv, _ = layer
    (priv / "web.json").write_text(json.dumps(WEB))
    assert setup.own_browser(priv) == setup.Own(["listed.example", "jobs.example"])
    assert cli.main(["setup", "own-browser", "--private", str(priv)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [LISTED]
    assert not [w for w in (CANARY, "front.example.net", "first.example", "dailyUsd", str(priv), "web.json") if w in out]


OWN_CASES = [
    (None, 0, f"{words.NOTHING} own-browser list: no site; a site goes on it by name in ownBrowserHosts, in web.json's fetch section"),
    ('{"fetch": {"ownBrowserHosts": []}}', 0, f"{words.NOTHING} {words.SETUP_OWN_NONE}"),
    ('{"fetch": {"l3FirstHosts": ["first.example"]}}', 0, f"{words.NOTHING} {words.SETUP_OWN_NONE}"),
    ('{"ownBrowserHosts": ["listed.example"]}', 0, f"{words.NOTHING} {words.SETUP_OWN_NONE}"),     # not in fetch: the plug-in reads none
    ('{"fetch": [{"ownBrowserHosts": ["listed.example"]}]}', 0, f"{words.NOTHING} {words.SETUP_OWN_NONE}"),
    ('["listed.example"]', 0, f"{words.NOTHING} {words.SETUP_OWN_NONE}"),
    ('{"fetch": {"ownBrowserHosts": "listed.example"}}', 0,
     f"{words.WORKING} own-browser list: no site, since ownBrowserHosts in web.json's fetch section is not a list of names"),
    ('{"fetch": {"ownBrowserHosts": ["listed.example"]', 1,
     f"{words.NOT_DONE} own-browser list: not known, since web.json could not be read (not JSON); the web plug-in then runs on its defaults"),
    ('{"fetch": {"ownBrowserHosts": ["listed.example"], "l3MaxSeconds": NaN}}', 1,       # the plug-in's JSON.parse refuses NaN
     f"{words.NOT_DONE} " + words.SETUP_OWN_UNREAD.format(why=words.SETUP_OWN_NOT_JSON)),
]


@pytest.mark.parametrize(("text", "exit", "line"), OWN_CASES)
def test_own_browser_with_no_list_one_the_plug_in_reads_as_none_and_a_web_json_it_cannot_read(layer, capsys, text, exit, line):
    """No web.json, an empty list, none in the fetch section (one at the file's top level too) and a file or a section that is
    no object are no site, as the plug-in reads them; a list that is no list says so, since the plug-in reads it as none; a file
    the plug-in cannot parse is said as not known, the plug-in on its defaults, and exits 1. No site is ever said for them."""
    priv, _ = layer
    if text is not None:
        (priv / "web.json").write_text(text)
    assert setup.own_browser(priv).names == []
    assert cli.main(["setup", "own-browser", "--private", str(priv)]) == exit
    assert capsys.readouterr().out.splitlines() == [line]


def test_own_browser_of_a_web_json_that_cannot_be_opened_and_with_an_entry_or_a_page_after_it(layer, capsys):
    priv, _ = layer
    (priv / "web.json").mkdir()                       # opened, and no file: the plug-in's read fails the same way
    assert setup.own_line(own := setup.own_browser(priv)).startswith(f"{words.NOT_DONE} own-browser list: not known, since web.json "
                                                                       "could not be read (") and own.names == [] and own.unread
    assert cli.main(["setup", "own-browser", "browser", "--private", str(priv)]) == 2
    assert capsys.readouterr().err.splitlines() == [f"{words.NOT_DONE} {words.SETUP_WHAT}"]


# the plug-in's own read of the same files: its common.mjs readSettings and section, then util.js resolveSettings, a folder an
# argument, one JSON line each, {"names": the list it keeps, "unread": whether it ran on its defaults}
PLUGIN_READ = """
import { readSettings, section } from %(common)s;
import { resolveSettings } from %(util)s;
for (const at of process.argv.slice(1)) {
  const { conf, note } = readSettings({ private: at });
  console.log(JSON.stringify({ names: resolveSettings(section(conf, "fetch")).ownBrowserHosts, unread: Boolean(note) }));
}
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this PATH")
def test_own_browser_reads_each_web_json_as_the_web_plug_in_itself_does(tmp_path):
    """The names are the plug-in's own: its own code, run by node on the same files, keeps the same list for each (a name it
    keeps twice said once here) and runs on its defaults exactly where own_browser says the file could not be read."""
    texts = [json.dumps(WEB), None, *(t for t, _, _ in OWN_CASES if t is not None)]
    folders = []
    for i, text in enumerate(texts):
        (at := tmp_path / f"p{i}").mkdir()
        if text is not None:
            (at / "web.json").write_text(text)
        folders.append(at)
    lib = REPO / "plugins" / "web" / "lib"
    js = PLUGIN_READ % {k: json.dumps((lib / f).as_uri()) for k, f in (("common", "common.mjs"), ("util", "fetch/util.js"))}
    r = subprocess.run(["node", "--input-type=module", "-e", js, *map(str, folders)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    theirs = [json.loads(x) for x in r.stdout.splitlines()]
    ours = [setup.own_browser(at) for at in folders]
    assert [(list(dict.fromkeys(t["names"])), t["unread"]) for t in theirs] == [(o.names, bool(o.unread)) for o in ours]
    assert ours[0].names == ["listed.example", "jobs.example"] and sum(bool(o.unread) for o in ours) == 2
