"""`yerk setup`: a fresh install checked, and the web plug-in's browser turned on, off and tried. `check` says a line a part,
ok or missing with the one step that fixes it (the private folder, Claude Code, Node, the plug-in's packages, the browser's
engine as the plug-in itself resolves it, the browser on in an owner room), then three that never fail it (Discord,
self-upgrades, bwrap); a secret file is never opened, only seen there or not. `on browser` installs the plug-in's packages
and playwright-core's own Chromium and writes the plug-in's server and its four tools under rooms.toml's [defaults]
(addons.with_server: a marked block); a server of [defaults] that already runs the plug-in under another name gets only its
missing allow lines, inside the same marker. It proves nothing on about:blank: web_browser opens a public http or https
address only (browser.mjs openable). `off browser` takes out exactly what on wrote, the packages and the Chromium kept.
`probe browser URL` starts plugins/web/server.mjs over stdio as a room's Claude Code does and opens, reads and closes one page
through a short MCP client of its own. `run` runs every subprocess but the probe's server (its stand-in in a test)."""
from __future__ import annotations

import json
import os
import queue
import re
import shlex
import shutil
import stat
import subprocess
import threading
import time
import tomllib
from pathlib import Path
from typing import Any, Callable, NamedTuple

from . import abilities, addons, words
from .accounts import load_accounts
from .config import EXAMPLE_PRIVATE, REPO, flag, load_toml, rooms, table
from .engine import claude_bin

WEB = REPO / "plugins" / "web"
SERVER = WEB / "server.mjs"
NODE, PACKAGES = (22, 13), ("@modelcontextprotocol/sdk", "playwright-core")
NAME, TOOLS = "web", ("web_fetch", "web_search", "web_image", "web_browser")
BLOCK = addons.BEGIN.format(name=NAME) + f"[defaults.mcp.{NAME}]\n"           # how on's own server block starts
PROBE_ROOM, WAIT = "yerk-setup-probe", 120                              # the probe's room, its seconds a call
TOKEN = Path("secrets") / "github.token"                                # github.TOKEN; seen there, never read here
Say = Callable[[str], Any]

# The plug-in's own answer to which engine it runs and whether it is there (util.js resolveSettings, local.js), with the
# private web.json's fetch section as web_browser reads it; one JSON line, no path in it.
ENGINE_JS = """
import { readSettings, section } from %(common)s;
import { localBrowserPresent } from %(local)s;
import { resolveSettings } from %(util)s;
const { conf } = readSettings({ private: process.argv[1] });
const { browserbaseApiKey, browserbaseProjectId, ...rest } = section(conf, "fetch");
const s = resolveSettings(rest);
console.log(JSON.stringify({ engine: s.localBrowserEngine, present: localBrowserPresent(s) }));
"""


def allow(name: str) -> list[str]:
    return [f"mcp__{name}__{t}" for t in TOOLS]


def runs_plugin(server: Any) -> bool:
    """A server table whose args run this checkout's plugins/web/server.mjs, under whatever name it has."""
    args = server.get("args", []) if isinstance(server, dict) else []
    return any(isinstance(a, str) and a.endswith("server.mjs") and Path(a).expanduser().resolve() == SERVER.resolve()
               for a in args if isinstance(args, list))


def node_version(run: addons.Run) -> tuple[int, ...] | None:
    try:
        said = run(["node", "--version"], capture_output=True, text=True, timeout=30).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r"v?(\d+)\.(\d+)", said.strip())
    return (int(m[1]), int(m[2])) if m else None


def engine(private: Path, run: addons.Run) -> dict[str, Any]:
    """{engine, present} as the plug-in resolves it with the private web.json; {} when node could not say."""
    lib = WEB / "lib"
    js = ENGINE_JS % {k: json.dumps((lib / f).as_uri()) for k, f in (("common", "common.mjs"), ("local", "fetch/local.js"), ("util", "fetch/util.js"))}
    try:
        r = run(["node", "--input-type=module", "-e", js, str(private)], cwd=WEB, capture_output=True, text=True, timeout=60)
        out = json.loads((r.stdout or "").strip().splitlines()[-1]) if r.returncode == 0 and (r.stdout or "").strip() else {}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {}
    return out if isinstance(out, dict) else {}


def on_in(private: Path) -> tuple[str, str]:
    """(owner room, server name) of the first owner room whose servers run the plug-in with its web_browser allowed."""
    for room, c in rooms(private).items():
        if str(c.get("privacy", "owner")) != "owner" or not isinstance(c.get("mcp"), dict):
            continue
        for name, server in c["mcp"].items():
            if runs_plugin(server) and f"mcp__{name}__web_browser" in (c.get("allow") or []):
                return room, name
    return "", ""


def check(private: Path, state: Path, run: addons.Run = subprocess.run, say: Say = print) -> int:
    """`yerk setup check`: 0 when the first six parts are ok, 1 when one is missing, 2 when the private folder cannot be read."""
    W, bad = words, 0

    def line(part: str, ok: bool, said: str = "", step: str = "") -> None:
        nonlocal bad
        bad += not ok
        say(f"{W.DONE} " + W.SETUP_OK.format(part=W.SETUP_PARTS[part], said=f" ({said})" if said else "") if ok
            else f"{W.NOT_DONE} " + W.SETUP_MISSING.format(part=W.SETUP_PARTS[part], why=said, step=step))
    try:
        mode = stat.S_IMODE(private.stat().st_mode)
        sorted(private.iterdir())
    except OSError as e:
        say(f"{W.NOT_DONE} " + W.SETUP_MISSING.format(part=W.SETUP_PARTS["private"], why=W.SETUP_UNREAD.format(why=e.strerror or type(e).__name__),
                                                      step=W.SETUP_MAKE.format(path=private)))
        return 2
    try:
        rooms(private)
        why = "" if mode == 0o700 else W.SETUP_MODE.format(mode=f"{mode:04o}")
        line("private", not why, why, W.SETUP_CHMOD.format(path=private))
    except (OSError, ValueError, SystemExit) as e:
        line("private", False, W.no_paths(str(e).removeprefix("rooms.toml: ")) or type(e).__name__, W.SETUP_ROOMS)
    try:
        dirs = [(a.name, a.config_dir) for a in load_accounts(private / "accounts.toml")]
    except (OSError, ValueError, KeyError, TypeError):
        dirs = []
    gone = next(((n, d) for n, d in dirs if not d.is_dir()), None)
    if not shutil.which(claude_bin()):
        line("claude", False, W.SETUP_NO_CLAUDE, W.SETUP_GET_CLAUDE)
    elif not dirs or gone:
        line("claude", False, W.SETUP_NO_ACCOUNT.format(name=gone[0], dir=gone[1]) if gone else W.SETUP_NO_ACCOUNTS,
             W.SETUP_LOG_IN.format(dir=gone[1]) if gone else W.SETUP_ACCOUNTS)
    else:
        line("claude", True, W.SETUP_ACCOUNTS_N.format(n=len(dirs)))
    v = node_version(run)
    if v and v >= NODE:
        line("node", True, f"v{v[0]}.{v[1]}")
    else:
        line("node", False, W.SETUP_NODE_OLD.format(v=f"v{v[0]}.{v[1]}") if v else W.SETUP_NO_NODE, W.SETUP_GET_NODE)
    lost = [p for p in PACKAGES if not (WEB / "node_modules" / p / "package.json").is_file()]
    line("packages", not lost, "" if not lost else W.SETUP_NO_PACKAGE.format(package=lost[0]), W.SETUP_ON)
    said = engine(private, run) if v else {}
    if said.get("present"):
        line("engine", True, str(said.get("engine", "")))
    else:
        line("engine", False, W.SETUP_NO_ENGINE.format(engine=said["engine"]) if said.get("engine") else W.SETUP_NO_ANSWER, W.SETUP_ON)
    try:
        room, name = on_in(private)
    except (OSError, ValueError, SystemExit):
        room, name = "", ""
    line("on", bool(room), W.SETUP_ON_IN.format(room=room, name=name) if room else W.SETUP_OFF, W.SETUP_ON)
    named(private, say)
    return 1 if bad else 0


def named(private: Path, say: Say) -> None:
    """The three lines that never fail the check: Discord's token file, self-upgrades (a GitHub login, and whether a filed
    need starts its builder: pipeline.auto), bwrap. Each file seen there or not, never opened."""
    W = words
    try:
        conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
    except (OSError, ValueError):
        conf = {}
    file = d.get("token_file") if isinstance(d := conf.get("discord"), dict) else None
    there = bool(file) and (private / str(file)).is_file()
    say(f"{W.DONE} " + W.SETUP_NAMED.format(part=W.SETUP_PARTS["discord"], said=W.SETUP_DISCORD) if there
        else f"{W.NOTHING} " + W.SETUP_NAMED.format(part=W.SETUP_PARTS["discord"], said=W.SETUP_NO_DISCORD))
    tok = (private / TOKEN).is_file() and (private / TOKEN).stat().st_size > 0
    auto = n.get("auto") if isinstance(n := conf.get("needs"), dict) else None
    starts = flag(auto, tok)                                      # pipeline.auto's own reading
    said = (W.SETUP_TOKEN if tok else W.SETUP_NO_TOKEN) + ": " + (W.SETUP_BUILDS if starts else W.SETUP_WAITS) \
        + (W.SETUP_AUTO.format(auto=str(auto).lower()) if isinstance(auto, bool) else "")
    say(f"{W.DONE if tok else W.NOTHING} " + W.SETUP_NAMED.format(part=W.SETUP_PARTS["upgrades"], said=said))
    has = bool(shutil.which("bwrap"))
    say(f"{W.DONE if has else W.NOTHING} " + W.SETUP_NAMED.format(part=W.SETUP_PARTS["bwrap"], said=W.SETUP_BWRAP if has else W.SETUP_NO_BWRAP))


def server(private: Path, state: Path) -> dict[str, Any]:
    """The plug-in's server as rooms.toml.example writes it, this install's folders filled, {room} left for each room."""
    return {"type": "stdio", "command": "node", "args": [str(SERVER), "--private", str(private.resolve()), "--state", str(state.resolve()), "--room", "{room}"],
            "timeout": 180000, "alwaysLoad": True}


def serving(text: str) -> str:
    """The name of a [defaults] server of `text` that runs the plug-in, "" for none."""
    base = tomllib.loads(text).get("defaults", {})
    return next((n for n, s in dict(base.get("mcp", {}) if isinstance(base, dict) else {}).items() if runs_plugin(s)), "")


def with_allow(text: str, tools: list[str]) -> str:
    """rooms.toml with `tools` first in [defaults]' own allow, as addons.with_server puts an add-on's, inside the marker on
    gives its own block (comment lines inside the list), so off takes out exactly these lines."""
    if not tools:
        return text
    if not (m := addons.ALLOW.search(text)):
        raise SystemExit("rooms.toml: [defaults] has no allow list: give it allow = [] and turn it on again")
    return text[:m.end()] + addons.mark(NAME, "".join(f'"{t}",\n' for t in tools)) + text[m.end():]


def on(private: Path, state: Path, dry: bool = False, run: addons.Run = subprocess.run, say: Say = print) -> int:
    """`yerk setup on browser [--dry-run]`: 0 on (or, dry, it would be), 1 a step failed (rooms.toml as it was), 2 refused."""
    W = words
    if private.resolve() == EXAMPLE_PRIVATE.resolve():
        say(f"{W.NOT_DONE} {W.NO_LAYER}")
        return 2
    path = private / "rooms.toml"
    try:
        text = path.read_text()
        have = [str(t) for t in tomllib.loads(text).get("defaults", {}).get("allow", [])]
        if name := serving(text):                                # on under some name: only its missing allow lines
            new, key = with_allow(text, [t for t in allow(name) if t not in have]), "allow"
        elif (name := NAME) in addons.servers(private):
            raise SystemExit(W.SETUP_TAKEN.format(name=NAME))
        else:
            new, key = addons.with_server(text, NAME, server(private, state), allow(NAME)), "server"
        rooms(private, text=new)                                 # the loaders that start yerkd refuse it here, else nothing
    except (OSError, ValueError, AttributeError, SystemExit) as e:          # AttributeError: a [defaults] that is no table
        say(f"{W.NOT_DONE} " + W.SETUP_NOT_ON.format(why=W.no_paths(str(e).removeprefix("rooms.toml: ")) or type(e).__name__))
        return 1
    v = NODE if dry else node_version(run)
    if not v or v < NODE:
        say(f"{W.NOT_DONE} " + W.SETUP_NOT_ON.format(why=W.SETUP_NODE_OLD.format(v=f"v{v[0]}.{v[1]}") if v else W.SETUP_NO_NODE))
        return 1
    say(W.step(W.SETUP_STEP, "node", dry, v="" if dry else f": v{v[0]}.{v[1]}"))
    root = hasattr(os, "geteuid") and os.geteuid() == 0               # as root the installer adds Chromium's system libraries
    steps = [("packages", ["npm", "ci", "--omit=dev"]),
             ("chromium", ["node", str(WEB / "node_modules" / "playwright-core" / "cli.js"), "install", *(["--with-deps"] if root else []),
                           "--no-shell", "chromium"])]
    for step, argv in steps:
        said = ""
        if not dry:
            try:
                r = run(argv, cwd=WEB, capture_output=True, text=True, timeout=1800)
            except (OSError, subprocess.SubprocessError) as e:
                say(f"{W.NOT_DONE} " + W.SETUP_NOT_ON.format(why=W.SETUP_FAILED.format(step=step, said=W.no_paths(str(e)))))
                return 1
            if r.returncode:
                said = failed(r).removeprefix(W.NOT_DONE).strip() or f"exit {r.returncode}"
                say(f"{W.NOT_DONE} " + W.SETUP_NOT_ON.format(why=W.SETUP_FAILED.format(step=step, said=W.no_paths(said))))
                return 1
        say(W.step(W.SETUP_STEP, step, dry))
    if new == text:
        say(f"{W.DONE} " + W.SETUP_IS_ON.format(name=name))
        return 0
    if not dry:
        addons.write(path, new)
    say(W.step(W.SETUP_STEP, key, dry, name=name, n=len(tools_added(text, new))))
    say(f"{W.PLAIN} {W.SETUP_DRY}" if dry else f"{W.DONE} {W.SETUP_RESTART}")
    return 0


def failed(r: subprocess.CompletedProcess[str]) -> str:
    """What a failed step's own output says went wrong: its last line that starts with Error: (the installer's own error,
    stack frames below it), else its last line that is no stack frame, stdout's before stderr's."""
    out, err = ([x.strip() for x in (o or "").splitlines() if x.strip()] for o in (r.stdout, r.stderr))
    return next((x for x in reversed(out + err) if x.startswith("Error:")), "") or next((x for x in reversed(out or err) if not x.startswith("at ")), "")


def tools_added(before: str, after: str) -> list[str]:
    was = set(tomllib.loads(before).get("defaults", {}).get("allow", []))
    return [t for t in tomllib.loads(after).get("defaults", {}).get("allow", []) if t not in was]


def taken_off(text: str) -> str:
    """rooms.toml without what on browser wrote and nothing else: every block it marked (its [defaults.mcp.web] server, an
    allow line it added for a server of another name) and, with its own server, that server's four tools out of [defaults]'
    own allow where addons.with_server put them (looked for to that table's end only: the same tool in a room's own allow
    stays), then the [defaults] addons.with_server made when the file had none."""
    new = text
    while (gone := addons.unmark(new, NAME)) != new:
        new = gone
    if BLOCK not in text:
        return new
    if m := addons.ALLOW.search(new):
        tail = re.search(r"^\[", new[m.end():], re.M)
        end = m.end() + tail.start() if tail else len(new)
        part = new[m.end():end]
        for t in allow(NAME):
            part = part.replace(f'"{t}", ', "", 1)
        new = new[:m.end()] + part + new[end:]
    return new if re.search(r"^\[defaults\.mcp\.", new, re.M) else new.replace(addons.DEFAULTS, "", 1)


def off(private: Path, state: Path, dry: bool = False, say: Say = print) -> int:
    """`yerk setup off browser [--dry-run]`: the marked block and its allow lines out of rooms.toml, nothing else touched;
    0 off (or, dry, it would be), 2 refused."""
    W = words
    if private.resolve() == EXAMPLE_PRIVATE.resolve():
        say(f"{W.NOT_DONE} {W.NO_LAYER}")
        return 2
    path = private / "rooms.toml"
    text = path.read_text()
    if addons.BEGIN.format(name=NAME) not in text:
        other = serving(text)
        say(f"{W.PLAIN} " + (W.SETUP_NOT_OURS.format(name=other) if other else W.SETUP_IS_OFF))
        return 0
    new = taken_off(text)
    if not dry:
        addons.write(path, new)
    say(W.step(W.SETUP_STEP, "off", dry, name=NAME) if BLOCK in text else
        W.step(W.SETUP_STEP, "unallow", dry, name=serving(text), n=len(tools_added(new, text))))
    say(f"{W.PLAIN} " + W.SETUP_KEPT.format(packages=WEB / "node_modules", chromium=W.SETUP_CHROMIUM))
    say(f"{W.PLAIN} {W.SETUP_DRY}" if dry else f"{W.DONE} {W.SETUP_RESTART}")
    return 0


class Client:
    """A short MCP client over a server's stdio: a request a line, its answer read off a reader thread by id."""

    def __init__(self, argv: list[str], cwd: Path) -> None:
        self.p = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.n = 0
        threading.Thread(target=self.read, daemon=True).start()

    def read(self) -> None:
        assert self.p.stdout is not None
        for line in self.p.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def send(self, msg: dict[str, Any]) -> None:
        assert self.p.stdin is not None
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
        self.p.stdin.flush()

    def ask(self, method: str, params: dict[str, Any], wait: float = WAIT) -> dict[str, Any]:
        self.n += 1
        self.send({"id": self.n, "method": method, "params": params})
        end = time.monotonic() + wait
        while (left := end - time.monotonic()) > 0:
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                break
            if line is None:
                raise RuntimeError(words.PROBE_GONE)
            with_id = json.loads(line) if line.strip().startswith("{") else {}
            if with_id.get("id") == self.n:
                if "error" in with_id:
                    raise RuntimeError(str(with_id["error"].get("message", with_id["error"])))
                return dict(with_id.get("result") or {})
        raise RuntimeError(words.PROBE_SLOW.format(s=int(wait)))

    def call(self, args: dict[str, Any]) -> tuple[bool, str]:
        """web_browser called: (refused, its text)."""
        r = self.ask("tools/call", {"name": "web_browser", "arguments": args})
        return bool(r.get("isError")), "\n".join(str(c.get("text", "")) for c in r.get("content", []) if isinstance(c, dict))

    def close(self) -> None:
        with_stdin = self.p.stdin
        if with_stdin and not with_stdin.closed:
            with_stdin.close()
        try:
            self.p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


def read_page(text: str) -> tuple[str, int]:
    """(title, length of its text) off a web_browser read's record."""
    lines = text.splitlines()
    at = next((i for i, x in enumerate(lines) if x.startswith("title: ")), -1)
    if at < 0:
        return "", 0
    body = []
    for x in lines[at + 2:]:
        if x.startswith("<<<"):
            break
        body.append(x)
    return lines[at][len("title: "):], len("\n".join(body).strip())


def probe(private: Path, state: Path, url: str, say: Say = print, argv: list[str] | None = None) -> int:
    """`yerk setup probe browser URL`: the plug-in's server started as a room's Claude Code starts it, its web_browser
    opening, reading and closing `url`; one line, 0 opened, 1 refused. The probe room's folder goes after, its profile with it.
    `argv`: the server's command (its stand-in in a test)."""
    W = words
    cmd = argv or ["node", str(SERVER), "--private", str(private.resolve()), "--state", str(state.resolve()), "--room", PROBE_ROOM]
    c = None
    try:
        c = Client(cmd, WEB)
        c.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": PROBE_ROOM, "version": "1"}})
        c.send({"method": "notifications/initialized"})
        refused, text = c.call({"action": "open", "url": url})
        if refused:
            say(f"{W.NOT_DONE} " + W.PROBE_REFUSED.format(url=url, said=text))
            return 1
        tab = m[1] if (m := re.search(r" in tab (\d+)", text)) else "1"
        refused, text = c.call({"action": "read", "tab": tab})
        if refused:
            say(f"{W.NOT_DONE} " + W.PROBE_REFUSED.format(url=url, said=text))
            return 1
        title, n = read_page(text)
        c.call({"action": "close", "tab": tab})
        say(f"{W.DONE} " + W.PROBE_OPENED.format(url=url, title=title, n=f"{n:,}"))
        return 0
    except (OSError, RuntimeError, ValueError) as e:
        say(f"{W.NOT_DONE} " + W.PROBE_REFUSED.format(url=url, said=W.no_paths(str(e))))
        return 1
    finally:
        if c:
            c.close()
        shutil.rmtree(state.resolve() / "rooms" / PROBE_ROOM, ignore_errors=True)


# The menu (abilities.toml's [menu.*]): `yerk setup list`, `on NAME` and `off NAME`, shared by the terminal, the card and the
# setup tool. An entry's switch is what its on writes: `server` and `allow` (rooms.toml), a secret `ask` (a file under the
# private folder's secrets, 0600), `yerkd` tables (yerkd.toml) and a `job` (jobs.toml), each block between the entry's two
# markers (words.SETUP_BEGIN, SETUP_END), so off takes out exactly those lines; every file on writes is recorded by its path
# in the state folder's setup.json, never a value. A change to rooms.toml or yerkd.toml reaches the rooms through one quiet
# restart run outside yerkd's own control group (restart); a key is read at its next call and a job needs only its sync.
GROUPS = ("reach", "mail", "media", "self")            # the list's order and the card's posts; core has no switch
SWITCH = ("server", "allow", "ask", "yerkd", "job")      # an entry with none of these is shown, with its reason
FILES = ("rooms.toml", "yerkd.toml", "jobs.toml")
JOURNAL, WAITS, UNIT = "setup.json", "setup-restart.json", "yerk-setup-restart"
LOCALTIME = Path("/etc/localtime")
Asker = Callable[[dict[str, Any]], str]
Sync = Callable[[Path, Path], Any]


class State(NamedTuple):
    kind: str            # on, off, needs (what it lacks) or shown (why it has no switch)
    mark: str
    said: str


def menu() -> dict[str, dict[str, Any]]:
    """abilities.toml's [menu.*], read on its own and never through abilities.manifest, whose answers stay as they were."""
    return {str(n): dict(e) for n, e in load_toml(table("abilities.toml")).get("menu", {}).items()}


def entries(tab: dict[str, dict[str, Any]]) -> list[str]:
    """The entries a person picks from, group by group in GROUPS' order, each group in the file's order (core is none)."""
    return [n for g in GROUPS for n, e in tab.items() if e.get("group") == g]


def switched(entry: dict[str, Any]) -> bool:
    return any(k in entry for k in SWITCH)


def both(items: list[str]) -> str:
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else "".join(items)


def reason(entry: dict[str, Any]) -> str:
    """Why an entry has no switch, from its typed `needs`: a later build, a Mac, the private folder by hand, else its programs."""
    kinds = {str(n).split(":", 1)[0] for n in entry.get("needs", [])}
    return words.SETUP_NO_SWITCH[next((k for k in ("later", "mac", "private") if k in kinds), "programs")]


def settings(private: Path, folder: Path) -> Any:
    from . import memory
    return memory.settings(private, folder)


def secret(ask: dict[str, Any], private: Path, s: Any) -> Path | None:
    """Where a secret ask's value lives: its `key` as abilities.key resolves it, else its `file` under the private folder."""
    if ask.get("key"):
        return abilities.key(str(ask["key"]), s)
    return private / str(ask["file"]) if ask.get("file") else None


def allowed(private: Path, tools: list[str]) -> int:
    """The most of `tools` one owner room allows under a server of its own that runs the plug-in, whatever its name."""
    try:
        rs = rooms(private)
    except (OSError, ValueError, SystemExit):
        return 0
    return max([sum(f"mcp__{n}__{t}" in (c.get("allow") or []) for t in tools) for c in rs.values()
                if str(c.get("privacy", "owner")) == "owner" and isinstance(c.get("mcp"), dict)
                for n, srv in c["mcp"].items() if runs_plugin(srv)], default=0)


def read(path: Path) -> dict[str, Any]:
    try:
        return load_toml(path) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def tables_there(private: Path, entry: dict[str, Any]) -> bool:
    conf = read(private / "yerkd.toml")
    return all(isinstance(conf.get(t), dict) and all(k in conf[t] for k in v) for t, v in dict(entry.get("yerkd", {})).items())


def runs(command: Any, entry: dict[str, Any]) -> bool:
    """A job's command runs the entry's `yerk` line: its first two words are the entry's command's (yerk and the subcommand)."""
    try:
        return shlex.split(str(command))[:2] == shlex.split(str(entry["job"]["command"]))[:2]
    except ValueError:
        return False


def job_there(private: Path, entry: dict[str, Any]) -> bool:
    return any(isinstance(j, dict) and runs(j.get("command", ""), entry) for j in dict(read(private / "jobs.toml").get("jobs", {})).values())


def parts(entry: dict[str, Any], private: Path, s: Any) -> dict[str, float]:
    """Each part of an entry's switch read from the install, under any name: 1 there, 0 not, between for an allow list in part."""
    got: dict[str, float] = {}
    if "server" in entry:
        try:
            got["server"] = float(bool(on_in(private)[0]))
        except (OSError, ValueError, SystemExit):
            got["server"] = 0.0
    if entry.get("allow"):
        got["allow"] = allowed(private, list(entry["allow"])) / len(entry["allow"])
    for a in (a for a in entry.get("ask", []) if a.get("secret")):
        got["ask:" + str(a["field"])] = float(abilities.has(secret(a, private, s)))
    if "yerkd" in entry:
        got["yerkd"] = float(tables_there(private, entry))
    if "job" in entry:
        got["job"] = float(job_there(private, entry))
    return got


def state(name: str, entry: dict[str, Any], private: Path, folder: Path, tab: dict[str, dict[str, Any]] | None = None,
          s: Any = None, seen: tuple[str, ...] = ()) -> State:
    """An entry's state READ FROM THE INSTALL, nothing kept: on when every part of its switch is there; off when none of what
    it writes is (a key alone counts for an entry that only asks one), or while an entry it requires is not on; needs what
    it lacks between; an entry with no switch shown with its reason, its mark its members' own (abilities.state)."""
    W = words
    tab = menu() if tab is None else tab
    s = settings(private, folder) if s is None else s
    if not switched(entry):
        reg = abilities.manifest(folder)
        marks = [abilities.state(m, reg[m], reg, s)[0] for m in entry.get("abilities", []) if m in reg]
        return State("shown", next((m for m in marks if m != W.DONE), W.DONE), W.SETUP_SHOWN.format(why=reason(entry)))
    off = [r for r in entry.get("requires", []) if r in tab and r not in seen
           and state(r, tab[r], private, folder, tab, s, (*seen, name)).kind != "on"]
    got = parts(entry, private, s)
    asks = [str(a["what"]) for a in entry.get("ask", []) if not a.get("secret") or got.get("ask:" + str(a["field"])) != 1.0]
    said = W.SETUP_OFF_STATE + (W.SETUP_NEEDS_ON.format(names=both(off)) if off else "") + (W.SETUP_ASKS.format(what=both(asks)) if asks else "")
    if off:
        return State("off", W.NOTHING, said)
    if all(v == 1.0 for v in got.values()):
        return State("on", W.DONE, W.SETUP_ON_STATE)
    if not any(v for k, v in got.items() if not k.startswith("ask:") or len(got) == sum(x.startswith("ask:") for x in got)):
        return State("off", W.NOTHING, said)
    lacks = [str(a["what"]) for a in entry.get("ask", []) if a.get("secret") and got.get("ask:" + str(a["field"])) != 1.0]
    return State("needs", W.WORKING, W.SETUP_LACKS.format(what=both(lacks)) if lacks else W.SETUP_PARTLY.format(name=name))


def entry_line(name: str, entry: dict[str, Any], st: State) -> str:
    what = str(entry.get("what", ""))
    return words.SETUP_LINE.format(mark=st.mark, name=name, state=st.said, What=what[:1].upper() + what[1:])

