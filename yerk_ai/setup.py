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

import asyncio
import contextlib
import functools
import getpass
import json
import os
import queue
import re
import shlex
import shutil
import stat
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from typing import Any, Callable, NamedTuple

from . import abilities, addons, deploy, status, words
from .accounts import load_accounts
from .config import EXAMPLE_PRIVATE, REPO, Unread, flag, json_to_change, kept_json, load_toml, rooms, table, write_private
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
    said = engine(private, run) if v else {}
    cloak = said.get("engine") == "cloak"                        # CloakBrowser's own module: no playwright-core
    lost = [p for p in (PACKAGES[:1] if cloak else PACKAGES) if not (WEB / "node_modules" / p / "package.json").is_file()]
    line("packages", not lost, W.SETUP_NO_PACKAGE.format(package=lost[0]) if lost else W.SETUP_CLOAK if cloak else "", W.SETUP_ON)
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
        if step == "chromium" and not dry and (eng := engine(private, run)).get("engine") == "cloak" and eng.get("present"):
            say(f"{W.NOTHING} {W.SETUP_CLOAK_SKIP}")              # its own browser is there: no Chromium download
            continue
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
    """rooms.toml without what on browser wrote and nothing else: every block it marked and, with its own server, that server's
    four tools out of [defaults]' own allow (looked for to that table's end only: the same tool in a room's own allow stays), then
    the [defaults] addons.with_server made when the file had none."""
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
# in the state folder's setup.json, never a value. A change to rooms.toml or yerkd.toml reaches the rooms through one
# restart, at once, run outside yerkd's own control group (restart); a key is read at its next call and a job needs only its sync.
GROUPS = ("reach", "mail", "media", "self")            # the list's order and the card's posts; core has no switch
SWITCH = ("server", "allow", "ask", "yerkd", "job")      # an entry with none of these is shown, with its reason
FILES = ("rooms.toml", "yerkd.toml", "jobs.toml")
MUST = ("yerkd.toml", "rooms.toml", "accounts.toml")    # what yerkd reads to start, and does not start on when it does not parse (jobs.toml it does)
JOURNAL, WAITS, UNIT = "setup.json", "setup-restart.json", "yerk-setup-restart"
ASKED = 60.0                     # seconds from its ask that a restart waits for the turn that asked for it to end, at most (restart)
GOES = 180.0                     # seconds after the waiting run wrote that it restarts yerkd now in which a stop is its own (own_stop): what its call has (Systemd.ctl)
TOLD = "config-told.json"        # restart's lines for a change the config tool asked, said in its room at yerkd's next start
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


def secret(ask: dict[str, Any], private: Path, s: Any, entry: dict[str, Any] | None = None) -> Path | None:
    """Where a secret ask's value lives: its `key` as abilities.key resolves it; else, where the entry's yerkd table names
    its `file` (email's [gmail] password_file), the file yerkd.toml's own table names there, under the private folder with
    ~ expanded as the daemon reads it (emails.password), whatever its name; else its `file` under the private folder."""
    if ask.get("key"):
        return abilities.key(str(ask["key"]), s)
    if not ask.get("file"):
        return None
    conf = read(private / "yerkd.toml") if entry and entry.get("yerkd") else {}
    for t, x in dict((entry or {}).get("yerkd", {})).items():
        mine: dict[str, Any] = c if isinstance(c := conf.get(t), dict) else {}
        if path := next((mine[k] for k, v in dict(x).items() if v == ask["file"] and isinstance(mine.get(k), str) and mine[k]), ""):
            return private / Path(path).expanduser()
    return private / str(ask["file"])


def own(name: str, entry: dict[str, Any], private: Path) -> list[str]:
    """The entry's yerkd tables yerkd.toml holds outside NAME's markers: the owner's own, read as they are, which on and off
    never write or take out."""
    try:
        text = (private / "yerkd.toml").read_text() if (private / "yerkd.toml").is_file() else ""
        conf = tomllib.loads(unmarked(text, name))
    except (OSError, ValueError):
        return []
    return [str(t) for t in entry.get("yerkd", {}) if t in conf]


def serves(private: Path) -> bool:
    """A [defaults] server of rooms.toml, of any name, runs the plug-in (serving: runs_plugin's rule)."""
    try:
        return bool(serving((private / "rooms.toml").read_text()))
    except (OSError, ValueError):
        return False


def met(r: str, tab: dict[str, dict[str, Any]], private: Path, folder: Path, s: Any, seen: tuple[str, ...] = ()) -> bool:
    """A required entry is met when it is on, or, for one with a `server`, when that server runs: research's two tools and
    its key need the plug-in's server, not browser's own web_browser."""
    return ("server" in tab[r] and serves(private)) or state(r, tab[r], private, folder, tab, s, seen).kind == "on"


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
    """A settings file's table, {} for none. One that is there and does not read is never taken for none: Unread."""
    try:
        return load_toml(path) if path.is_file() else {}
    except OSError as e:
        raise Unread(words.FILE_SHUT.format(file=path.name, why=e.strerror or type(e).__name__), path) from None


def start_files(private: Path) -> tuple[dict[str, Any], str]:
    """(yerkd.toml's table, "") as the files yerkd must read to start stand now (MUST), each read once; else ({}, why it would not start on
    them: the first that does not read)."""
    try:
        return [read(private / f) for f in MUST][0], ""
    except Unread as e:
        return {}, str(e)


def settled(private: Path, started: dict[str, Any] | None = None) -> tuple[dict[str, Any], str]:
    """(yerkd.toml's table, "") as it stands now; for one that is there and does not read, (`started`, what yerkd started with, {} for none; why)."""
    try:
        return read(private / "yerkd.toml"), ""
    except Unread as e:
        return started or {}, str(e)


def brings(text: str, no: Callable[[str], Any]) -> int:
    """The line of `text` that makes `no` say of it what it says: the last without which it says something else, looked for from the end back, a table at a
    time and then in that table. A cut `no` gives None for, one inside a value, is passed over."""
    lines, said = text.splitlines(keepends=True), no(text)
    low, at = 0, len(lines)
    for cuts in ([n for n, x in enumerate(lines) if x.startswith("[")], range(at)):
        for n in reversed(cuts):
            if low < n < at and (got := no("".join(lines[:n]))) is not None:
                if got != said:
                    low = n
                    break
                at = n
    return low + 1


def must(private: Path) -> dict[str, str]:
    """The texts of MUST as they stand now, "" for one that is not there."""
    return {f: (private / f).read_text() if (private / f).is_file() else "" for f in MUST}


def refused(private: Path, folder: Path, new: dict[str, str], on: bool | None = None) -> tuple[str, str]:
    """(the file, why) where a start would refuse these texts of MUST, else ("", ""): load_accounts, starts, Yerkd.refuses (its `on`)."""
    from .daemon import Yerkd                      # late: daemon reads this module
    try:
        accounts = load_accounts(private / "accounts.toml", new["accounts.toml"])
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        return "accounts.toml", str(e)
    what, why = starts(private, folder, {**new, "jobs.toml": None})
    if what:
        return "yerkd.toml" if what == "yerkd" else "rooms.toml", why
    return Yerkd.refuses(private, folder, tomllib.loads(new["yerkd.toml"]), accounts, rooms(private, text=new["rooms.toml"]), on)


def unfit(private: Path, folder: Path, line: bool = True) -> str:
    """Why yerkd would not start on the private folder's files as they stand now, "" when it would: the first of MUST that does not read, else the one a start
    refuses (refused), with the `line` that makes it (brings). No word of a file, as in Unread. jobs.toml is none of them."""
    toml, why = start_files(private)
    if why:
        return why
    now = must(private)

    def cut(text: str) -> tuple[str, str] | None:
        try:
            tomllib.loads(text)
        except ValueError:
            return None
        return refused(private, folder, {**now, file: text}, "discord" not in toml)     # a cut that lost the file's own [discord] says nothing of it
    file = refused(private, folder, now)[0]
    return words.FILE_STOPS.format(file=file, line=brings(now[file], cut) if line else 0) if file else ""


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
    try:
        jobs = dict(read(private / "jobs.toml").get("jobs", {}))
    except Unread:                                 # yerkd runs on without it: none is there to be read, and an on is refused by `starts`
        return False
    return any(isinstance(j, dict) and runs(j.get("command", ""), entry) for j in jobs.values())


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
        got["ask:" + str(a["field"])] = float(abilities.has(secret(a, private, s, entry)))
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
    off = [r for r in entry.get("requires", []) if r in tab and r not in seen and not met(r, tab, private, folder, s, (*seen, name))]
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


def listing(private: Path, folder: Path, say: Say = print) -> int:
    """`yerk setup list`: a line an entry, group by group, state first, as `yerk abilities` lines are; 0. While yerkd.toml does not read, that first and 1:
    an entry whose state hangs on that file is listed as not known."""
    from . import memory
    toml, why = settled(private)
    tab, s = menu(), memory.settings(private, folder, dict(toml.get("memory", {})))
    if why:
        say(f"{words.NOT_DONE} {why}")
    for name in entries(tab):
        try:
            st = state(name, tab[name], private, folder, tab, s)
        except Unread:
            st = State("unread", words.WORKING, words.SETUP_UNKNOWN)
        say(entry_line(name, tab[name], st))
    say(words.SETUP_LIST_END)
    return int(bool(why))


OWN, OWN_HOSTS = "own-browser", "ownBrowserHosts"     # the op that says the list, and its key in web.json's fetch section


class Own(NamedTuple):
    names: list[str]             # the sites, in the file's order, each once
    unread: str = ""             # why web.json could not be read, so the plug-in runs on its defaults; "" when it was
    not_list: bool = False       # ownBrowserHosts is there and no list, which the plug-in reads as none


def site_name(name: str) -> str:
    """A name of the own-browser list as the web plug-in keeps it (util.js siteName): trimmed, lowered, a leading `*.` or `.`
    and a trailing dot dropped."""
    n = name.strip().lower()
    n = n[2:] if n.startswith("*.") else n[1:] if n.startswith(".") else n
    return n[:-1] if n.endswith(".") else n


def own_browser(private: Path) -> Own:
    """The sites on the web plug-in's own-browser list, by name alone: ownBrowserHosts in the fetch section of the private web.json as
    the plug-in reads it (common.mjs readSettings, util.js resolveSettings), each once, a name that is not a string or comes to nothing
    left out; no file, section or list is an empty one. Nothing else of the file, a key, a setting or a value, is read out."""
    def strict(word: str) -> Any:                       # NaN and Infinity, which Python's JSON takes and the plug-in's refuses
        raise ValueError(word)
    try:
        conf = json.loads((private / "web.json").read_text(encoding="utf-8", errors="replace"), parse_constant=strict)
    except FileNotFoundError:
        return Own([])
    except OSError as e:
        return Own([], e.strerror or type(e).__name__)
    except ValueError:
        return Own([], words.SETUP_OWN_NOT_JSON)
    fetch = conf.get("fetch") if isinstance(conf, dict) else None
    hosts = fetch.get(OWN_HOSTS) if isinstance(fetch, dict) else None
    if hosts is None or isinstance(hosts, list):
        return Own(list(dict.fromkeys(n for h in hosts or [] if isinstance(h, str) and (n := site_name(h)))))
    return Own([], not_list=True)


def own_line(own: Own) -> str:
    """The one line `yerk setup own-browser` and the `setup` tool say of the list, state first."""
    W = words
    if own.unread:
        return f"{W.NOT_DONE} " + W.SETUP_OWN_UNREAD.format(why=own.unread)
    if own.not_list:
        return f"{W.WORKING} {W.SETUP_OWN_NOT_LIST}"
    return f"{W.DONE} " + W.SETUP_OWN.format(names=", ".join(own.names)) if own.names else f"{W.NOTHING} {W.SETUP_OWN_NONE}"


def own_list(private: Path, say: Say = print) -> int:
    """`yerk setup own-browser`: the own-browser list's line; 0, or 1 when web.json could not be read."""
    say(own_line(own := own_browser(private)))
    return int(bool(own.unread))


def journal(folder: Path) -> dict[str, Any]:
    """setup.json: each entry's files its on wrote, by path under the private folder, and the config files its on made where
    none was (`made`, which off takes out whole again); never a value. The one record of them, so never an empty one for a bad one."""
    return dict(json_to_change(folder / JOURNAL))


def keep_journal(folder: Path, d: dict[str, Any]) -> None:
    if d:
        folder.mkdir(parents=True, exist_ok=True)
        write_private(folder / JOURNAL, json.dumps(d, indent=1, sort_keys=True) + "\n")
    else:
        (folder / JOURNAL).unlink(missing_ok=True)


def texts(private: Path) -> dict[str, str | None]:
    """Each config file's text: None when it is not there, "" when it is there with no bytes; put keeps the two apart."""
    return {f: (private / f).read_text() if (private / f).is_file() else None for f in FILES}


def zone(localtime: Path | None = None) -> str:
    """The machine's own zone: the name /etc/localtime links to under zoneinfo, UTC when it cannot be read."""
    try:
        m = re.search(r"zoneinfo/(.+)$", os.readlink(localtime or LOCALTIME))
    except OSError:
        return "UTC"
    return m[1] if m else "UTC"


def filled(value: Any, blanks: dict[str, str], quote: bool = False) -> Any:
    """A table's value with its {field} blanks filled; a shell line's each quoted for /bin/sh."""
    if isinstance(value, list):
        return [filled(v, blanks, quote) for v in value]
    if not isinstance(value, str):
        return value
    return re.sub(r"\{(\w+)\}", lambda m: (shlex.quote(blanks[m[1]]) if quote else blanks[m[1]]) if m[1] in blanks else m[0], value)


def marked(name: str, body: str) -> str:
    return addons.mark(name, body, words.SETUP_BEGIN, words.SETUP_END)


def unmarked(text: str, name: str) -> str:
    """`text` without every block between NAME's markers."""
    while (gone := addons.unmark(text, name, words.SETUP_BEGIN, words.SETUP_END)) != text:
        text = gone
    return text


def starts(private: Path, folder: Path, new: dict[str, str | None]) -> tuple[str, str]:
    """("", "") when yerkd's start would take these files, else (the check that refuses, its words): rooms.toml through its
    rooms loader, yerkd.toml through the start's own reading (models, memory, location), the people guard context.walls as
    Yerkd's start calls it, and jobs.toml through tomllib. config.rooms alone runs no people guard."""
    from . import context, location, memory
    from .config import models
    what = "rooms"
    try:
        rs = rooms(private, text=new["rooms.toml"] or "")
        what = "yerkd"
        conf = tomllib.loads(new["yerkd.toml"] or "")
        models(conf)
        mem = memory.settings(private, folder, dict(conf.get("memory", {})), rs, keep=False)      # a look: a running yerkd asks for it too
        location.settings(conf.get("location"), private)
        what = "walls"
        context.walls(private, folder, mem.scope.roots, rs)
        what = "jobs"
        tomllib.loads(new["jobs.toml"] or "")
    except (ValueError, TypeError, AttributeError, KeyError, SystemExit) as e:
        return what, words.no_paths(str(e).removeprefix("rooms.toml: ")) or type(e).__name__
    return "", ""


def asked(name: str, ask: dict[str, Any]) -> str:
    """One ask's value: typed with no echo at a terminal (getpass; a field that is not secret, echoed), else one line of
    stdin. Never an argument, never kept but in the file it is for."""
    prompt = words.SETUP_PROMPT.format(what=ask["what"], name=name)
    if sys.stdin.isatty():
        return getpass.getpass(prompt) if ask.get("secret") else input(prompt)
    return sys.stdin.readline().rstrip("\r\n")


def sync_jobs(private: Path, folder: Path) -> Any:
    """`yerk jobs sync`'s own function: the jobs file to its timers, one removed with its job."""
    from . import jobs
    return jobs.sync(private / jobs.FILE, jobs.Systemd(), jobs.env_for(private, folder))


def jobs_unfit(private: Path) -> str:
    """Why no job is put into the jobs file as it stands (jobs.unfit), "" where one may be."""
    from . import jobs
    return jobs.unfit(private / jobs.FILE, jobs.Systemd())


def trash(folder: Path) -> Path:
    """A trash folder of this undo's own, made here, never another's: the second it runs in (trash/YYYY-MM-DD/HHMMSS), and -1,
    -2 after it when an undo of the same second has that one already; its `setup` inside, for what it moves. Its callers ask
    for it only once they have something to move (put_back, an ability's off, move.undo), so none is left empty."""
    day = folder / "trash" / time.strftime("%Y-%m-%d")
    day.mkdir(parents=True, exist_ok=True)
    at = time.strftime("%H%M%S")
    for n in range(1000):
        with contextlib.suppress(FileExistsError):
            (here := day / (f"{at}-{n}" if n else at)).mkdir()
            return here / "setup"
    raise FileExistsError(f"trash: a thousand undos in second {at}")


def put(private: Path, f: str, text: str | None) -> None:
    """A config file of the private folder written whole with its own mode (0600 when new), "" as a file of no bytes, or
    gone when `text` is None (a file that was not there; off gives None for a file on made, its lines out again)."""
    p = private / f
    if text is None:
        p.unlink(missing_ok=True)
    else:
        write_private(p, text, stat.S_IMODE(p.stat().st_mode) if p.exists() else 0o600)


def senders(text: str, ids: list[Any]) -> str:
    """yerkd.toml's text with [discord] test_senders set to `ids` on its own one line, every other byte kept; the key added
    under [discord]'s header when the table has none (the config tool, which reads the file back after). ValueError: no
    [discord] table."""
    lines, value = text.splitlines(keepends=True), "[" + ", ".join(json.dumps(i) for i in ids) + "]"
    head = next((n for n, x in enumerate(lines) if re.fullmatch(r"\s*\[\s*discord\s*\]\s*(#.*)?", x.rstrip("\r\n"))), None)
    if head is None:
        raise ValueError("no [discord] table")
    end = next((n for n in range(head + 1, len(lines)) if lines[n].lstrip().startswith("[")), len(lines))
    for n in range(head + 1, end):
        if m := re.fullmatch(r"(\s*test_senders\s*=\s*)\[[^\]\n]*\](.*)", lines[n], re.S):
            lines[n] = m[1] + value + m[2]
            return "".join(lines)
    own = lines[head][len(lines[head].rstrip("\r\n")):]          # the header's own line ending, CRLF kept
    lines.insert(head + 1, ("" if own else "\n") + f"test_senders = {value}" + (own or "\n"))
    return "".join(lines)


def wants(entry: dict[str, Any], private: Path, s: Any, name: str = "") -> list[dict[str, Any]]:
    """The asks on would make now, in the entry's order (as turn_on makes them): a secret whose file is not there, and a
    field that fills a yerkd table not there yet; none for an entry NAME whose yerkd tables are the owner's own (on asks
    nothing there). The card asks these in a form; the setup tool refuses an on that has any."""
    if name and own(name, entry, private):
        return []
    tables = bool(entry.get("yerkd")) and not tables_there(private, entry)
    used = set(re.findall(r"\{(\w+)\}", json.dumps(entry.get("yerkd", {})))) if tables else set()
    return [a for a in entry.get("ask", []) if (not abilities.has(secret(a, private, s, entry)) if a.get("secret") else a["field"] in used)]


def groups(private: Path, folder: Path) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """/setup's card from the install as it is now: each group's entries, each (its line, its name, its button: on, off, or
    "" for an entry with no switch)."""
    tab, s = menu(), settings(private, folder)
    out = []
    for g in GROUPS:
        rows = []
        for n in (n for n in entries(tab) if tab[n]["group"] == g):
            st = state(n, tab[n], private, folder, tab, s)
            rows.append((entry_line(n, tab[n], st), n, "" if not switched(tab[n]) else "off" if st.kind == "on" else "on"))
        out.append((g, rows))
    return out


def steps_of(steps: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [s for s, _ in steps]


def turn_on(name: str, entry: dict[str, Any], private: Path, folder: Path, tab: dict[str, dict[str, Any]], s: Any, *, dry: bool,
            room: str, ask: Asker | None, say: Say, sync: Sync, done: dict[str, Any], how: str = "") -> int:
    """On's writes in their order (the ask, allow, yerkd, job, then the sync), each a line; every refusal before any ask or
    write. 0 on (or on already, or dry), 1 a write failed (every file as it was), 2 refused."""
    W = words
    if state(name, entry, private, folder, tab, s).kind == "on":
        say(f"{W.DONE} " + W.SETUP_IS.format(name=name, to="on"))
        return 0
    before = texts(private)
    new = dict(before)
    steps: list[tuple[str, dict[str, Any]]] = []
    keys = [(a, secret(a, private, s, entry)) for a in entry.get("ask", []) if a.get("secret")]
    home = (private / "secrets").resolve()
    if any(p is None or not p.resolve().is_relative_to(home) for a, p in keys if not abilities.has(p)):
        say(f"{W.NOT_DONE} " + W.SETUP_OUTSIDE.format(name=name))
        return 2
    make = [(a, p) for a, p in keys if not abilities.has(p) and p is not None]
    if entry.get("allow"):
        text = before["rooms.toml"] or ""
        if not (server := serving(text)):
            say(f"{W.NOT_DONE} {W.SETUP_NO_SERVER}")
            return 2
        have = [str(t) for t in tomllib.loads(text).get("defaults", {}).get("allow", [])]
        if tools := [f"mcp__{server}__{t}" for t in entry["allow"] if f"mcp__{server}__{t}" not in have]:
            if not (m := addons.ALLOW.search(text)):
                say(f"{W.NOT_DONE} {W.SETUP_NO_SERVER}")
                return 2
            new["rooms.toml"] = text[:m.end()] + marked(name, "".join(f'"{t}",\n' for t in tools)) + text[m.end():]
            steps.append(("allow", {"n": len(tools), "server": server}))
    fields: list[dict[str, Any]] = []
    if entry.get("yerkd") and not tables_there(private, entry):
        if taken := next((t for t in entry["yerkd"] if t in tomllib.loads(before["yerkd.toml"] or "")), ""):
            say(f"{W.NOT_DONE} " + W.SETUP_TABLE_TAKEN.format(file="yerkd.toml", table=taken))
            return 2
        used = set(re.findall(r"\{(\w+)\}", json.dumps(entry["yerkd"])))
        fields = [a for a in entry.get("ask", []) if not a.get("secret") and a["field"] in used]
        steps.append(("yerkd", {"tables": ", ".join(f"[{t}]" for t in entry["yerkd"])}))
    job: dict[str, Any] = {}
    if entry.get("job") and not job_there(private, entry):
        if why := jobs_unfit(private):                        # asked before its own job makes the file one that names a job
            say(f"{W.NOT_DONE} " + W.SETUP_NO_JOBS.format(name=name, to="on", why=why))
            return 2
        if name in tomllib.loads(before["jobs.toml"] or "").get("jobs", {}):
            say(f"{W.NOT_DONE} " + W.SETUP_TABLE_TAKEN.format(file="jobs.toml", table=f"jobs.{name}"))
            return 2
        owners = [n for n, c in rooms(private).items() if str(c.get("privacy", "owner")) == "owner"]
        if room and room not in owners:                       # a job's lines are the owner's: never a room with people's
            say(f"{W.NOT_DONE} " + W.SETUP_NOT_A_ROOM.format(room=room))
            return 2
        if not (room := room or (owners[0] if owners else "")):
            say(f"{W.NOT_DONE} " + W.SETUP_NO_ROOM.format(name=name))
            return 2
        blanks = {"room": room, "tz": zone()}
        job = {k: filled(v, blanks, quote=k == "command") for k, v in entry["job"].items()}
        new["jobs.toml"] = (before["jobs.toml"] or "") + marked(name, addons.tables({name: job}, "jobs."))
        steps.append(("job", {"job": name, "room": room, "tz": blanks["tz"]}))
    def body(values: dict[str, str]) -> str:
        return addons.tables({t: {k: filled(v, values) for k, v in dict(x).items()} for t, x in entry["yerkd"].items()})
    if "yerkd" in steps_of(steps):                             # checked before anything is asked, its blanks held by their names
        new["yerkd.toml"] = (before["yerkd.toml"] or "") + marked(name, body({str(a["field"]): str(a["field"]) for a in fields}))
    if (refused := starts(private, folder, new))[0]:
        say(f"{W.NOT_DONE} " + W.SETUP_START.format(name=name, to="on", file="the files", check=W.SETUP_CHECKS[refused[0]], why=refused[1]))
        return 2
    values: dict[str, str] = {}
    how = how or W.SETUP_SAYS["how_tty" if sys.stdin.isatty() else "how_stdin"]
    for a in [a for a in entry.get("ask", []) if any(a is b for b, _ in make) or any(a is f for f in fields)]:
        if not dry:
            values[str(a["field"])] = (value := (ask or (lambda x: asked(name, x)))(a).strip())
            if not value:
                say(f"{W.NOT_DONE} " + W.SETUP_EMPTY.format(what=a["what"]))
                return 2
        say(W.step(W.SETUP_DO, "ask", dry, what=a["what"], how=how))
    if "yerkd" in steps_of(steps) and not dry:                 # and again with what was typed
        new["yerkd.toml"] = (before["yerkd.toml"] or "") + marked(name, body(values))
    if not dry and (refused := starts(private, folder, new))[0]:
        say(f"{W.NOT_DONE} " + W.SETUP_START.format(name=name, to="on", file="the files", check=W.SETUP_CHECKS[refused[0]], why=refused[1]))
        return 2
    rel = [str(p.resolve().relative_to(private.resolve())) for _, p in make]      # under secrets/, as the check above holds
    written: list[str] = []
    try:
        for (a, p), r in zip(make, rel):
            if not dry:
                p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                write_private(p, values[str(a["field"])] + "\n", 0o600)
                written.append(r)
            say(W.step(W.SETUP_DO, "key", dry, file=r))
        for step, said in steps:
            if not dry:
                put(private, (file := {"allow": "rooms.toml", "yerkd": "yerkd.toml", "job": "jobs.toml"}[step]), new[file])
            say(W.step(W.SETUP_DO, step, dry, **said))
        if job:
            if not dry:
                sync(private, folder)
            say(W.step(W.SETUP_DO, "sync", dry))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        for f in FILES:
            if texts(private)[f] != before[f]:
                put(private, f, before[f])
        for r in written:
            (private / r).unlink(missing_ok=True)
        if job and texts(private)["jobs.toml"] == before["jobs.toml"]:
            with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
                sync(private, folder)
        say(f"{W.NOT_DONE} " + W.SETUP_FAILED.format(step=name, said=W.no_paths(str(e)) or type(e).__name__))
        return 1
    if dry:
        say(f"{W.PLAIN} {W.SETUP_DRY}")
        return 0
    made = [f for f in FILES if before[f] is None and (private / f).is_file()]     # off takes each out whole again
    if written or made:
        j = journal(folder)
        rec: dict[str, Any] = {"files": sorted({*j.get(name, {}).get("files", []), *written})}
        if made := sorted({*j.get(name, {}).get("made", []), *made}):
            rec["made"] = made
        j[name] = rec
        keep_journal(folder, j)
    done["written"] = written
    say(f"{W.DONE} " + W.SETUP_NOW.format(name=name, to="on"))
    return 0


def turn_off(name: str, entry: dict[str, Any], private: Path, folder: Path, tab: dict[str, dict[str, Any]], s: Any, *, dry: bool,
             say: Say, sync: Sync, done: dict[str, Any]) -> int:
    """Off: every block between NAME's markers out of rooms.toml, yerkd.toml and jobs.toml (the sync when a job went),
    each file setup.json records for NAME moved to the state's trash, never deleted, unless an entry that is on asks it
    too (kept, said); a file on did not write, and lines yerk setup did not write, stay. 0 off (or dry), 1 a write failed,
    2 refused."""
    W = words
    before, made = texts(private), set(journal(folder).get(name, {}).get("made", []))
    new = {f: unmarked(t, name) if t is not None else None for f, t in before.items()}
    new = {f: None if f in made and t == "" else t for f, t in new.items()}      # a file on made gone again; one of no bytes stays
    changed = [f for f in FILES if new[f] != before[f]]
    files = [str(f) for f in journal(folder).get(name, {}).get("files", [])]
    if not changed and not files:
        st = state(name, entry, private, folder, tab, s)
        say(f"{W.PLAIN} " + (W.SETUP_NOT_OURS_FILE.format(file="rooms.toml, yerkd.toml or jobs.toml", name=name) if st.kind != "off"
                             else W.SETUP_WAS_OFF.format(name=name)))
        return 0
    if "jobs.toml" in changed and (why := jobs_unfit(private)):
        say(f"{W.NOT_DONE} " + W.SETUP_NO_JOBS.format(name=name, to="off", why=why))
        return 2
    if (refused := starts(private, folder, new))[0]:
        say(f"{W.NOT_DONE} " + W.SETUP_START.format(name=name, to="off", file="the files", check=W.SETUP_CHECKS[refused[0]], why=refused[1]))
        return 2
    keep: dict[str, str] = {}
    for other, e in tab.items():
        if other == name or not any(a.get("secret") for a in e.get("ask", [])) or state(other, e, private, folder, tab, s).kind == "off":
            continue
        theirs = {str(p.resolve()) for a in e["ask"] if a.get("secret") and (p := secret(a, private, s, e)) is not None}
        keep.update({r: other for r in files if str((private / r).resolve()) in theirs and r not in keep})
    lines: dict[str, tuple[str, dict[str, Any]]] = {"rooms.toml": ("unallow", {"n": len(tools_added(new["rooms.toml"] or "", before["rooms.toml"] or "")), "name": name}),
             "yerkd.toml": ("untables", {"tables": ", ".join(f"[{t}]" for t in entry.get("yerkd", {})) or "its tables"}),
             "jobs.toml": ("unjob", {"job": name})}
    moved: list[list[str]] = []
    to: Path | None = None                       # made once a file is moved: a dry run or an off that moves none leaves no folder
    try:
        for f in changed:
            if not dry:
                put(private, f, new[f])
            say(W.step(W.SETUP_DO, lines[f][0], dry, **lines[f][1]))
        if "jobs.toml" in changed:
            if not dry:
                sync(private, folder)
            say(W.step(W.SETUP_DO, "sync", dry))
        for r in files:
            if r in keep:
                say(f"{W.PLAIN} " + W.SETUP_KEPT_FILE.format(file=r, other=keep[r]))
            elif (private / r).exists():
                if not dry:
                    to = to or trash(folder)
                    (to / r).parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(private / r, to / r)
                    moved.append([r, str(to / r)])
                say(W.step(W.SETUP_DO, "trash", dry, file=r))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        for f in FILES:
            if texts(private)[f] != before[f]:
                put(private, f, before[f])
        for r, there in moved:
            shutil.move(there, private / r)
        say(f"{W.NOT_DONE} " + W.SETUP_FAILED.format(step=name, said=W.no_paths(str(e)) or type(e).__name__))
        return 1
    if dry:
        say(f"{W.PLAIN} {W.SETUP_DRY}")
        return 0
    j = journal(folder)
    j.pop(name, None)
    keep_journal(folder, j)
    done["moved"] = moved
    say(f"{W.DONE} " + W.SETUP_NOW.format(name=name, to="off"))
    return 0


def switch(name: str, to: bool, private: Path, folder: Path, *, dry: bool = False, room: str = "", restart: bool = True,
           ask: Asker | None = None, run: addons.Run = subprocess.run, say: Say = print, sync: Sync = sync_jobs, how: str = "") -> int:
    """`yerk setup on NAME` (`to` true) and `off NAME`, the card's tap and the setup tool, one road: refused on the example layer, for a name with no
    entry or no switch, an on while an entry it requires is off, an off while one that is on requires it (browser is on and off above). Then the
    restart, at once, when a file yerkd reads changed (`restart` false: said, for by hand). 0 done, 1 a step failed, every file as it was, 2 refused."""
    W, tab = words, menu()
    if private.resolve() == EXAMPLE_PRIVATE.resolve():
        say(f"{W.NOT_DONE} {W.NO_LAYER}")
        return 2
    if name not in entries(tab):
        say(f"{W.NOT_DONE} " + W.SETUP_NAMES.format(names=", ".join(entries(tab))))
        return 2
    entry, s = tab[name], settings(private, folder)
    if not switched(entry):
        say(f"{W.NOT_DONE} " + W.SETUP_HAS_NO_SWITCH.format(name=name, why=reason(entry)))
        return 2
    if mine := own(name, entry, private):                      # the owner's own tables: read as they are, never written or taken out
        tables = both([f"[{t}]" for t in mine])
        if not to:
            say(f"{W.PLAIN} " + W.SETUP_NOT_OURS_TABLE.format(file="yerkd.toml", tables=tables, name=name))
            return 0
        if state(name, entry, private, folder, tab, s).kind == "on":
            say(f"{W.DONE} " + W.SETUP_OWN_ON.format(name=name, file="yerkd.toml", tables=tables))
            return 0
        say(f"{W.NOT_DONE} " + W.SETUP_TABLE_TAKEN.format(file="yerkd.toml", table=mine[0]))
        return 2
    if to and (other := next((r for r in entry.get("requires", []) if r in tab and not met(r, tab, private, folder, s)), "")):
        say(f"{W.NOT_DONE} " + W.SETUP_REQUIRES.format(name=name, other=other))
        return 2
    if not to and (other := next((n for n in entries(tab) if name in tab[n].get("requires", [])
                                  and state(n, tab[n], private, folder, tab, s).kind != "off"), "")):
        say(f"{W.NOT_DONE} " + W.SETUP_REQUIRED.format(name=name, other=other))
        return 2
    before, was = texts(private), journal(folder).get(name)
    done: dict[str, Any] = {"written": [], "moved": []}
    if name == "browser":                                      # 47.1's on and off; its restart line is the road's below
        hand = f"{W.DONE} {W.SETUP_RESTART}"
        but_hand: Say = (lambda x: None if x == hand else say(x)) if restart and not dry else say
        code = on(private, folder, dry, run=run, say=but_hand) if to else off(private, folder, dry, say=but_hand)
        if not restart:                                        # its own last line said to restart yerkd by hand
            return code
    else:
        code = (turn_on(name, entry, private, folder, tab, s, dry=dry, room=room, ask=ask, say=say, sync=sync, done=done, how=how) if to
                else turn_off(name, entry, private, folder, tab, s, dry=dry, say=say, sync=sync, done=done))
    after = texts(private)
    if code or dry or after == before and not done["written"] and not done["moved"]:
        return code
    if all(after[f] == before[f] for f in ("rooms.toml", "yerkd.toml")):
        say(f"{W.PLAIN} " + W.SETUP_NO_RESTART.format(name=name))
        return code
    by_hand = W.SETUP_RESTART if name == "browser" and to else W.SETUP_BY_HAND.format(name=name, to="on" if to else "off")
    if not restart:
        say(f"{W.DONE} {by_hand}")
        return code
    change = {"name": name, "op": "on" if to else "off", "texts": before, "journal": was, **done}
    say(restarting(private, folder, change, by_hand))
    return code


def waits(folder: Path) -> dict[str, Any]:
    """setup-restart.json: the unit a waiting restart restarts, the changes it takes back if yerkd gives no status after, when the
    newest of them was asked for (`last`), `asked`, each room that asked for one of them and when, and, only while its run restarts yerkd,
    `goes`: when. Who reads it to write it again holds its lock (jobs.locked)."""
    d = kept_json(folder / WAITS)
    return d if isinstance(d.get("changes"), list) else {}


def keep_waits(folder: Path, d: dict[str, Any]) -> None:
    if d.get("changes"):
        write_private(folder / WAITS, json.dumps(d) + "\n")
    else:
        (folder / WAITS).unlink(missing_ok=True)


def told(folder: Path, changes: list[dict[str, Any]], line: str) -> None:
    """config-told.json (0600): `line` kept for each room that asked one of `changes` (the config tool's `room` on a change),
    which yerkd says there (Yerkd.say_told) at its next start, or at once where it runs on (tell_now), and then removes; a change of no room keeps nothing."""
    if asked := list(dict.fromkeys(str(c["room"]) for c in changes if c.get("room"))):
        from .jobs import locked
        with locked(folder / TOLD):                       # another process than the yerkd that says them
            write_private(folder / TOLD, json.dumps([*told_lines(folder), *({"room": r, "line": line} for r in asked)]) + "\n")


def told_lines(folder: Path) -> list[dict[str, str]]:
    return [x for x in json_to_change(folder / TOLD, list) if isinstance(x, dict) and isinstance(x.get("room"), str) and isinstance(x.get("line"), str)]


def untold(folder: Path, said: dict[str, str]) -> None:
    """One line of config-told.json taken out once it was said, the file gone with its last; a line kept there meanwhile stays."""
    from .jobs import locked
    with locked(folder / TOLD):
        rows = told_lines(folder)
        if said in rows:
            rows.remove(said)
        if rows:
            write_private(folder / TOLD, json.dumps(rows) + "\n")
        else:
            (folder / TOLD).unlink(missing_ok=True)


def tell_now(folder: Path) -> None:
    """The lines kept for rooms (told) said by the yerkd that runs on, now and once (Yerkd.say_told). One that does not answer has them for its next start."""
    from .jobs import post_control
    if (folder / TOLD).exists():
        with contextlib.suppress(Exception):      # whatever came of it, a line not said is on file yet
            post_control(folder, {"told": True}, 10)


def begin(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """The waiting run started outside yerkd's own control group (its stand-in in a test)."""
    return subprocess.run(argv, capture_output=True, text=True, timeout=60)


def yerk_argv() -> list[str]:
    """This checkout's own `yerk`: the one beside the Python that runs this, else that Python on the package."""
    exe = Path(sys.executable).parent / "yerk"
    return [str(exe)] if exe.is_file() else [sys.executable, "-m", "yerk_ai.cli"]


def own_stop(folder: Path, began: float) -> dict[str, float]:
    """The rooms (asked_by) whose own ask a stop is that comes now to the yerkd which began at `began`: the waiting record's, once its run has written
    there that it restarts yerkd (`goes`). None for any other stop, a deploy's or a person's, however long that restart has waited."""
    rec = waits(folder)
    at = rec.get("goes")
    return asked_by(rec) if isinstance(at, (int, float)) and at > began and abs(time.time() - at) < GOES else {}


def left(folder: Path) -> None:
    """At yerkd's start: the record of a waiting restart whose run is no more (the machine went down in its wait) closed. This start has read what its changes
    wrote, so each room that asked is told that it is in (told). One whose run still waits stays, and so does one systemd says nothing about."""
    from .jobs import locked
    with locked(folder / WAITS):
        if (changes := waits(folder).get("changes")) and deploy.Systemd(UNIT).gone():
            told(folder, changes, f"{words.DONE} {words.SETUP_LEFT}")
            keep_waits(folder, {})


def asked_by(rec: dict[str, Any]) -> dict[str, float]:
    """The rooms that asked for a change the waiting record `rec` restarts for, each with the time of its first ask (0.0 for one
    the record gives none): the rooms whose running turn the restart waits for (restart), and whose own asks its stop counts
    (own_stop)."""
    at = rec.get("asked") if isinstance(rec.get("asked"), dict) else {}      # a record of any shape: a stop reads this
    return {**{str(c["room"]): 0.0 for c in rec.get("changes", []) if isinstance(c, dict) and c.get("room")},
            **{str(r): float(t) for r, t in dict(at or {}).items() if isinstance(t, (int, float))}}


def held(hold: deploy.Waits, folder: Path, room: str, when: str = "") -> str:
    """When a restart asked for now by `room` ("" for none) comes: `when` as it is with neither [deploy] wait_rooms nor not_between set, else what of
    them holds it, and until when at the latest. A run is never said whose: a room with people may read the line."""
    rooms = bool(hold.rooms and hold.most)
    if hold.unread or not (rooms or hold.spans):
        return when
    now, running = time.time(), (status.ask(folder) or {}).get("rooms", []) if rooms else []
    span = hold.span(now)
    kind = ("both" if rooms else "hours") if span else "run" if hold.turn(running) else "none" if when else "by"
    return words.SETUP_HELD[kind].format(when=when, span=span, at=hold.clock(max(hold.latest(now), now + ASKED if room else now), now))


def unread(hold: deploy.Waits) -> str:
    """Why no restart goes on [deploy] settings that do not read, as a deploy is refused on them; "" when they do."""
    return "; ".join(f"{words.SETTING_UNREAD.format(key=k)}, {why}" for k, why in hold.unread)


def restarting(private: Path, folder: Path, change: dict[str, Any], by_hand: str) -> str:
    """One road for the terminal and the card: the unit running this install's yerkd found from its pid (never by a name), then `yerk setup restart` as a transient
    unit, which restarts it as soon as nothing holds it; one runs at a time, a second change joining its list with its `room` and the time of the ask. The one
    line said, with what it waits for (held). None on files a deploy would not restart onto (unfit): what this change wrote is taken back where it alone is why."""
    W, room = words, str(change.get("room") or "")
    if why := unfit(private, folder):             # before all else: one that waits gives up on it, and one by hand would leave no yerkd
        now = {} if start_files(private)[1] else must(private)
        if (was := {f: str(dict(change.get("texts", {})).get(f, t) or "") for f, t in now.items()}) != now and not refused(private, folder, was)[0]:
            gone = channel_line(put_back(private, folder, [change]))
            return f"{W.NOT_DONE} " + W.SETUP_NO_START_BACK.format(why=why, op=change["op"], name=change["name"]) + (f"; {gone}" if gone else "")
        return f"{W.NOT_DONE} " + W.SETUP_NO_START.format(why=why)
    if not status.alive(folder):
        return f"{W.PLAIN} " + W.SETUP_NOT_RUNNING.format(name=change["name"])
    if not (unit := deploy.unit_of(folder)):
        return f"{W.DONE} {by_hand}"
    from .jobs import locked
    hold = deploy.Waits(start_files(private)[0])
    with locked(folder / WAITS):                  # its run may be at its end: once that took the record away, nothing waits
        if (rec := waits(folder)) and (run := deploy.Systemd(UNIT)).active():
            keep_waits(folder, {**rec, "changes": [*rec["changes"], change], "last": time.time(), "asked": {**({room: time.time()} if room else {}), **(rec.get("asked") or {})}})
            comes = held(hold, folder, room)
            return f"{W.DONE} " + W.SETUP_WAITING.format(name=change["name"], to=change["op"]) + (W.SETUP_COMES.format(when=comes) if comes else "")
        if rec and run.gone():                    # its run is no more and yerkd runs on: closed so, before this ask writes its own
            told(folder, rec["changes"], f"{W.PLAIN} {W.SETUP_DIED}")
            keep_waits(folder, {})
        elif rec.get("changes"):                  # its run may go yet: a record is never written over on no word of it
            return f"{W.NOT_DONE} " + W.SETUP_NOT_STARTED.format(why=W.SETUP_NO_WORD)
    tell_now(folder)
    if why := unread(hold):                       # never a run cut by a setting nobody could read
        return f"{W.NOT_DONE} " + W.SETUP_NOT_STARTED.format(why=why)
    when = held(hold, folder, room, W.SETUP_WHEN[bool(room)].format(most=W.span(ASKED)))
    keep_waits(folder, {"unit": unit, "changes": [change], "last": time.time(), "asked": {room: time.time()} if room else {}})
    argv = ["systemd-run", "--user", "--collect", "--unit", UNIT, "--", *yerk_argv(), "setup", "restart",
            "--private", str(private.resolve()), "--state", str(folder.resolve())]
    try:
        r = begin(argv)
        why = "" if r.returncode == 0 else (failed(r) or f"exit {r.returncode}")
    except (OSError, subprocess.SubprocessError) as e:
        why = str(e) or type(e).__name__
    if why:
        keep_waits(folder, {})
        return f"{W.NOT_DONE} " + W.SETUP_NOT_STARTED.format(why=W.no_paths(why))
    return f"{W.DONE} " + W.SETUP_AT_ONCE.format(when=when, name=change["name"], to=change["op"])


def put_back(private: Path, folder: Path, changes: list[dict[str, Any]], sync: Sync = sync_jobs) -> dict[str, str]:
    """What each change wrote taken back, the last first: rooms.toml, yerkd.toml and jobs.toml byte for byte as before it, the files its on wrote to
    the trash, those its off moved there back, setup.json's line as it was; then the jobs' sync when jobs.toml moved. Last, once every file is back,
    the channel of a change the new_room tool made, deleted while nobody has written in it (move.unmake): "deleted", "written" or "kept"."""
    synced = False
    for c in reversed(changes):
        for f, text in dict(c.get("texts", {})).items():
            if f in FILES and texts(private)[f] != text:
                put(private, f, text)
                synced = synced or f == "jobs.toml"
        to: Path | None = None
        for r in c.get("written", []):
            if (private / r).exists():
                to = to or trash(folder)
                (to / r).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(private / r, to / r)
        for r, there in c.get("moved", []):
            if Path(there).exists() and not (private / r).exists():
                shutil.move(there, private / r)
        j = journal(folder)
        j.pop(str(c["name"]), None)
        keep_journal(folder, {**j, **({str(c["name"]): c["journal"]} if c.get("journal") else {})})
    if synced:
        with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
            sync(private, folder)
    return {str(c["name"]): unmade(private, str(c["channel"])) for c in changes if c.get("channel")}


def unmade(private: Path, cid: str) -> str:
    """A new room's channel taken back (move.unmake) from this thread, which runs no loop: "kept" for any fault on the way."""
    from .move import unmake                     # late: move reads this module (trash), and discord.py is heavy to import
    try:
        return asyncio.run(unmake(private, cid))
    except Exception:
        return "kept"


def channel_line(gone: dict[str, str]) -> str:
    """What became of each channel a put-back took back (put_back's answer), by its room's name; "" with none."""
    return "; ".join(words.PUT_BACK_CHANNEL[what].format(room=name) for name, what in gone.items())


def answered(folder: Path, wait: float, sleep: Callable[[float], None]) -> bool:
    """yerkd gives its status within `wait` seconds, as the deploy's proof asks it."""
    end = time.monotonic() + wait
    while True:
        if status.alive(folder) and status.ask(folder) is not None:
            return True
        if time.monotonic() >= end:
            return False
        sleep(2.0)


def renewed(folder: Path, wait: float, sleep: Callable[[float], None]) -> bool:
    """Another restart came as this one's wait ended, a deploy's that the same run or hours held: yerkd, given `wait` seconds to answer, began within
    the last minute and after the newest change was asked for, so it has them all."""
    if not (last := waits(folder).get("last")) or not (status.alive(folder) or answered(folder, wait, sleep)):
        return False
    return float((status.ask(folder) or {}).get("started") or 0) > max(float(last), time.time() - 60)


def restart(private: Path, folder: Path, say: Say = print, sleep: Callable[[float], None] = time.sleep, sync: Sync = sync_jobs,
            proof: float = 60.0) -> int:
    """`yerk setup restart`, the waiting run's own action: the unit restarted once nothing that holds a deploy's holds it (deploy.Waits, and a full index
    rebuild up to [deploy] cap_minutes) nor the turn of a room that asked for a change (ASKED seconds at most). No answer in `proof` seconds: every
    change it waited for taken back (put_back), the unit restarted once more. 0 restarted, 1 put back or gave up."""
    from .jobs import locked
    W = words
    if not waits(folder).get("changes"):
        say(f"{W.PLAIN} {W.SETUP_NONE_WAITS}")
        return 0
    began, look = time.time(), functools.partial(deploy.quiet, folder, status.ask)

    def in_turn() -> bool:
        """A room that asked is still in a turn, inside its minute (a record with no time of its ask: from this run's start)."""
        near = {r for r, at in asked_by(waits(folder)).items() if abs(time.time() - (at or began)) < ASKED}
        return bool(near) and any(r.get("busy") and r["room"] in near for r in (status.ask(folder) or {}).get("rooms", []))
    while (rec := waits(folder)).get("changes"):
        toml, why = start_files(private)[0], unfit(private, folder)
        sd, hold = deploy.Systemd(str(rec.get("unit", ""))), deploy.Waits(toml)          # each restart on counts of its own
        cap, why = float(dict(toml.get("deploy", {})).get("cap_minutes", 60)) * 60, why or unread(hold)
        while not why and not (why := hold.wait(look, cap, sleep, W.WAITS_SETTING, say)) and in_turn():
            sleep(1.0)
        secs = hold.spent["rebuild"]
        if off := unfit(private, folder):       # broken while it waited: yerkd runs on, never ended for a start that cannot come
            why, secs = off, sum(hold.spent.values())
        if why:
            line = f"{W.PLAIN} " + W.SETUP_GAVE_UP.format(cap=W.span(secs), why=why.removeprefix(W.PLAIN).strip())
            told(folder, waits(folder).get("changes", []), line)
            keep_waits(folder, {})
            tell_now(folder)                     # its next start may be days away
            say(line)
            return 1
        n, asks = len(done := (rec := waits(folder)).get("changes", [])), asked_by(rec)
        if not (waited := any(hold.waited.values())) or not renewed(folder, proof, sleep):
            with locked(folder / WAITS):
                if rec := waits(folder):
                    keep_waits(folder, {**rec, "goes": time.time()})      # the stop that comes now is this restart's (own_stop)
            sd.restart()
        if answered(folder, proof, sleep):
            took = W.span(hold.spent["span"] + hold.spent["rooms"])
            line = f"{W.DONE} " + W.SETUP_RESTARTED.format(unit=sd.unit)
            line += (W.SETUP_CUT if hold.over else W.SETUP_WAITED).format(took=took) if waited or hold.over else ""
            told(folder, done, line)
            say(line)
            with locked(folder / WAITS):                  # and whose asks this one was
                if rec := waits(folder):
                    keep_waits(folder, {**rec, "changes": rec["changes"][n:], "asked": {r: at for r, at in asked_by(rec).items() if r not in asks}, "goes": 0})
            continue
        changes = waits(folder).get("changes", [])
        gone = channel_line(put_back(private, folder, changes, sync))  # a restart is never left standing on files yerkd will not start with
        line = f"{W.NOT_DONE} " + W.SETUP_PUT_BACK.format(unit=sd.unit, s=f"{proof:g}", names=both([f"{c['op']} {c['name']}" for c in changes]))
        line += f"; {gone}" if gone else ""
        told(folder, changes, line)
        keep_waits(folder, {})
        sd.restart()
        say(line)
        return 1
    return 0
