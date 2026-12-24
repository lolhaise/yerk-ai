"""A live page: a room as a browser tab where you write a program and its tests, draw on them and talk with the room, served by yerkd's local web server.

- A room with `page = true` in rooms.toml has one page at /page on yerkd's port, opened at the address
  `yerk room page NAME` prints. The room and its key ride in the address's fragment, which a browser never sends, and
  every call the page makes carries the key in the x-yerk-secret header: one key a room, a 0600 file in the state
  folder's secrets/pages/, which no room reads and no worker sees. It opens that room's page routes and nothing else, and
  no other secret opens them.
- What the owner does on the page reaches the room as the owner's messages, folded into a running turn as a Discord
  message is (Room.submit): each keystroke lands at once in the room's work/page/events.jsonl (the span it changed, a
  line each) and the program and its tests in work/page/, for the room to Read mid-turn; a stroke drawn on the page, a
  line said, the timer's end or a stall goes at once as a message, and typing goes as one message once QUIET seconds pass
  with none (the change since the last message as a diff, and the tests' newest result). Each message's words are kept
  beside the key (said_file) until its turn ends, so one a restart cuts is answered after it, as a Discord message is.
- The tests run with no model call: the program and its unittest file in a fresh folder under `python3 -I`, capped in
  CPU, memory and wall clock (RUN_SECONDS), one run at a time a room, inside bubblewrap (sandbox): no network, no home,
  state or private folder, nothing writable but the run's own folder, a PID namespace of its own that dies with the run.
  The room's `page` tool hands it code too, so it is code a model wrote: with no bwrap that starts, nothing runs and the
  run says so. The result goes back to the page at once and rides in the next message.
- What the room says renders on the page's chat, a pane of its own beside the program, beside what the owner said there
  (a line in its say box, or a # comment line typed in the program, which also reaches the room as said), each line
  time-stamped and read the way Discord reads a message (rich), the newest LINES_KEPT kept in work/page/ across a
  restart: its replies, its notices and its sends to itself (Mirror), and what the `page` tool draws: a new program or tests, marks on lines (a highlight, an arrow, each with a note), a one-line hint,
  the bar (labels and values, a countdown) and the stall wait. A tab that opens or reconnects gets the whole state first.
- The talk can live in the program instead (talk): the room's lines that answer what was said on the page (answers_page)
  show in its coloured editor as bubbles between the rows, under the line they were asked from, never in solution.py
  (_bubble): a # line the owner said, a line asked about (Ctrl+Enter or its number: ask) or a red test's tile, its def line
  in the tests; with the chat closed (by its button, or by the room's `page` tool, `chat`, on every open tab at once)
  every answer to the page does, under the # line said last when its message named none (fallback), and a line from any
  other thread (a Discord message's answer, a job's post) stays on the chat alone. A typing mark shows under that line
  from the send until the turn's reply, notice or silent end lands (ended); each bubble moves with its line as the owner
  types (moved) or the room draws (kept_lines), the newest BUBBLES_KEPT in talk.json, put away on every tab by its x.
  A # line ended with Enter goes at once, and blank tests run the program alone, its prints shown large and said to the room.
- On the owner's ask the room's `page` tool turns its page on with no restart (Yerkd.page_switch) and yerkd opens it on
  the owner's screen with the box's own opener (opener): the address it opens holds a one-time ticket, never the key,
  since an opener's command line is readable by every local user (/proc); the page trades the ticket once, within
  TICKET_SECONDS, for its room and key (redeem), so nobody pastes the address and no room ever holds it. With `where`
  mac it opens on the Mac instead (mac): ssh to it runs `open` there on the address as the Mac reaches yerkd,
  handed on ssh's stdin, so not even the ticket is on a command line. A tab keeps its room and key in its own session
  storage (gone when the tab closes), so a reload of a page whose address bar lost them opens it again.
- yerkd serves the page's routes, and nothing else (mcp_server.Guard), on the box's tailnet or LAN address too, on yerkd's
  port (bind), when [page] listen names one, else on the box's own tailnet address when it has one (tailnet), so the
  owner's Mac and phone open it, and the address `yerk room page` prints and the Mac's open carry that host (reach), the
  key still only in the fragment; listen naming loopback keeps it on loopback alone. The Mac is [page] mac, else
  [imessage] host, else the one an owner room's add-on reaches by ssh (addon_mac: the hands plug-in's mac.json).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import difflib
import errno
import functools
import grp
import hmac
import ipaddress
import json
import logging
import os
import pwd
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Iterable
from urllib.parse import urlencode, urlsplit

from .. import nolink, words
from ..config import audience, read_secret, write_private
from ..ledger import OPEN, Ledger
from ..room import Inbound, Room

log = logging.getLogger("yerk.page")
HTML = Path(__file__).with_name("page.html")
PATH = "/page"           # the page itself: no key, no room, no data; its calls go under PATH + "/"
CHANNEL = "page"         # the ledger's channel for a page's messages: one a restart cut is Discord's recover's to take up
QUIET = 1.5              # seconds with no keystroke before the typing goes to the room as one message
RUN_SECONDS = 10         # a test run's wall clock, and its CPU seconds
RUN_MEMORY = 1 << 30     # a test run's address space, in bytes
OUTPUT_MAX = 4000        # characters of what a run printed that come back
PRINTED = 1000           # characters of what a run printed, its end, that the room reads in the next message
TEXT_MAX = 100_000      # characters of a program or its tests the page may send, and of a chat line, either side's
DIFF_LINES = 60          # lines of the change one message carries, and # comments said; the whole program is in work/page/
LINES_KEPT = 200         # the chat's newest lines, the owner's and the room's, a tab shows when it opens
BUBBLES_KEPT = 100       # the room's newest bubbles in the editors (talk), kept in talk.json, and the page messages' anchors
POINTS_MAX = 400         # points of one stroke kept in the events file
NOTE_MAX = 200           # characters of a mark's note or the hint
TICKET_SECONDS = 60       # a one-time address opened on the owner's screen is good this long, and once
OPEN_SECONDS = 15         # an opener's wall clock: it hands the address to the browser and ends (ssh to the Mac too)
# the Mac's opener: ssh to it, its script on stdin (as the hands plug-in's mac tool runs one), so the one-time address is on
# no command line of the box's, where every local user reads it (/proc); `open` there hands it to the Mac's default browser
MAC_SSH = ("ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10")
MAC_OPEN = "open {url}\n"
# with neither key set, the Mac an owner room's add-on reaches by ssh: `ssh` in the file of this name beside its server's
# script (the hands plug-in's, its mac tool's host), a host or user@host, never an option; the box's own tailnet address,
# as tailscale itself prints it, for the page's routes beside loopback
MAC_FILE = "mac.json"
SSH_HOST = re.compile(r"(?:[\w.-]+@)?\w[\w.-]*", re.ASCII)
TAILSCALE_IP = ("tailscale", "ip", "-4")
# [page] listen's socket binds before its address is up (tailscale at boot), so the page is there once it is: IP_FREEBIND,
# Linux's 15, which some Pythons do not name; the tailnet's own ranges, encrypted end to end, where a LAN carries it plain
FREEBIND = getattr(socket, "IP_FREEBIND", 15 if sys.platform == "linux" else 0)
TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
# Windows' own opener under WSL (a Windows browser reaches the box's local address): it hands the address whole to the
# default browser, where cmd.exe's start would split it at its `&`
WSL_OPEN = ("/mnt/c/Windows/System32/rundll32.exe", "url.dll,FileProtocolHandler")
# a screen the owner names (the `page` tool's `screen`, else [page] screen): one of the PC's monitors, by its place from the
# left (middle: the centre one, of an even count the one right of it, so a third screen asleep, which Windows can drop,
# leaves the owner's middle one the same) or its number counted so, that an open under WSL puts the page on (place) in a
# window of its own of the default
# browser, maximized there and raised above the rest without the focus, the display woken by a still mouse event (no
# click, no key, the pointer unmoved); then the open waits for the tab itself to say it painted (painted). The script is
# Windows PowerShell's encoded command, its address, screen and room in its environment (WSLENV), never a command line.
# A room's file goes the same way (the `show` tool): its Windows path for the address, and the browser's new window, whose
# title is the file's own, found by its process
SCREENS = ("left", "middle", "right", "primary")
# what the `show` tool opens on the owner's screen: a type a browser shows itself, so nothing is ever run there (a script,
# a program, a shortcut, an Office file with its macros); a document goes through `render` to a PDF first
SHOWN = frozenset((".html", ".htm", ".pdf", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".avif", ".txt", ".json",
                   ".mp4", ".webm", ".mp3", ".wav", ".ogg"))
# the whole path `show` hands the placing script or an opener (its Windows one under WSL), the room's own names in it: a to
# z, digits, spaces and . _ - ( ) between its slashes, nothing a command reads as code; wslview, the box's opener under WSL
# with wslu, puts it inside PowerShell's double quotes (`Start "<path>"`), where a $( ) or a backtick runs and a curly quote
# ends them, and wslpath -w hands those, %, & and ; on unchanged (PR 77's cold read)
PLAIN = re.compile(r"[\w .()/\\-]+", re.ASCII)
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
PLACE_SECONDS = 40        # the placing script's wall clock: PowerShell's start, the browser, its window (it waits 15 s for it)
PAINT_SECONDS = 10        # how long a placed open waits for its tab to say it painted
PLACE_PS1 = r"""$ErrorActionPreference = 'Stop'
function Say($h) { [Console]::Out.WriteLine((ConvertTo-Json $h -Compress)) }
$opened = $false
try {
Add-Type -TypeDefinition @'
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text;
public static class YerkScreen {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [StructLayout(LayoutKind.Sequential)] public struct INFO { public int Size; public RECT Mon, Work; public uint Flags; }
  public delegate bool MonProc(IntPtr m, IntPtr dc, ref RECT r, IntPtr d);
  public delegate bool WinProc(IntPtr h, IntPtr d);
  [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr c);
  [DllImport("user32.dll")] public static extern bool EnumDisplayMonitors(IntPtr dc, IntPtr clip, MonProc f, IntPtr d);
  [DllImport("user32.dll")] public static extern bool GetMonitorInfo(IntPtr m, ref INFO i);
  [DllImport("user32.dll")] public static extern bool EnumWindows(WinProc f, IntPtr d);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int how);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int ht, uint f);
  [DllImport("user32.dll")] public static extern IntPtr MonitorFromWindow(IntPtr h, uint f);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  public static int Pid(IntPtr h) { uint p; GetWindowThreadProcessId(h, out p); return (int)p; }
  [DllImport("user32.dll")] public static extern IntPtr OpenInputDesktop(uint f, bool inherit, uint access);
  [DllImport("user32.dll")] public static extern bool CloseDesktop(IntPtr d);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, uint data, UIntPtr extra);
  [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);
  public static List<long[]> Screens() {
    var all = new List<long[]>();
    EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, delegate(IntPtr m, IntPtr dc, ref RECT r, IntPtr d) {
      var i = new INFO(); i.Size = Marshal.SizeOf(typeof(INFO));
      if (GetMonitorInfo(m, ref i)) all.Add(new long[] { i.Mon.L, i.Mon.T, i.Mon.R - i.Mon.L, i.Mon.B - i.Mon.T,
        i.Work.L, i.Work.T, i.Work.R - i.Work.L, i.Work.B - i.Work.T, i.Flags & 1, m.ToInt64() });
      return true; }, IntPtr.Zero);
    all.Sort((a, b) => a[0] != b[0] ? a[0].CompareTo(b[0]) : a[1].CompareTo(b[1]));
    return all;
  }
  public static Dictionary<long, string> Windows() {
    var all = new Dictionary<long, string>();
    EnumWindows(delegate(IntPtr h, IntPtr d) {
      if (IsWindowVisible(h)) { var s = new StringBuilder(512); GetWindowText(h, s, 512); all[h.ToInt64()] = s.ToString(); }
      return true; }, IntPtr.Zero);
    return all;
  }
}
'@
try { [void][YerkScreen]::SetProcessDpiAwarenessContext([IntPtr]::new(-4)) } catch { }
$url, $want = $env:YERK_PAGE_URL, $env:YERK_PAGE_SCREEN
$all = [YerkScreen]::Screens(); $n = $all.Count; $i = -1
if ($want -eq 'left') { $i = 0 } elseif ($want -eq 'right') { $i = $n - 1 }
elseif ($want -eq 'middle') { $i = [int][math]::Floor($n / 2) }
elseif ($want -eq 'primary') { for ($k = 0; $k -lt $n; $k++) { if ($all[$k][8] -eq 1) { $i = $k } } }
elseif ($want -match '^[1-9]$') { $i = [int]$want - 1 }
if ($i -lt 0 -or $i -ge $n) { Say @{ ok = $false; error = 'screen'; of = $n; opened = $false }; exit 0 }
$s = $all[$i]
$desk = [YerkScreen]::OpenInputDesktop(0, $false, 1); $locked = $desk -eq [IntPtr]::Zero
if (-not $locked) { [void][YerkScreen]::CloseDesktop($desk) }
[void][YerkScreen]::SetThreadExecutionState(2)
[YerkScreen]::mouse_event(1, 0, 0, 0, [UIntPtr]::Zero)
$prog = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice' -ErrorAction SilentlyContinue).ProgId
$cmd = if ($prog) { (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\$prog\shell\open\command" -ErrorAction SilentlyContinue).'(default)' } else { '' }
$exe = if ($cmd -match '^\s*"([^"]+)"') { $Matches[1] } elseif ($cmd -match '^\s*(\S+)') { $Matches[1] } else { '' }
$name = if ($exe) { [IO.Path]::GetFileNameWithoutExtension($exe).ToLower() } else { '' }
$flag = if ($name -eq 'firefox') { '-new-window' } elseif ($name -in 'chrome', 'msedge', 'brave', 'vivaldi', 'opera', 'chromium') { '--new-window' } else { '' }
if (-not $flag -or -not (Test-Path -LiteralPath $exe)) { Say @{ ok = $false; error = 'browser'; opened = $false }; exit 0 }
$before = [YerkScreen]::Windows()
Start-Process -FilePath $exe -ArgumentList @($flag, ('"' + $url + '"')); $opened = $true
$h = [IntPtr]::Zero
for ($t = 0; $t -lt 60 -and $h -eq [IntPtr]::Zero; $t++) {
  Start-Sleep -Milliseconds 250; $now = [YerkScreen]::Windows()
  foreach ($k in $now.Keys) { if (-not $before.ContainsKey($k) -and $(if ($env:YERK_PAGE_FILE) { $now[$k] -and (Get-Process -Id ([YerkScreen]::Pid([IntPtr]::new($k))) -ErrorAction SilentlyContinue).ProcessName -eq $name }
    else { $now[$k].StartsWith($env:YERK_PAGE_ROOM + ': Yerk page') -or $now[$k].StartsWith('Yerk page') })) { $h = [IntPtr]::new($k) } }
}
if ($h -eq [IntPtr]::Zero) { Say @{ ok = $false; error = 'window'; opened = $true }; exit 0 }
[void][YerkScreen]::ShowWindow($h, 4)
[void][YerkScreen]::SetWindowPos($h, [IntPtr]::Zero, $s[4], $s[5], $s[6], $s[7], 0x14)
[void][YerkScreen]::ShowWindow($h, 3)
foreach ($z in -1, -2) { [void][YerkScreen]::SetWindowPos($h, [IntPtr]::new($z), 0, 0, 0, 0, 0x53) }
$on = [YerkScreen]::MonitorFromWindow($h, 2).ToInt64() -eq $s[9]
Say @{ ok = $on; error = $(if ($on) { '' } else { 'moved' }); n = $i + 1; of = $n; x = $s[0]; y = $s[1]; w = $s[2]; h = $s[3]; locked = $locked; opened = $true }
} catch { Say @{ ok = $false; error = 'failed'; why = $_.Exception.Message; opened = $opened } }
"""
PROGRAM, TESTS, CHAT, TALK = "solution.py", "test_solution.py", "chat.json", "talk.json"
MARKS, CHATS = ("highlight", "arrow"), ("open", "closed")
# the bar as a scoreboard, read from the room's words alone (cell): a rank's tiers, low to high, each its colour on the
# page (.tier-NAME in page.html); the labels whose value is a rank; a division after a tier; a number and a short unit
TIERS = ("iron", "bronze", "silver", "gold", "platinum", "emerald", "diamond", "master", "grandmaster", "challenger")
RANKS = ("rank", "tier", "league", "division")
DIVISION = re.compile(r"(?:[1-5]|I{1,3}|IV|V)?", re.I)
NUM = r"(\d[\d,]*(?:\.\d+)?)"
UNIT = r"(?:\s*([^\d\s/%:.,][^\s]{0,7}))?"
METER, PERCENT = re.compile(rf"{NUM}\s*(?:/|of|out of)\s*{NUM}{UNIT}", re.I), re.compile(rf"{NUM}\s*%")
NUMBER = re.compile(rf"([+\-−]?){NUM}{UNIT}")
# a line said, read the way Discord reads a message (rich): a fenced block, else a row a line, its look from its start
# (a heading, subtext, a quote, a list item), and in a row its runs: code, an escape, a link (masked or bare), then the
# marks, each a letter of the run's look (bold, underline, italic, strike, a spoiler hidden until it is clicked). A mark's
# words, and a link's, never run past its own mark: one never closed is read only up to the next, so a row costs time in
# step with its length, never its square (a row of 100,000 characters of `*a ` took 27 s on yerkd's only loop)
FENCE = re.compile(r"```(?:([\w+#.-]*)\n)?(.*?)```", re.S)
ROW = re.compile(r"(?P<h>#{1,3}) (?=\S)|-# (?=\S)|(?P<all>>>> ?)|> |(?P<in>\s*)(?P<li>[-*•]|\d{1,3}\.) (?=\S)")
INLINE = re.compile("|".join((r"`(?P<code>[^`\n]+)`", r"\\(?P<esc>[\\*_~`|>#\[\]()-])",
                              r"\[(?P<label>[^\[\]\n]+)\]\(<?(?P<to>https?://[^\s<>()]+)>?\)", r"<?(?P<url>https?://[^\s<>]*[^\s<>.,:;!?'\")\]])>?",
                              r"\*\*\*(?P<bi>\S(?:(?:(?!\*\*\*).)*?\S)?)\*\*\*", r"\*\*(?P<b>\S(?:(?:(?!\*\*).)*?\S)?)\*\*",
                              r"__(?P<u>\S(?:(?:(?!__).)*?\S)?)__", r"\*(?P<i>[^\s*](?:[^*]*?[^\s*])?)\*", r"(?<!\w)_(?P<i_>\S(?:[^_]*?\S)?)_(?!\w)",
                              r"~~(?P<s>\S(?:(?:(?!~~).)*?\S)?)~~", r"\|\|(?P<h>.+?)\|\|")))
LOOKS = {"bi": "bi", "b": "b", "u": "u", "i": "i", "i_": "i", "s": "s", "h": "h"}
# blanks str.split() keeps that a room could pad the bar's words with (plain): fillers read as a space, zero-width ones go
BLANKS = str.maketrans("\u2800\u3164\uffa0", "   ", "\u200b\u2060\ufeff")
RUNNER = '''import importlib, json, os, resource, sys, traceback, unittest
here, cap, mem = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
resource.setrlimit(resource.RLIMIT_CPU, (cap + 1, cap + 1))
resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
sys.path.insert(0, here)
out = {"tests": [], "error": "", "line": 0}
def at(tb, name):
    return next((f.lineno for f in reversed(traceback.extract_tb(tb)) if os.path.basename(f.filename) == name), 0) or 0
def said(kind, e):
    return "".join(traceback.format_exception_only(kind, e)).replace(here + os.sep, "").strip()[-300:]
def write():
    with open(here + "/result.json", "w") as f:
        json.dump(out, f)
if not open(here + "/test_solution.py").read().strip():
    out["main"] = True
    try:
        import runpy
        runpy.run_path(here + "/solution.py", run_name="__main__")
    except SystemExit:
        pass
    except BaseException as e:
        out["error"] = said(type(e), e)
        out["line"] = getattr(e, "lineno", 0) if isinstance(e, SyntaxError) else at(e.__traceback__, "solution.py")
    sys.stdout.flush()
    write()
    sys.exit(0)
try:
    mod = importlib.import_module("test_solution")
except BaseException as e:
    out["error"], out["file"] = said(type(e), e), os.path.basename(getattr(e, "filename", "") or "")
    out["line"] = getattr(e, "lineno", 0) if isinstance(e, SyntaxError) else at(e.__traceback__, "solution.py")
    write()
    sys.exit(0)
class Result(unittest.TestResult):
    def addSuccess(self, test):
        out["tests"].append({"name": getattr(test, "_testMethodName", str(test)), "ok": True})
    def bad(self, test, err, kind):
        out["tests"].append({"name": getattr(test, "_testMethodName", str(test)), "ok": False, "kind": kind,
                             "message": said(err[0], err[1]), "line": at(err[2], "solution.py"), "test_line": at(err[2], "test_solution.py")})
    def addFailure(self, test, err):
        self.bad(test, err, "fail")
    def addError(self, test, err):
        self.bad(test, err, "error")
unittest.defaultTestLoader.loadTestsFromModule(mod).run(Result())
write()
'''


def sandbox(python: str, here: str) -> list[str] | None:
    """The bubblewrap command a run goes in: every namespace its own (no network; its own PID namespace, so whatever it
    starts dies when it ends or with yerkd's kill of it), the system's /usr and the Python's own install read-only, the
    run's folder the one thing writable, an empty /tmp, no home, state or private folder, and no environment but PATH and
    HOME (the run's folder). None: no bwrap on the box, so nothing runs (a room hands the runner code: never bare)."""
    if (bwrap := shutil.which("bwrap")) is None:
        return None
    real = os.path.realpath(python)
    args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--setenv", "PATH", os.defpath,
            "--setenv", "HOME", here, "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for top in ("/bin", "/sbin", "/lib", "/lib32", "/lib64"):            # a merged /usr links these; an older system has them
        if os.path.islink(top):
            args += ["--symlink", os.readlink(top), top]
        elif os.path.isdir(top):
            args += ["--ro-bind", top, top]
    if not real.startswith("/usr/"):          # a Python outside /usr (uv's, CI's): its binary and its lib folder, read-only
        args += ["--ro-bind", real, real] + [a for lib in (str(Path(real).parents[1] / "lib"),) if os.path.isdir(lib) for a in ("--ro-bind", lib, lib)]
    return args + ["--bind", here, here, "--chdir", here, real]


def sandbox_starts(python: str = sys.executable) -> bool:
    """Whether the sandbox starts on this box (bwrap there, and user namespaces let it): said at a page room's start."""
    with tempfile.TemporaryDirectory(prefix="yerk-page-") as d:
        if (box := sandbox(python, d)) is None:
            return False
        try:
            return subprocess.run(box + ["-I", "-c", "pass"], capture_output=True, timeout=RUN_SECONDS).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False


def run_tests(code: str, tests: str, seconds: int = RUN_SECONDS, python: str = sys.executable) -> dict[str, Any]:
    """The program and its unittest file run in a fresh folder under `python -I`, in the sandbox (bubblewrap) and capped
    (RUN_SECONDS of wall clock, a second more of CPU behind it, and RUN_MEMORY), killed with its whole group past the cap:
    each test passed or failed with its message and the program's line it failed at, or the error that stopped the tests
    loading (a syntax error, a failed import) with its line; blank tests, the program run alone as a script (`main`), and
    the error that stopped it with its line. No sandbox that starts: nothing ran, and the error says so."""
    with tempfile.TemporaryDirectory(prefix="yerk-page-") as d:
        here = Path(d)
        (here / PROGRAM).write_text(code)
        (here / TESTS).write_text(tests)
        (here / "run.py").write_text(RUNNER)
        if (box := sandbox(python, d)) is None:
            return {"ok": False, "ran": 0, "passed": 0, "tests": [], "error": words.PAGE_NO_SANDBOX, "line": 0, "output": "", "seconds": 0}
        start = time.monotonic()
        p = subprocess.Popen(box + ["-I", str(here / "run.py"), d, str(seconds), str(RUN_MEMORY)], cwd=d, start_new_session=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env={"PATH": os.defpath, "HOME": d})
        try:
            printed, _ = p.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            return {"ok": False, "ran": 0, "passed": 0, "tests": [], "error": words.PAGE_RAN_PAST.format(n=seconds), "line": 0,
                    "output": "", "seconds": round(time.monotonic() - start, 2)}
        took, printed_text = round(time.monotonic() - start, 2), printed.decode(errors="replace")[-OUTPUT_MAX:]
        try:
            out = json.loads((here / "result.json").read_text())
        except (OSError, ValueError):
            past = p.returncode in (-signal.SIGXCPU, -signal.SIGKILL, 128 + signal.SIGXCPU, 128 + signal.SIGKILL)   # the CPU cap
            boxed = printed_text.startswith("bwrap:")                    # the sandbox would not start: nothing ran in it
            return {"ok": False, "ran": 0, "passed": 0, "tests": [], "line": 0,
                    "error": words.PAGE_NO_SANDBOX if boxed else words.PAGE_RAN_PAST.format(n=seconds) if past else words.PAGE_RUN_DIED,
                    "output": printed_text, "seconds": took}
    ran, passed, main = len(out["tests"]), sum(1 for t in out["tests"] if t["ok"]), bool(out.get("main"))
    return {"ok": not out["error"] and (main or ran > 0 and passed == ran), "ran": ran, "passed": passed, "tests": out["tests"],
            "error": out["error"], "line": out.get("line", 0), "output": printed_text, "seconds": took, **({"main": True} if main else {})}


def run_line(r: dict[str, Any]) -> str:
    """A run as the room reads it: how many passed, then the first failure and the program's line it failed at, or the error
    that stopped the tests loading (the program run alone: that it ran, or what stopped it); then the end of what it printed."""
    printed = r.get("output", "").strip()[-PRINTED:]
    return run_said(r) + ("\n" + words.PAGE_PRINTED.format(output=printed) if printed else "")


def run_said(r: dict[str, Any]) -> str:
    where = f" (line {r['line']})" if r.get("line") else ""
    if r.get("main"):
        return words.PAGE_MAIN_ERROR.format(error=r["error"], line=where) if r.get("error") else words.PAGE_MAIN
    if r.get("error"):
        return words.PAGE_RUN_ERROR.format(error=r["error"], line=where)
    first = next((t for t in r.get("tests", []) if not t["ok"]), None)
    line = words.PAGE_RUN.format(passed=r.get("passed", 0), ran=r.get("ran", 0))
    if first is None:
        return line
    where = (f" at line {first['line']}" if first.get("line") else f" at line {first['test_line']} of the tests" if first.get("test_line")
             else "")
    return line + "; " + words.PAGE_RUN_FAILED.format(name=first["name"], line=where,
                                                       message=first["message"].splitlines()[-1] if first["message"] else first["kind"])


def change(old: str, new: str) -> dict[str, Any]:
    """The one span a keystroke changed: where it starts (its line and column, from 1) and the text it took out and put in."""
    a = 0
    while a < min(len(old), len(new)) and old[a] == new[a]:
        a += 1
    b = 0
    while b < min(len(old), len(new)) - a and old[len(old) - 1 - b] == new[len(new) - 1 - b]:
        b += 1
    head = old[:a]
    return {"line": head.count("\n") + 1, "col": a - (head.rfind("\n") + 1) + 1, "del": old[a:len(old) - b], "ins": new[a:len(new) - b]}


def diff(old: str, new: str, name: str) -> str:
    """The change since the room last heard the file, as a unified diff, DIFF_LINES at most (the rest is in the file)."""
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), name, name, lineterm="", n=1))[2:]
    if len(lines) > DIFF_LINES:
        lines = [*lines[:DIFF_LINES], words.PAGE_DIFF_CUT.format(n=len(lines) - DIFF_LINES, name=name)]
    return "\n".join(lines)


def span(lines: Any) -> tuple[int, int] | None:
    """A stroke's lines as the page measured them, [first, last] from 1, else None."""
    if isinstance(lines, list) and len(lines) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in lines):
        first, last = sorted(lines)
        return (first, last) if first >= 1 else None
    return None


def plain(said: str) -> str:
    """One of the bar's labels or values as its words alone: a run of spaces of any kind one space, none at either end, since
    the page spaces its cells itself and padding only shows as a blank in a cell, or keeps a tier word from its division."""
    return " ".join(said.translate(BLANKS).split())


def cell(label: str, value: str) -> dict[str, Any]:
    """One of the bar's labels and values as the page's scoreboard shows it, read from the words alone, since a room sets
    only the words and the look is the page's: a tier word (TIERS) with a division or none after it, or any value under a
    rank label (RANKS), a rank badge in its tier's colour; N/M, N of M, N% or a number under LP or before LP, a bar filled
    that far (LP of 100); a number, big, a signed one up or down; anything else, words."""
    out: dict[str, Any] = {"label": label, "value": value, "shape": "text"}
    said, ranked = value.strip(), label.strip().lower() in RANKS
    first, _, rest = said.partition(" ")
    if first.lower() in TIERS and (ranked or DIVISION.fullmatch(rest.strip())):
        return out | {"shape": "rank", "tier": first.lower(), "name": first, "division": rest.strip()}
    if ranked:
        return out | {"shape": "rank", "tier": "", "name": said, "division": ""}
    if m := METER.fullmatch(said) or PERCENT.fullmatch(said):
        n, of = float(m[1].replace(",", "")), float(m[2].replace(",", "")) if m.re is METER else 100.0
        unit = f"/{m[2]}" + (f" {m[3]}" if m[3] else "") if m.re is METER else "%"
        return out | {"shape": "meter", "big": m[1], "unit": unit, "fill": round(min(1.0, n / of), 3) if of > 0 else 0.0}
    if m := NUMBER.fullmatch(said):
        sign, unit = m[1], m[3] or ""
        if not sign and (label.strip().lower() == "lp" or unit.lower() == "lp"):
            return out | {"shape": "meter", "big": m[2], "unit": unit or "/100", "fill": round(min(1.0, float(m[2].replace(",", "")) / 100), 3)}
        return out | {"shape": "number", "big": sign + m[2], "unit": unit, "sign": "up" if sign == "+" else "down" if sign else ""}
    return out


def board(bar: dict[str, str]) -> list[dict[str, Any]]:
    """The bar's labels and values as the scoreboard's cells, in the room's order (cell)."""
    return [cell(k, v) for k, v in bar.items()]


def runs(text: str, looks: str = "") -> list[dict[str, str]]:
    """A row's words as runs of one look each (INLINE): `code` in code marks, a backslash's mark kept a mark, a link
    ([words](address), a bare address, or one in <>) only to http or https, and **bold**, __underline__, *italic* or
    _italic_, ~~strike~~ and ||a spoiler|| around words read in turn, so marks nest."""
    out: list[dict[str, str]] = []

    def add(text: str, looks: str, href: str = "") -> None:
        if text and out and out[-1]["looks"] == looks and out[-1].get("href", "") == href:
            out[-1]["text"] += text
        elif text:
            out.append({"text": text, "looks": looks, **({"href": href} if href else {})})
    at = 0
    for m in INLINE.finditer(text):
        add(text[at:m.start()], looks)
        at, kind = m.end(), m.lastgroup or ""
        if kind in ("code", "esc", "url"):
            add(m[kind], looks + "c" if kind == "code" else looks, m[kind] if kind == "url" else "")
        else:
            for r in runs(m["label"] if kind == "to" else m[kind], looks if kind == "to" else looks + LOOKS[kind]):
                add(r["text"], r["looks"], m["to"] if kind == "to" else r.get("href", ""))
    add(text[at:], looks)
    return out


def rich(text: str) -> list[dict[str, Any]]:
    """A line said, as the page's chat draws it, read the way Discord reads a message, since the owner reads the room
    there in place of Discord: a fenced block code in a box of its own (its language named after the fence), every other
    line a row and a blank line one gap between thoughts; a row's look from its start (ROW: #, ## or ### a heading, -#
    subtext, > a quote and >>> every row after it, a dash, a star or a number and a full stop a list item, its depth from
    its indent) and its words as runs (runs). Words only: the page puts each run in as text, never as markup."""
    out: list[dict[str, Any]] = []
    quoted, at, fences = False, 0, list(FENCE.finditer(text))
    for n, m in enumerate([*fences, None]):
        rows = text[at:m.start() if m else len(text)].split("\n")
        rows = rows[1:] if n and rows[0] == "" else rows                 # the line break after a fence
        rows = rows[:-1] if m and len(rows) > 1 and rows[-1] == "" else rows   # the one before it
        for row in rows:
            if not row.strip():
                if out and out[-1]["kind"] != "gap":
                    out.append({"kind": "gap"})
                continue
            r = ROW.match(row)
            head, quoted = r.group(0) if r else "", quoted or bool(r and r["all"])
            block: dict[str, Any] = ({"kind": "quote"} if quoted or head.startswith(">") else {"kind": "h" + str(len(r["h"]))} if r and r["h"]
                                     else {"kind": "sub"} if head.startswith("-#") else {"kind": "p"} if not (r and r["li"])
                                     else {"kind": "li", "mark": "•" if r["li"] in "-*•" else r["li"], "depth": min(len(r["in"].expandtabs(4)) // 2, 4)})
            out.append(block | {"runs": runs(row if block["kind"] == "p" or (quoted and not head.startswith(">")) else row[len(head):])})
        if m:
            out.append({"kind": "code", "lang": m[1] or "", "text": m[2].removesuffix("\n")})
            at = m.end()
    return out[:-1] if out and out[-1]["kind"] == "gap" else out


def comments(old: str, new: str) -> list[tuple[int, str]]:
    """The # comment lines the owner typed in the program since the room last heard it, the owner's talk as a said line is (a
    whole line a comment, new or changed, never a #! line, a #> line (the room's, talk) or one the program already had: so no diff is needed, whose time
    grew with the square of the lines when they repeat, and an unchanged program is not read): each run of them as its
    first line, from 1, and its words, a line each."""
    if old == new:
        return []
    had, out = {x.strip() for x in old.splitlines()}, list[tuple[int, list[str]]]()
    for j, row in enumerate(new.splitlines()):
        said = row.strip()
        if not owned(said) or said in had or not (talk := said.lstrip("#").strip()):
            continue
        if out and out[-1][0] + len(out[-1][1]) == j + 1:           # the next line of the same comment
            out[-1][1].append(talk)
        else:
            out.append((j + 1, [talk]))
    return [(at, "\n".join(said)) for at, said in out]


def owned(row: str) -> bool:
    """A whole line the owner's # comment: never a #! line, nor a #> line, the room's own (talk)."""
    said = row.strip()
    return said.startswith("#") and not said.startswith(("#!", "#>")) and bool(said.lstrip("#").strip())


def moved(line: int, ch: dict[str, Any]) -> int:
    """Where a bubble's line is after one edit (change: where it starts, the text it took out and put in): an edit that starts
    past the line's start leaves it; one before it moves it by the lines it put in less those it took out; one that took
    the line's start out puts it on the edit's last line. The page moves its own the same way (page.html, moved)."""
    at, removed, added = ch["line"], ch["del"].count("\n"), ch["ins"].count("\n")
    if (at, ch["col"]) > (line, 1):
        return line
    if at + removed < line or at + removed == line and (not ch["del"] or ch["del"].endswith("\n")):
        return line + added - removed
    return at + added


def kept_lines(old: str, new: str) -> dict[int, int]:
    """Each line of `old` a program drawn in its place kept, from 1, and its line in `new` (difflib's matching lines, as diff
    reads them): a bubble on a line the room's draw replaced goes with it (remap)."""
    sm = difflib.SequenceMatcher(None, old.split("\n"), new.split("\n"))
    return {a + 1 + k: b + 1 + k for a, b, n in sm.get_matching_blocks() for k in range(n)}


def fallback(code: str, asked: tuple[int, str]) -> int:
    """The line an answer to the page goes under when its message named none, the chat closed: the # line the owner said last
    (`asked`, its line and words), the copy nearest its line, else the owner's lowest # line, else the program's last line."""
    rows = code.split("\n")
    if hits := [i for i, r in enumerate(rows) if asked[1] and r.strip() == asked[1]]:
        return min(hits, key=lambda j: abs(j - asked[0] + 1)) + 1
    own = [i for i, r in enumerate(rows) if owned(r)]
    return own[-1] + 1 if own else max(1, len(rows) - (len(rows) > 1 and rows[-1] == ""))


def def_line(tests: str, name: str) -> int:
    """The line a test's def is on in the tests, from 1, where a red tile's answer goes; 0: none."""
    return next((j + 1 for j, row in enumerate(tests.split("\n")) if re.match(rf"\s*(?:async\s+)?def\s+{re.escape(name)}\s*\(", row)), 0)


@dataclass
class Sheet:
    """One room's page: what it shows, what waits to go to the room, and the tabs open on it."""
    room: Room
    folder: Path
    key: str
    code: str = ""
    tests: str = ""
    heard: tuple[str, str] = ("", "")          # the program and its tests as the room last heard them
    marks: list[dict[str, Any]] = field(default_factory=list)
    hint: str = ""
    bar: dict[str, str] = field(default_factory=dict)
    timer: dict[str, float] = field(default_factory=dict)   # {"seconds": n, "from": when it was set}, while it runs
    stall: int = 0
    lines: list[dict[str, Any]] = field(default_factory=list)   # the chat's newest lines, the owner's and the room's
    said_n: int = 0                                           # the number the chat's next line gets
    run: dict[str, Any] | None = None
    run_heard: bool = True
    talk: bool = False                                        # the page's chat closed: every answer to the page a bubble
    asked: tuple[int, str] = (0, "")                          # the # line the owner said last: its line and its words
    bubbles: list[dict[str, Any]] = field(default_factory=list)  # the room's newest BUBBLES_KEPT in the editors, each numbered
    bubble_n: int = 0                                         # the number of the last
    typing: dict[str, Any] = field(default_factory=dict)      # where the typing mark is ({pane, line}; pane "chat": on the chat)
    anchors: dict[str, dict[str, Any]] = field(default_factory=dict)  # a page message's id: the line it asked from
    ask: dict[str, Any] = field(default_factory=dict)         # the line asked about (ask), for the message that carries it
    boxed: bool = False                                       # a line said in the say box waits: the typing mark on the chat
    waiting: list[str] = field(default_factory=list)          # lines for the next message: a stroke, a said line, an event
    tabs: list[asyncio.Queue[dict[str, Any]]] = field(default_factory=list)
    quiet: asyncio.TimerHandle | None = None
    running: asyncio.Lock = field(default_factory=asyncio.Lock)

    def state(self) -> dict[str, Any]:
        """Everything a tab shows, for one that opens or reconnects."""
        return {"state": {"room": self.room.name, "code": self.code, "tests": self.tests, "marks": self.marks, "hint": self.hint,
                          "bar": self.bar, "board": board(self.bar), "timer": self.timer, "stall": self.stall,
                          "lines": [shown(x) for x in self.lines], "run": self.run, "talk": self.talk,
                          "bubbles": [shown(x) for x in self.bubbles], "typing": self.typing}}

    def held(self) -> nolink.Folder:
        """The page's folder held open from the room's own folder (nolink): a link on the way refused, never followed."""
        return nolink.Folder(self.folder.parents[1], *self.folder.parts[-2:])

    def put(self, name: str, text: str) -> Path:
        with self.held() as d:                   # write_private's temp and rename, inside the held folder
            write_private(d.proc() / name, text)
        return self.folder / name

    def keep(self) -> None:
        """talk.json: the chat closed or not, and the room's bubbles with their numbering, for after a restart."""
        self.put(TALK, json.dumps({"on": self.talk, "n": self.bubble_n, "bubbles": [
            {k: v for k, v in b.items() if k != "parts"} for b in self.bubbles]}, ensure_ascii=False))

    def shift(self, pane: str, to: Callable[[int], int]) -> None:
        """Every line kept in `pane` (each bubble's, the typing mark's, each page message's, the line asked about and the # line
        said last) where `to` puts it: an edit (moved) or a drawn program (remap), where 0 drops a bubble with its line."""
        went = [(b, to(b["line"]) if b["pane"] == pane else b["line"]) for b in self.bubbles]
        if any(n != b["line"] for b, n in went):     # one moved or went: talk.json now, so a restart shows each on its line
            self.bubbles = [{**b, "line": n} for b, n in went if n]
            self.keep()
        for spot in (self.typing, self.ask, *self.anchors.values()):
            if spot.get("pane") == pane and spot.get("line"):
                spot["line"] = to(spot["line"]) or spot["line"]
        if pane == "code" and self.asked[0]:
            self.asked = (to(self.asked[0]) or self.asked[0], self.asked[1])


def shown(line: dict[str, Any]) -> dict[str, Any]:
    """A chat line as a tab gets it: its words, and beside them their parts as Discord would show them (rich), read once and
    kept with the line (never in chat.json), so a tab that opens or reconnects reads none of the kept lines again."""
    if "parts" not in line:
        line["parts"] = rich(line["text"])
    return line


def said_file(state: Path, mid: str) -> Path:
    """The words of page message `mid` as they were typed, from before its row until its turn ends: a 0600 file beside the pages'
    keys, where no room and no worker reads or writes (one that could would put words in the owner's mouth at the next start),
    read back by DiscordChannel._reopen when a restart cut that turn."""
    return state / "secrets" / "pages" / f"{mid}.said"


class Page:
    """Every room's page: the keys, the events in, the runs, and what the rooms draw."""

    def __init__(self, state: Path, ledger: Ledger, capture: Callable[..., Any] | None = None, quiet: float = QUIET):
        self.state, self.ledger, self.capture, self.quiet = state, ledger, capture, quiet
        self.sheets: dict[str, Sheet] = {}
        self.tickets: dict[str, tuple[str, float]] = {}     # one-time ticket -> (its room, when it runs out)
        self.paints: dict[str, tuple[str, float, asyncio.Event]] = {}   # its tab's paint (painted): its room, when made, said
        self.loop: asyncio.AbstractEventLoop | None = None
        self.closing = False

    def key_file(self, room: str) -> Path:
        return self.state / "secrets" / "pages" / f"{room}.secret"

    def add_room(self, room: Room) -> None:
        """The room's page, its key minted once, what it showed read back from its folder. A page message a restart left open whose
        words are kept (said_file) stays open, for the room's channel to take up (DiscordChannel.recover); one with none kept is
        closed, its keystrokes in the room's file. Words kept for a message that is not open go."""
        folder = self.state / "rooms" / room.name / "work" / "page"
        s = self.sheets[room.name] = Sheet(room, folder, read_secret(self.key_file(room.name), create=True))

        def back(name: str) -> str:              # what it kept, read with no link followed (nolink): a link there reads as none
            with s.held() as d:
                return d.read(name)
        with contextlib.suppress(OSError):
            s.code = back(PROGRAM)
        with contextlib.suppress(OSError):
            s.tests = back(TESTS)
        kept: Any = {}
        with contextlib.suppress(OSError, ValueError):
            kept = json.loads(back(TALK))
        s.talk = isinstance(kept, dict) and kept.get("on") is True
        given: list[Any] = kept["bubbles"] if isinstance(kept, dict) and isinstance(kept.get("bubbles"), list) else []
        s.bubbles = [b for b in given if isinstance(b, dict) and type(b.get("n")) is int and b.get("pane") in ("code", "tests")
                     and type(b.get("line")) is int and b["line"] >= 1 and isinstance(b.get("text"), str)][-BUBBLES_KEPT:]
        s.bubble_n = max([kept["n"] if isinstance(kept, dict) and type(kept.get("n")) is int else 0, *(b["n"] for b in s.bubbles)])
        s.heard = (s.code, s.tests)
        with contextlib.suppress(OSError, ValueError, TypeError):
            s.lines = [{k: v for k, v in x.items() if k != "parts"} for x in json.loads(back(CHAT))   # parts: rich's alone
                       if isinstance(x, dict) and isinstance(x.get("text"), str)][-LINES_KEPT:]
            s.said_n = max((x.get("n", 0) for x in s.lines if isinstance(x.get("n"), int)), default=0) + 1
        for row in self.ledger.inbound_open(room.name):
            if row["channel"] == CHANNEL and not said_file(self.state, str(row["message_id"])).is_file():
                self.ledger.inbound_set(row["message_id"], state="abandoned", note="a page message cut by a restart; its keystrokes are in the room's file")
        for f in self.key_file(room.name).parent.glob("*.said"):     # its turn ended as the last process went, or it has no row
            if (r := self.ledger.inbound_get(f.stem)) is None or r["state"] not in OPEN:
                f.unlink(missing_ok=True)

    def begin(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def room_of(self, key: str) -> str | None:
        """The room whose page `key` opens, compared in constant time; None: no page's."""
        found = None
        for name, s in self.sheets.items():
            if key and s.key and hmac.compare_digest(key, s.key):
                found = name
        return found

    def drop_room(self, name: str, said: bool = True) -> None:
        """The room's page off now: what the owner typed last goes to the room (`said`; else nowhere, Yerkd.room_drop), its tabs'
        feeds end and its key opens nothing; the key file stays, so the address is the same when it comes back on."""
        if name in self.sheets:
            if said:
                self.flush(name)
            elif (quiet := self.sheets[name].quiet) is not None:
                quiet.cancel()
            self._push(self.sheets.pop(name), {"closing": True})

    def forget(self, name: str) -> None:
        """No one-time address of the room's page opens it any more, and no tab's paint of it is waited for (Yerkd.forget)."""
        self.tickets = {t: v for t, v in self.tickets.items() if v[0] != name}
        self.paints = {k: v for k, v in self.paints.items() if v[0] != name}

    def ticket(self, room: str, port: int, base: str = "") -> str:
        """A one-time address of the room's page, for the opener: a ticket good once within TICKET_SECONDS where the key
        would be, since the opener's command line is readable by every local user; a query, not a fragment, since every
        opener hands a query on whole. `base`: yerkd as another screen reaches it (mac), else the box's own address."""
        now = time.monotonic()
        self.tickets = {t: v for t, v in self.tickets.items() if v[1] > now}
        t = secrets.token_urlsafe(24)
        self.tickets[t] = (room, now + TICKET_SECONDS)
        self.paints = {k: v for k, v in self.paints.items() if v[1] > now - 300} | {t: (room, now, asyncio.Event())}
        return f"{base or f'http://127.0.0.1:{port}'}{PATH}?{urlencode({'room': room, 'open': t})}"

    def redeem(self, ticket: str) -> dict[str, Any]:
        """The page's trade of a one-time ticket for its room and key: once, within TICKET_SECONDS, while the page is on;
        a used, old or unknown ticket gets nothing."""
        found = None
        for t in list(self.tickets):
            if ticket and hmac.compare_digest(ticket, t):
                found = self.tickets.pop(t)
        if found is None or found[1] <= time.monotonic() or (s := self.sheets.get(found[0])) is None:
            log.warning("page: a one-time address was refused: used once already, past its minute, never made or its page off")
            return {"ok": False, "error": words.PAGE_TICKET_SPENT}
        return {"ok": True, "room": found[0], "key": s.key}

    async def painted(self, ticket: str, seconds: float = PAINT_SECONDS) -> bool:
        """Whether the tab a one-time address opened says, within `seconds`, that it painted where the owner sees it: a frame
        drawn while it shows (page.html's `shown`), which a browser never draws on a window covered, minimized, on a screen
        that sleeps or a locked one, so the room looks only at a page it can see."""
        if (p := self.paints.get(ticket)) is None:
            return False
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(p[2].wait(), seconds)
        return p[2].is_set()

    def mirror(self, channel: Any) -> Mirror:
        return Mirror(channel, self)

    def html(self) -> str:
        """The page itself: the same for every room, no room, key or data in it."""
        return HTML.read_text()

    # what the owner does on the page
    def _log(self, s: Sheet, row: dict[str, Any]) -> None:
        try:
            with s.held() as d, d.append("events.jsonl") as f:
                f.write(json.dumps({"t": round(time.time(), 3), **row}, ensure_ascii=False) + "\n")
        except OSError as e:
            log.warning("page %s: an event not written: %s", s.room.name, e)

    async def event(self, room: str, ev: dict[str, Any]) -> dict[str, Any]:
        """One thing the owner did on the page: logged at once, then a message to the room now (a stroke, a said line, the
        timer's end, a stall, a line or a test asked about, a # line ended with Enter, an edit with `send`, whose talk the room
        has not heard) or once the typing pauses (an edit, an Enter after a comment it heard too); the chat closed or opened
        (talk) rides in the next; a bubble's x puts it away on every tab."""
        if (s := self.sheets.get(room)) is None:
            return {"ok": False, "error": words.PAGE_NONE.format(room=room)}
        self.loop = asyncio.get_running_loop()
        kind = str(ev.get("kind") or "")
        if kind == "edit":
            pane = "tests" if ev.get("pane") == "tests" else "code"
            new = str(ev.get("text") or "")[:TEXT_MAX]
            old = s.tests if pane == "tests" else s.code
            if new != old:
                s.tests, s.code = (new, s.code) if pane == "tests" else (s.tests, new)
                s.put(TESTS if pane == "tests" else PROGRAM, new)
                self._log(s, {"kind": "edit", "pane": pane, **(ch := change(old, new))})
                if ch["del"].count("\n") != ch["ins"].count("\n"):    # the bubbles and the rest move with their lines
                    s.shift(pane, lambda n: moved(n, ch))
            if ev.get("send") is True and comments(s.heard[0], s.code):   # a # line ended with Enter, talk the room has not heard: now
                self.flush(room)
            elif new != old:                           # else at the pause, as typing: an Enter after a comment the room heard too
                self._arm(s)
            return {"ok": True}
        if kind == "stroke":
            lines, pane = span(ev.get("lines")), "tests" if ev.get("pane") == "tests" else "program"
            points = [p for p in ev.get("points") or [] if isinstance(p, list) and len(p) == 2][:POINTS_MAX]
            self._log(s, {"kind": "stroke", "pane": pane, "lines": list(lines) if lines else None, "points": points})
            s.waiting.append(words.PAGE_STROKE.format(where=(words.PAGE_LINES.format(first=lines[0], last=lines[1], pane=pane)
                                                             if lines and lines[0] != lines[1] else
                                                             words.PAGE_LINE.format(line=lines[0], pane=pane) if lines else words.PAGE_NO_LINE),
                                                      n=len(points)))
        elif kind == "say":
            if not (said := str(ev.get("text") or "").strip()[:TEXT_MAX]):
                return {"ok": True}
            self._log(s, {"kind": "say", "text": said})
            s.waiting.append(words.PAGE_SAID.format(text=said))
            s.boxed = True
            self._said(s, {"text": said, "kind": "me", "t": round(time.time(), 3)})
        elif kind == "timer":
            self._log(s, {"kind": "timer"})
            s.timer = {}
            s.waiting.append(words.PAGE_TIMER_DONE)
        elif kind == "stall":
            self._log(s, {"kind": "stall", "seconds": s.stall})
            s.waiting.append(words.PAGE_STALL.format(n=s.stall))
        elif kind == "ask":                            # a line's number or Ctrl+Enter on it, or a red test's tile: now
            if not (said := self.asking(s, ev)):
                return {"ok": False, "error": words.PAGE_ASK_NONE}
            self._log(s, {"kind": "ask", **s.ask})
            s.waiting.append(said)
        elif kind == "bubble":                         # a bubble's x: put away on every tab, and kept so
            if type(n := ev.get("n")) is int and any(b["n"] == n for b in s.bubbles):
                s.bubbles = [b for b in s.bubbles if b["n"] != n]
                s.keep()
                self._log(s, {"kind": "away", "n": n})
                self._push(s, {"away": n})
            return {"ok": True}
        elif kind == "shown":                          # the tab a one-time address opened painted (painted): no message
            if (p := self.paints.get(str(ev.get("ticket") or ""))) is not None and p[0] == room:
                p[2].set()
            return {"ok": True}
        elif kind == "talk":                           # the chat closed to nothing, or open again: said in the next message
            if (on := ev.get("on") is True) != s.talk:
                s.talk = on
                s.keep()
                self._log(s, {"kind": "talk", "on": on})
                s.waiting.append(words.PAGE_TALK_ON if on else words.PAGE_TALK_OFF)
            return {"ok": True}
        else:
            return {"ok": False, "error": words.PAGE_KIND.format(kind=kind[:40])}
        self.flush(room)
        return {"ok": True}

    async def run(self, room: str, req: dict[str, Any], heard: bool = False) -> dict[str, Any]:
        """The tests, run on the page's call with what it shows (one run at a time a room), the result kept for the next
        message and logged; `heard`: the room's own run of what it drew, whose result it reads in its tool call."""
        if (s := self.sheets.get(room)) is None:
            return {"ok": False, "error": words.PAGE_NONE.format(room=room)}
        self.loop = asyncio.get_running_loop()
        if isinstance(req.get("code"), str) or isinstance(req.get("tests"), str):     # what the tab shows, as it ran
            await self.event(room, {"kind": "edit", "pane": "code", "text": req.get("code", s.code)})
            await self.event(room, {"kind": "edit", "pane": "tests", "text": req.get("tests", s.tests)})
        async with s.running:
            r = await asyncio.to_thread(run_tests, s.code, s.tests)
        changed = s.run is None or [s.run.get(k) for k in ("passed", "ran", "error", "output")] != [r[k] for k in ("passed", "ran", "error", "output")]
        s.run, s.run_heard = r, heard or (s.run_heard and not changed)
        self._log(s, {"kind": "run", "passed": r["passed"], "ran": r["ran"], "error": r["error"][:300], "seconds": r["seconds"]})
        if not s.run_heard or (s.code, s.tests) != s.heard:
            self._arm(s)
        return r

    def _arm(self, s: Sheet) -> None:
        if s.quiet is not None:
            s.quiet.cancel()
        s.quiet = asyncio.get_running_loop().call_later(self.quiet, self._paused, s.room.name)

    def _paused(self, room: str) -> None:
        """The typing paused: what waits goes, unless the tests still run, whose end arms the wait again, so a pause is one
        message with its run in it."""
        if (s := self.sheets.get(room)) is not None and not s.running.locked():   # a page turned off since: nothing
            self.flush(room)

    def message(self, s: Sheet, talk: list[tuple[int, str]] | None = None) -> str:
        """What waits to go to the room, as one message: the change to the program and its tests since it last heard them,
        each # comment line typed in the program as said (`talk`, comments, DIFF_LINES of them, the rest counted), the newest
        run when it says something new, and each stroke, said line and event in order; "" when nothing waits."""
        parts = []
        for (old, new, name) in ((s.heard[0], s.code, PROGRAM), (s.heard[1], s.tests, TESTS)):
            if old != new:
                parts.append(words.PAGE_TYPED.format(name=name, diff=diff(old, new, name)))
        parts += [words.PAGE_COMMENT.format(name=PROGRAM, line=at, text=said) for at, said in (talk or [])[:DIFF_LINES]]
        parts += [words.PAGE_COMMENT_CUT.format(n=len(talk) - DIFF_LINES, name=PROGRAM)] if talk and len(talk) > DIFF_LINES else []
        if s.run is not None and not s.run_heard:
            parts.append(run_line(s.run))
        parts += s.waiting
        return "\n".join([words.PAGE_FROM, *parts]) if parts else ""

    def flush(self, room: str) -> str:
        """What waits, as the owner's message to the room now: its words kept until its turn ends (said_file), ledgered with who
        the room answers, filed in the day log and submitted, so a busy room reads it inside its running turn. Its id, or ""
        when nothing waited."""
        s = self.sheets[room]
        if s.quiet is not None:
            s.quiet.cancel()
            s.quiet = None
        talk = comments(s.heard[0], s.code)
        if not (text := self.message(s, talk)):
            return ""
        s.heard, s.run_heard, s.waiting = (s.code, s.tests), True, []
        if talk:                                 # the # line said last, where the room's answer goes (_bubble)
            at = talk[-1][0] + talk[-1][1].count("\n")
            s.asked = (at, s.code.split("\n")[at - 1].strip() if at <= s.code.count("\n") + 1 else "")
        for at, said in talk[:DIFF_LINES]:   # the owner's talk on the chat too: a comment still typed replaces its line
            last = s.lines[-1] if s.lines else {}
            again = last.get("at") == at and (said.startswith(last["text"]) or last["text"].startswith(said))
            self._said(s, {**(last if again else {}), "text": said, "kind": "me", "t": round(time.time(), 3), "at": at}, keep=False)
        if talk:
            self._kept(s)                        # once for them all: a write a comment was the whole chat 60 times over, every room waiting
        mid = f"page-{room}-{time.time_ns() // 1000}"
        kept = said_file(self.state, mid)
        try:                                     # before its row: a row a restart finds with none is from before they were kept
            write_private(kept, text.encode("utf-8", "surrogatepass"))
        except OSError as e:
            log.warning("page %s: the words of message %s not kept: a restart that cuts it loses them: %s", room, mid, e)
        self.ledger.inbound_add(mid, room, CHANNEL, "owner", len(text), created=time.time(), audience=audience(room, s.room.conf))
        if self.capture is not None:
            try:
                self.capture(room, mid, "owner", text, [])
            except OSError as e:
                log.warning("page %s: message %s not filed in the day's log: %s", room, mid, e)
        spot, s.ask = dict(s.ask) or ({"pane": "code", "line": s.asked[0]} if talk else {}), {}   # the line it asked from
        if spot:
            s.anchors = {**dict(list(s.anchors.items())[1 - BUBBLES_KEPT:]), mid: spot}
        if typing := spot or ({"pane": "chat", "line": 0} if s.boxed else {}):   # the typing mark, till the turn's end (ended)
            s.typing = dict(typing)
            self._push(s, {"typing": s.typing})
        s.boxed = False
        s.room.submit(Inbound(mid, "owner", text, then=lambda *_: kept.unlink(missing_ok=True)))
        return mid

    def asking(self, s: Sheet, ev: dict[str, Any]) -> str:
        """What an ask says to the room, the line it asked from kept for its message (s.ask): a line's number or Ctrl+Enter on
        it, "about line N" with its words (the tab's, a keystroke ahead of yerkd's copy); a red test's tile, "about test NAME"
        with how it fails, from its def line in the tests, else the program's line it failed at. "": no such line or test."""
        if isinstance(name := ev.get("test"), str):
            if (t := next((x for x in (s.run or {}).get("tests", []) if x.get("name") == name), None)) is None:
                return ""
            at = def_line(s.tests, name)
            s.ask = {"pane": "tests", "line": at} if at else {"pane": "code", "line": t["line"]} if t.get("line") else {}
            where = f" at line {t['line']}" if t.get("line") else f" at line {t['test_line']} of the tests" if t.get("test_line") else ""
            said = str(t.get("message") or "").splitlines()
            how = "" if t["ok"] else words.PAGE_ASK_FAILS.format(line=where, message=said[-1] if said else t.get("kind", ""))
            return words.PAGE_ASK_TEST.format(name=name, how=how)
        pane, given = "tests" if ev.get("pane") == "tests" else "code", isinstance(ev.get("text"), str)
        rows = (s.tests if pane == "tests" else s.code).split("\n")
        if type(line := ev.get("line")) is not int or not 1 <= line <= (TEXT_MAX if given else len(rows)):
            return ""
        s.ask = {"pane": pane, "line": line}
        text = (ev["text"] if given else rows[line - 1]).strip()[:TEXT_MAX]
        where = "tests" if pane == "tests" else "program"
        return words.PAGE_ASK_LINE.format(line=line, pane=where, text=text) if text else words.PAGE_ASK_BLANK.format(line=line, pane=where)

    # what the room draws
    def draw(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """The `page` tool: each part given replaces what the page shows of it, and goes to every open tab now; a bubble keeps
        its line where the program drawn kept it, and goes with a line it replaced (kept_lines); `chat` closes the page's chat
        or opens it as its buttons do (talk), kept, and an owner's switch not yet said that it undoes unsaid."""
        if (s := self.sheets.get(room)) is None:
            return {"ok": False, "error": words.PAGE_NONE.format(room=room)}
        if (chat := str(req.get("chat") or "").strip().lower()) not in ("", *CHATS):     # before any part: none drawn on a bad one
            return {"ok": False, "error": words.PAGE_CHAT.format(chat=words.no_paths(chat)[:40])}
        op: dict[str, Any] = {}
        for pane, name in (("code", PROGRAM), ("tests", TESTS)):
            if isinstance(req.get(pane), str):
                text, old = req[pane][:TEXT_MAX], getattr(s, pane)
                setattr(s, pane, text)
                s.put(name, text)
                op[pane] = text
                if text != old and any(b["pane"] == pane for b in s.bubbles) | (s.typing.get("pane") == pane):
                    stay = kept_lines(old, text)
                    s.shift(pane, lambda n: stay.get(n, 0))                  # talk.json written by it, as an edit's
                    op["bubbles"], op["typing"] = [shown(b) for b in s.bubbles], s.typing
        if "code" in op or "tests" in op:
            s.heard, s.run = (s.code, s.tests), None
        if isinstance(req.get("marks"), list):
            s.marks = op["marks"] = [{"line": int(m["line"]), "kind": m.get("kind") if m.get("kind") in MARKS else "highlight",
                                      "text": str(m.get("text") or "")[:NOTE_MAX]}
                                     for m in req["marks"] if isinstance(m, dict) and isinstance(m.get("line"), int) and m["line"] >= 1]
        if isinstance(req.get("hint"), str):
            s.hint = op["hint"] = req["hint"].strip()[:NOTE_MAX]
        padded = False
        if isinstance(req.get("bar"), dict):     # its words alone (plain), then cut; a cell left with none, a spacer, goes
            given = [(str(k), str(v)) for k, v in req["bar"].items()]
            kept = [(plain(k), plain(v)) for k, v in given]
            s.bar = op["bar"] = {k[:24]: v[:40] for k, v in [c for c in kept if any(c)][:8]}
            op["board"], padded = board(s.bar), kept != given
        if isinstance(req.get("timer"), int) and req["timer"] >= 0:
            s.timer = op["timer"] = {"seconds": req["timer"], "from": round(time.time(), 3)} if req["timer"] else {}
        if isinstance(req.get("stall"), int) and req["stall"] >= 0:
            s.stall = op["stall"] = req["stall"]
        if chat:
            s.talk, op["chat"] = chat == "closed", chat
            s.keep()
            s.waiting = [x for x in s.waiting if x != (words.PAGE_TALK_OFF if s.talk else words.PAGE_TALK_ON)]
        if not op:
            return {"ok": False, "error": words.PAGE_NOTHING}
        self._log(s, {"kind": "drawn", **{k: v for k, v in op.items() if k not in ("code", "tests", "board", "bubbles", "typing")},
                      **{k: len(v) for k, v in op.items() if k in ("code", "tests", "bubbles")}})
        self._push(s, {"draw": op})
        notes = ([] if s.tabs else [words.PAGE_NO_TAB]) + ([words.PAGE_UNPADDED] if padded else [])
        return {"ok": True, "tabs": len(s.tabs), **({"note": "; ".join(notes)} if notes else {})}

    def said(self, room: str, text: str, kind: str = "reply", inbound: Iterable[str] = (), final: bool = True) -> None:
        """A line the room said, from any thread, its first TEXT_MAX characters as the say box's: kept for a tab that opens
        later and shown on every open one; when it answers what was said on the page (`inbound`, the messages it answers:
        answers_page), a bubble in the editor too (_bubble), and the turn's reply or notice (`final`, never a send) takes the
        typing mark away; else on the chat alone."""
        if (s := self.sheets.get(room)) is None:
            return
        line, ids = {"text": text[:TEXT_MAX], "kind": kind, "t": round(time.time(), 3)}, [m for m in inbound if m]
        steps: list[tuple[Callable[..., None], dict[str, Any]]] = [] if not text.strip() or text.strip() == words.NO_REPLY else [(self._said, line)]
        if self.answers_page(room, ids):
            steps.append((self._bubble, {**line, "answers": ids, "final": final}))
        for step, arg in steps:
            self._soon(step, s, arg)

    def ended(self, room: str, inbound: Iterable[str]) -> None:
        """A turn on the page that ended with nothing to say (a final of NO_REPLY, Mirror.silent): the typing mark goes."""
        if (s := self.sheets.get(room)) is not None and self.answers_page(room, inbound):
            self._soon(self._bubble, s, {"text": "", "answers": [], "final": True})

    def _soon(self, step: Callable[..., None], *args: Any) -> None:
        """`step` on yerkd's loop, where the sheet is kept, from a room's thread too; at once with no loop running."""
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(step, *args)
        else:
            step(*args)

    def answers_page(self, room: str, inbound: Iterable[str]) -> bool:
        """A line of the room's answers what was said on its page: a message it answers is one the page sent it (flush), ledgered
        on the page's channel for this room; one that answers none (a job's post) or only others (Discord, a note) does not."""
        return any((r := self.ledger.inbound_get(m)) is not None and r["channel"] == CHANNEL and r["room"] == room for m in inbound if m)

    def _bubble(self, s: Sheet, line: dict[str, Any]) -> None:
        """A line the room said in answer to the page (said) as a bubble in the editors, never in solution.py: under the line its
        message asked from, the newest of those it answers that named one, else, the chat closed, under the # line said last
        (fallback), else on the chat alone. Numbered, the newest BUBBLES_KEPT kept in talk.json and shown on every open tab;
        a `final` one (the turn's reply, notice or silent end) takes the typing mark away first."""
        if line["final"] and s.typing:
            s.typing = {}
            self._push(s, {"typing": {}})
        if not line["text"].strip() or line["text"].strip() == words.NO_REPLY:
            return
        spot = next((s.anchors[m] for m in reversed(line["answers"]) if m in s.anchors), None)
        if spot is None and not s.talk:
            return
        spot = spot or {"pane": "code", "line": fallback(s.code, s.asked)}
        s.bubble_n += 1
        b = {"n": s.bubble_n, "pane": spot["pane"], "line": spot["line"], "text": line["text"], "kind": line["kind"], "t": line["t"]}
        s.bubbles = [*s.bubbles, b][-BUBBLES_KEPT:]
        s.keep()
        self._log(s, {"kind": "bubble", "n": b["n"], "pane": b["pane"], "line": b["line"]})
        self._push(s, {"bubble": shown(b)})

    def _said(self, s: Sheet, line: dict[str, Any], keep: bool = True) -> None:
        """A chat line kept, numbered, written to the room's page folder (`keep` off: by the caller, after its last) and shown on every
        open tab; one whose number the chat already has replaces that line (a comment still being typed)."""
        if "n" not in line:
            line, s.said_n = {**line, "n": s.said_n}, s.said_n + 1
        line = {**line, "parts": rich(line["text"])}           # read here once, for every tab now and each one that opens later
        s.lines = [*[x for x in s.lines if x.get("n") != line["n"]], line][-LINES_KEPT:]
        if keep:
            self._kept(s)
        self._push(s, {"line": line})

    def _kept(self, s: Sheet) -> None:
        """The chat written whole to the room's page folder, for after a restart."""
        try:
            s.put(CHAT, json.dumps([{k: v for k, v in x.items() if k != "parts"} for x in s.lines], ensure_ascii=False))
        except OSError as e:
            log.warning("page %s: the chat not written: %s", s.room.name, e)

    def _push(self, s: Sheet, op: dict[str, Any]) -> None:
        for q in list(s.tabs):
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(op)

    def close(self) -> None:
        """yerkd stops: every tab's feed ends, so an open tab never holds the HTTP server's stop; the tab reconnects to the
        next start."""
        self.closing = True
        for s in self.sheets.values():
            self._push(s, {"closing": True})

    async def stream(self, room: str, beat: float = 15.0) -> AsyncIterator[bytes]:
        """A tab's feed, one JSON object a line: the whole state first, then each line said and each thing drawn, and a
        blank line every `beat` seconds so a dead connection is seen; it ends when yerkd stops (close)."""
        s = self.sheets[room]
        self.loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1000)
        s.tabs.append(q)
        try:
            yield (json.dumps(s.state(), ensure_ascii=False) + "\n").encode()
            while not self.closing:
                try:
                    op = await asyncio.wait_for(q.get(), beat)
                except asyncio.TimeoutError:
                    yield b"\n"
                    continue
                if op.get("closing"):
                    return
                yield (json.dumps(op, ensure_ascii=False) + "\n").encode()
        finally:
            with contextlib.suppress(ValueError):
                s.tabs.remove(q)


class Mirror:
    """A room's channel with its page beside it: every call goes to the channel as before, and the room's replies, notices and
    sends to itself also render on the page, each with the messages it answers (`inbound`; a send's, its turn's, comma-joined
    as send_file takes them), so only its answers to what was said there are bubbles, and a turn's end, said or silent, takes
    the page's typing mark away (Page.said, Page.ended). The marks on a message (taken, waiting, unwait) are no-ops on the
    page, which draws none: they go to the channel under it as every other call does, which marks only its own messages."""

    def __init__(self, inner: Any, page: Page):
        self.inner, self.page = inner, page

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def reply(self, room: str, text: str, inbound: list[str], card: str | None = None, key: str | None = None) -> list[str]:
        ids: list[str] = self.inner.reply(room, text, inbound, card, key)
        self.page.said(room, text, inbound=inbound)
        return ids

    def notice(self, room: str, text: str, inbound: list[str], card: str | None = None, key: str | None = None) -> list[str]:
        ids: list[str] = self.inner.notice(room, text, inbound, card, key)
        self.page.said(room, text, "notice", inbound)
        return ids

    async def send_text(self, room: str, text: str, key: str | None = None, inbound: str = "") -> list[str]:
        ids: list[str] = await self.inner.send_text(room, text, key, inbound=inbound)
        self.page.said(room, text, inbound=inbound.split(","), final=False)
        return ids

    def silent(self, room: str, inbound: list[str], card: str | None, key: str | None = None, how: str = "") -> list[str]:
        ids: list[str] = self.inner.silent(room, inbound, card, key, how)
        self.page.ended(room, inbound)
        return ids


def opener(conf: dict[str, Any]) -> list[str]:
    """The command that opens an address on the owner's screen, the address added last: [page] open in yerkd.toml (a list:
    the command and its arguments), else the box's own: wslview or Windows' url.dll under WSL, open on a Mac, xdg-open on a
    Linux desktop with a display; [] on a box with no screen to open it on."""
    own = dict(conf.get("page") or {}).get("open")
    if isinstance(own, list) and own and all(isinstance(x, str) and x for x in own):
        return list(own)
    if sys.platform == "darwin":
        return ["open"]
    if any(os.path.exists(f"/proc/sys/fs/binfmt_misc/{n}") for n in ("WSLInterop", "WSLInterop-late")):
        return [w] if (w := shutil.which("wslview")) else list(WSL_OPEN) if os.path.exists(WSL_OPEN[0]) else []
    x = shutil.which("xdg-open")
    return [x] if x and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) else []


def wsl() -> bool:
    """The box is WSL, its screen Windows' own, where place puts the page on a named screen (the opener's own test)."""
    return sys.platform == "linux" and any(os.path.exists(f"/proc/sys/fs/binfmt_misc/{n}") for n in ("WSLInterop", "WSLInterop-late"))


def screen_name(said: Any) -> str:
    """A screen the owner names, as place takes it: left, middle, right or primary, or its number from the left (1 to 9);
    "" for none named, ValueError in words for one that is neither."""
    name = str(said or "").strip().lower()
    if name and name not in SCREENS and not re.fullmatch(r"[1-9]", name):
        raise ValueError(words.PAGE_SCREEN.format(screen=words.no_paths(name)[:40]))
    return name


def place(url: str, screen: str, room: str, seconds: float = PLACE_SECONDS, file: bool = False) -> dict[str, Any]:
    """`url` opened on the owner's named screen of the PC under WSL (PLACE_PS1): a window of its own of the default browser,
    maximized there and raised without the focus, the display woken first; {"ok": True, the screen's number, count and
    rectangle, "locked"} once it is there, else {"ok": False, "opened": whether the browser was started, "why": in words}.
    `file`: `url` is a room's file by its Windows path (show), its window the browser's new one."""
    env = {**os.environ, "YERK_PAGE_URL": url, "YERK_PAGE_SCREEN": screen, "YERK_PAGE_ROOM": room, "YERK_PAGE_FILE": "1" if file else "",
           "WSLENV": ":".join(x for x in (os.environ.get("WSLENV", ""), "YERK_PAGE_URL/w:YERK_PAGE_SCREEN/w:YERK_PAGE_ROOM/w:YERK_PAGE_FILE/w") if x)}
    script = base64.b64encode(PLACE_PS1.encode("utf-16-le")).decode()
    try:
        p = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", script],
                           capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL, env=env)
    except subprocess.TimeoutExpired:          # the browser may be up: never opened again
        return {"ok": False, "opened": True, "again": False, "why": words.PAGE_OPEN_SLOW.format(n=round(seconds))}
    except OSError as e:
        return {"ok": False, "opened": False, "again": True, "why": words.PAGE_OPEN_FAILED.format(why=e.strerror or type(e).__name__)}
    try:
        got = json.loads((p.stdout.strip().splitlines() or [""])[-1])
        assert isinstance(got, dict)
    except (ValueError, AssertionError):       # PowerShell itself failed, before the script ran
        said = (p.stderr or p.stdout).strip().replace(url, "the address")
        return {"ok": False, "opened": False, "again": True,
                "why": words.PAGE_OPEN_FAILED.format(why=said.splitlines()[-1][-200:] if said else words.PAGE_OPEN_SILENT)}
    if got.get("ok") is True:
        return {"ok": True, **{k: int(got.get(k) or 0) for k in ("n", "of", "x", "y", "w", "h")}, "locked": got.get("locked") is True}
    why = {"screen": words.PAGE_NO_SUCH_SCREEN.format(screen=screen, n=got.get("of", 0)), "browser": words.PAGE_NO_BROWSER,
           "window": words.SHOW_NO_WINDOW if file else words.PAGE_NO_WINDOW, "moved": words.PAGE_NOT_MOVED.format(screen=screen)}.get(str(got.get("error")))
    opened = got.get("opened") is True         # the opener opens it instead only when nothing did and the screen is there
    return {"ok": False, "opened": opened, "again": not opened and got.get("error") != "screen", "locked": got.get("locked") is True,
            "why": why or words.PAGE_OPEN_FAILED.format(why=str(got.get("why") or words.PAGE_OPEN_SILENT).replace(url, "the address")[:200])}


def windows_path(p: Path, seconds: float = OPEN_SECONDS) -> str:
    r"""A file of the box's as Windows reads it under WSL (\\wsl.localhost\DISTRO\...), as `wslpath -w` says it; "" when it
    cannot. A name's character Windows forbids comes back as the stand-in WSL's share shows, so no quote reaches the script."""
    try:
        r = subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    said = r.stdout.strip()
    return said if r.returncode == 0 and said.startswith("\\\\") and "\n" not in said and '"' not in said else ""


def mac(conf: dict[str, Any], port: int, servers: Any = (), state: Path | None = None) -> tuple[list[str], str] | str:
    """The way to the Mac for an open there (where mac): the ssh command whose stdin is the Mac's script (MAC_SSH to
    [page] mac, else [imessage] host, the text tool's way to the same Mac, else the Mac an owner room's add-on reaches,
    addon_mac) and yerkd's address as the Mac reaches it (reach), since 127.0.0.1 there is the Mac; else why not, in words."""
    pg = dict(conf.get("page") or {})
    if not (host := str(pg.get("mac") or dict(conf.get("imessage") or {}).get("host") or "").strip() or addon_mac(servers, state)):
        return words.PAGE_NO_MAC
    try:
        base = reach(conf, port)
    except ValueError as e:
        return str(e)
    return ([*MAC_SSH, host, "/bin/bash", "-s"], base) if base else words.PAGE_NO_ADDRESS


def addon_mac(servers: Any, state: Path | None = None) -> str:
    """The owner's Mac as an owner room's add-on reaches it by ssh, for an open there with neither key set: `ssh` in
    addon_file's mac.json; "" when none names one."""
    return str(addon_file(servers, state).get("ssh") or "")


def addon_file(servers: Any, state: Path | None = None, name: str = MAC_FILE) -> dict[str, Any]:
    """The MAC_FILE beside a server's script whose `ssh` is a host or user@host (SSH_HOST), never an option, its keys as it
    has them (`servers`: the owner rooms' MCP tables; the hands plug-in keeps its mac tool's host there, and the Mac's
    texts bridge beside it, texts.reach); another `name`, the first such file's keys whole (handoff's assistant.json). Only
    a file of the owner's that no other user may write (its group the owner's own) and none under Yerk's state folder, where
    each room's folder is, so neither a room nor another user steers the ssh, the one-time address it carries, a text or a
    command; {} when none names one."""
    for srv in (x for x in servers if isinstance(x, dict)):
        said = [srv.get("command"), *(a if isinstance(a := srv.get("args"), list) else [])]
        for f in (Path(x).parent / name for x in said if isinstance(x, str) and x.startswith("/")):
            try:
                st = f.stat()
                g = grp.getgrgid(st.st_gid)
                shared = st.st_mode & 0o020 and (g.gr_mem or g.gr_name != pwd.getpwuid(st.st_uid).pw_name)    # a group not the owner's own
                if st.st_uid != os.getuid() or st.st_mode & 0o002 or shared or state is not None and f.resolve().is_relative_to(state.resolve()):
                    continue
                host = str((got := json.loads(f.read_text())).get("ssh") or "").strip()
            except (OSError, ValueError, KeyError, AttributeError):
                continue
            if name != MAC_FILE:
                return dict(got)
            if SSH_HOST.fullmatch(host):
                return {**got, "ssh": host}
    return {}


@functools.lru_cache(maxsize=1)
def tailnet() -> str:
    """The box's own tailnet address as `tailscale ip -4` prints it, "" when it is on none (no tailscale, or it is down):
    asked once a run, since yerkd binds its sockets once; only an address in the tailnet's own range (TAILNET) is taken,
    never a LAN's, which would carry the page and its key plain."""
    try:
        said = subprocess.run(TAILSCALE_IP, capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout
        ip = ipaddress.ip_address(said.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return ""
    return str(ip) if any(ip in n for n in TAILNET) else ""


def listen(conf: dict[str, Any]) -> str:
    """[page] listen: the box's tailnet or LAN address yerkd also serves the page's routes on, beside loopback, else, when it
    names none, the box's own tailnet address (tailnet); "" when it names loopback (the page on loopback alone, as /mcp and
    /hook always are) or names none on a box on no tailnet. ValueError in words for one that is not such an address: a
    wildcard (every network the box is on), a public one (the page on the internet in plain text) or a host name (it could
    resolve elsewhere; `tailscale ip -4` prints the address)."""
    if not (said := str(dict(conf.get("page") or {}).get("listen") or "").strip()):
        return tailnet()
    try:
        ip = ipaddress.ip_address(said.strip("[]") if said != "localhost" else "127.0.0.1")
    except ValueError:
        raise ValueError(words.PAGE_LISTEN_NAME.format(x=said[:60])) from None
    if ip.is_unspecified or ip.is_global or ip.is_multicast:
        raise ValueError((words.PAGE_LISTEN_EVERY if ip.is_unspecified else words.PAGE_LISTEN_PUBLIC).format(x=said))
    return "" if ip.is_loopback else str(ip)


def reach(conf: dict[str, Any], port: int) -> str:
    """yerkd as another screen reaches it (a Mac, a phone), the base of the page's address there: [page] address,
    the box's tailnet or LAN host (yerkd's port when it names none), else [page] listen's address on yerkd's port; "" when
    neither names one. ValueError in words for one that is not an address."""
    if not (said := str(dict(conf.get("page") or {}).get("address") or "").strip()):
        return f"http://[{ip}]:{port}" if ":" in (ip := listen(conf)) else f"http://{ip}:{port}" if ip else ""
    try:
        u = urlsplit(said if "://" in said else f"http://{said}")
        at = u.port or port
    except ValueError:                        # a port that is not one, or a bracket left open
        raise ValueError(words.PAGE_NO_ADDRESS) from None
    if u.scheme not in ("http", "https") or not u.hostname or u.path not in ("", "/") or u.query:
        raise ValueError(words.PAGE_NO_ADDRESS)
    return f"{u.scheme}://{f'[{u.hostname}]' if ':' in u.hostname else u.hostname}:{at}"


def bind(host: str, port: int, free: bool = False) -> tuple[socket.socket, bool]:
    """A socket of yerkd's HTTP server on host:port (SO_REUSEADDR, as uvicorn binds its own), for its serve to listen on, and
    whether the box has that address now: one it lacks yet (its tailnet still coming up at boot) is bound all the same,
    `free` (FREEBIND), so the page is served there the moment the address comes up, with no restart. OSError if it will not."""
    ip = ipaddress.ip_address(host)
    s = socket.socket(socket.AF_INET6 if ip.version == 6 else socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if free:
            s.setsockopt(socket.SOL_IP, FREEBIND, 1)
        s.bind((str(ip), port))
    except OSError as e:
        s.close()
        if free or e.errno != errno.EADDRNOTAVAIL or not FREEBIND:
            raise
        return bind(host, port, True)
    return s, not free


def sockets(conf: dict[str, Any], port: int) -> list[socket.socket]:
    """yerkd's own sockets when [page] listen names the box's tailnet or LAN address (listen): loopback's, which serves all
    of yerkd, then that address's on the same port, which serves the page's routes alone (mcp_server.Guard's `beside`), so
    the Mac and phone reach the page and nothing else; [] (uvicorn binds loopback alone, as ever) when it names
    none, or one that is not such an address or will not bind, said in the log, the page then on loopback alone."""
    try:
        if not (host := listen(conf)):
            return []
        far, up = bind(host, port)
    except (ValueError, OSError) as e:
        log.warning("page: on loopback alone: %s", f"{host} will not take port {port}: {e.strerror or e}" if isinstance(e, OSError) else e)
        return []
    try:
        near, _ = bind("127.0.0.1", port)
    except OSError as e:
        far.close()
        raise SystemExit(f"yerkd: port {port} on 127.0.0.1 will not bind: {e.strerror or e}") from None
    log.info("page: on %s port %d too, its routes alone, beside loopback", host, port)
    if not up:
        log.warning("page: the box has no address %s yet (its tailnet still coming up, or not this box's); the page is there once it has", host)
    if not any(ipaddress.ip_address(host) in n for n in TAILNET):
        log.warning("page: %s is not a tailnet address, so the page and its key cross that network unencrypted", host)
    return [near, far]


def open_on_screen(cmd: list[str], url: str, seconds: float = OPEN_SECONDS, script: str = "") -> str:
    """`url` opened with the opener `cmd` (opener), the address added last, or, with `script` (MAC_OPEN), in that script on
    cmd's stdin (the Mac's ssh, mac), on no command line: "" when it opened, else why not, in words."""
    if not cmd:
        return words.PAGE_NO_SCREEN
    how: dict[str, Any] = {"input": script.format(url=shlex.quote(url))} if script else {"stdin": subprocess.DEVNULL}
    try:
        p = subprocess.run(cmd if script else [*cmd, url], capture_output=True, text=True, timeout=seconds, **how)
    except subprocess.TimeoutExpired:
        return words.PAGE_OPEN_SLOW.format(n=round(seconds))
    except OSError as e:
        return words.PAGE_OPEN_FAILED.format(why=e.strerror or type(e).__name__)
    said = (p.stderr or p.stdout).strip().replace(url, "the address")[-200:]
    if p.returncode == 255 and script:        # ssh's own: the Mac asleep, off the network or refusing the key
        return words.PAGE_MAC_SSH.format(why=said.splitlines()[-1] if said else words.PAGE_OPEN_SILENT)
    return "" if p.returncode == 0 else words.PAGE_OPEN_FAILED.format(why=said or words.PAGE_OPEN_SILENT)


def address(state: Path, room: str, here: bool = False) -> str:
    """The address a room's page opens at, the room and its key in the fragment: yerkd's port from its yerkd.json, on the
    host other screens reach it at when yerkd names one there (its `page`, reach), else, or `here`, the box's 127.0.0.1."""
    try:
        port = int((st := json.loads((state / "yerkd.json").read_text()))["port"])
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit(words.PAGE_NO_DAEMON) from None
    if not (key := read_secret(state / "secrets" / "pages" / f"{room}.secret")):
        raise SystemExit(words.PAGE_NO_KEY.format(room=room))
    base = "" if here else str(st.get("page") or "")
    return f"{base or f'http://127.0.0.1:{port}'}{PATH}#room={room}&key={key}"
