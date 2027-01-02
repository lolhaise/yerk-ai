"""Workers: a heavy job moves out of the room into a worker, a headless `claude -p` run with a progress card of its own that reports
back when it ends. Each is one systemd transient unit, `yerk-worker-<id>`, so it outlives turns and daemon restarts.

- A start makes a staging folder <root>/<id> (BRIEF.md, PROMPT.md, worker.json, TASKS.md), a ledger row, the card and the unit, capped in time and memory.
- The unit sees the state folder, the owner's folder and the code that runs read-only, its own folder writable and no secret but its account's token
  (Systemd.sandbox, closed, walled): a worker writes a change to either as a file of its own, and its room puts it in place.
- The card shows its TASKS.md as the worker ticks it: an inotify watch on the folder wakes the daemon. Its words come from words.py.
- At its end exit.json (ExecStopPost) settles the card, then ONE relay turn tells the room, alone and once it is idle; a last line of NO_REPLY ends quiet.
- One heavy worker an account ([workers] per_account): one more takes a free account or waits in line (move, next_in_line), as all do while hold.py holds.
- A room with people starts workers of its own only, always hidden from the home (Systemd.back), their add-ons in a unit outside (serve_addons).
- A daemon start re-attaches from the ledger and the unit list; a relay turn cut open is asked once more, never a third time (retell)."""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import io
import json
import logging
import os
import re
import shlex
import secrets
import shutil
import site
import socket
import sqlite3
import stat
import struct
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Sequence

from . import cuts, hold, logins, memory, nolink, owngit, scope, words
from .walls import WALL, room_browser  # noqa: F401  (moved: walls.py)
from .accounts import TOKEN_ENV, Account, Cooldowns, account_env, pick
from .card import ROWS_SHOWN, short
from .config import EFFORTS, OWNER_AUDIENCE, PACKAGE, TOLD_COST, Unread, audience, clamped_window, kept_json, load_toml, owner_alone, room_settings, uncapped, write_private
from .context import layer_dir
from .engine import CRASHED, Turn, answers, claude_bin, count_of, total_of
from .gates import ALWAYS, BIN, EXTERNAL, GATE_FILES, room_external
from .jobrun import ENV_KEEP
from .ledger import Ledger
from .lifted.classify import FailureTable
from .room import AS, GO_ON, LATE, PEOPLE, REPAIR, TRUST, WHOLE, CardText, Inbound, asker, begun, go_on, goes, mends
from .usage import reset_at

log = logging.getLogger("yerk.workers")
UNIT = "yerk-worker-"
UNSTARTED = "the unit never started; the card says so"   # a worker that did not start: why no relay
NO_CARD = "started with no card: its result is its room's to read (`worker` wait)"   # one with no card (uncarded): why no relay
SHORT_CAP = 5.0                                # minutes a worker with no card runs at most: a short check inside a turn
SHORT_MOST = 4                                 # and of one room's at once at most, since none of them waits in a line
# seconds one `wait` waits for a worker's end, under the five minutes Claude Code gives by default to a call to an HTTP MCP
# server that sends nothing meanwhile and the ten a room's call to Yerk's has (mcp_server.room_config), and seconds between
# its looks at the ledger
WAIT, WAIT_STEP = 240.0, 0.5
EXIT, TASKS, REPORT, PROBLEMS = "exit.json", "TASKS.md", "REPORT.md", "problems.jsonl"
# a worker's git worktrees in its folder, by the names every need brief gives them (needs.py): `wt`, Yerk's, and
# `<plug-in>-wt`, a plug-in's; an owner room's Read, Grep and Glob reach them, and the worker's own files too except in a sealed room (Yerkd.worker_reads)
WORKTREES = ("wt", "*-wt")
COMMITS = 10                                   # the newest commits the report reads on a worktree's branch (branch)
TOOLS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "TodoWrite"]
TICK = re.compile(r"^\s*[-*+]\s*\[([ xX])\]\s*(.+?)\s*$")
WORKER_TOOLS = ("recall", "read_memory")       # the Yerk AI tools [workers] yerk_tools may give a worker beside ALWAYS: read-only
# a problem a worker files (its server's `problem`, a JSON line each in PROBLEMS): its kinds, anything else "other"; the characters
# kept of its words, after the mask, and the most the mask reads; and, as the daemon reads the file (file_problems), the bytes and
# the lines of one worker it takes at most and the seconds one line's post may take
PROBLEM_KINDS, PROBLEM_MOST, PROBLEM_READ = ("task", "file", "credential", "tool", "network", "other"), 300, 2000
PROBLEM_BYTES, PROBLEM_LINES, PROBLEM_WAIT = 64 << 10, 10, 20.0
PROBLEM_AGAIN, PROBLEM_DAY = 300.0, 86400.0    # seconds: from a post the room refused to the next try, and how long it is tried
# the mask of a problem's words, beside the masker's own shapes (problem_of, in its order; every pattern here is linear in the text).
# What no screen shows: the format characters and joiners, the blank letters, the variation selectors, every TAG character (a flag's
# too), the private ones; and a terminal's codes, each whole
UNSEEN = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164\ue000-\uf8ff\ufe00-\ufe0f"
                    "\ufeff\uffa0\ufff9-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
                    r"|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[ -/]*[0-~]")
PEM = re.compile(r"(?<!-)-+\s?BEGIN[A-Z0-9 ]*PRIVATE KEY[A-Z ]*-*.*?(?:--\s?END[A-Z0-9 ]*-*|\Z)", re.S)    # a private key, its body too
# a run of white space or of what moves a terminal, a shell's backslash before it: one space where it is spaces alone, else a break
GAP = re.compile(r"(?:\\(?=[\r\n]))?[\s\x00-\x1f\x7f-\x9f]+")
BREAK = re.compile("(\n|[\ud800-\udfff\ufffd]+" r"|(?<!\\)\\+(?:[nrt]|u[0-9a-fA-F]{4}|(?:x1b|u001b|033|e)\[[0-9;]*[A-Za-z]|x[0-9a-fA-F]{2}))")    # a break, half a character, one spelled out
CODES = re.compile(r"((?i:(?<![a-z])(?:error|exit|status|return|https?)[\[( _-]{0,3}code)[\"']?(?:\s?[:=]|\s(?:is|was|of))?\s?[\"'(]?\d{1,10}(?![\w-]))")
GIANT = re.compile(rf"(?<!\S)(?=[A-Za-z]*[^\sA-Za-z])\S{{{PROBLEM_MOST + 1},}}")     # a word longer than all that is kept, letters alone aside
# a value by the name before it, in any case and after any letter, quoted or not; by its flag; before an address's @. Each pattern's
# group 1 stays, the value after it goes; the quoted ones by name are tried before the masker, which would take one word of it
SECRET_NAME = (r"(?i:pass(?:words?|wd|phrase|code)?|pwd|(?<![a-z])pw|secrets?|token(?:s(?!\W{1,4}\d))?|credentials?"
               r"|(?:api|access|private|signing|encryption|auth)[ _-]?keys?|otp|pin|cookies?|authorization)")
# what stands in a value's and a long word's place, each one private character until the end (MARKS), so the text never grows under
# the mask and none of a worker's can be one (UNSEEN); and what is withheld already, left alone
OUT, LONG_OUT, MARKS = "\ue000", "\ue001", {0xe000: "[value withheld]", 0xe001: "[long word withheld]"}
HELD = r"(?!\[[a-z -]{1,24} withheld|[\ue000\ue001])"
QUOTE, TO_QUOTE = r"(?P<b>\\*)(?P<q>[\"'`])", r"(?:(?!(?<!\\)(?P=b)(?P=q)).)+"       # an opening quote, then all before its own closing one
BY_NAME = (rf"{SECRET_NAME}(?:[_-]\w{{1,24}}|[A-Z]\w{{0,24}})?(?:\\*[\"'`]|&quot;|&#34;|%22)?\s?(?:[-=]>|:=|[:=>|]|%3[AaDd])\s?"     # <password>X too, a table's row,
           r"(?:[|>][-+]?\s)?+(?:(?i:bearer|basic|token|digest)\s)?+")                                                          # YAML's block, a login header
SHOWS = r"(?=\S*\d)(?=\S*[A-Za-z!@#$%^&*+~])"                                       # a value that shows itself: a digit, and a letter or a mark
BY_NAME_QUOTED = re.compile(rf"({BY_NAME}{QUOTE}){HELD}{TO_QUOTE}", re.S)
VALUES = tuple(re.compile(x, re.S) for x in (
    rf"({BY_NAME}{QUOTE}){HELD}{TO_QUOTE}", rf"({BY_NAME})(?!\\*[\"'`]){HELD}\S+",
    rf"((?<![\w-])--?[\w-]{{0,24}}?{SECRET_NAME}(?:-\w{{1,24}})?\s{QUOTE}){HELD}{TO_QUOTE}",                         # --password "X"
    rf"((?<![\w-])--?[\w-]{{0,24}}?{SECRET_NAME}(?:-\w{{1,24}})?\s)(?![\"'`]|--?[a-z]){HELD}\S+",                   # --password X
    # -pX, no port, no path and none of the words that begin so; -p X, when X shows itself
    rf"((?<![\w-])-p)(?!(?:ath|arallel|ass|edantic|erm|i?pe|ort|r(?:e|i|o|une)|thread)\w*(?!\S)|(?:\d{{1,5}}[.:]){{0,6}}\d{{1,5}}(?:/\w{{3}})?(?!\S)){HELD}[^\s-]\S{{2,}}",
    rf"((?<![\w-])-p\s[\"']?+)(?!\S*[/:]){HELD}{SHOWS}\S{{4,}}",
    rf"((?<![\w-])(?:-u|--user(?:name)?)[\s=][\"']?+[^\s:]{{1,64}}:){HELD}\S+",                                    # -u app:X
    rf"((?:://|(?<![\w:/@.+-]))[\w.+%-]{{0,64}}:)(?!//){HELD}\S+(?=@[\w\[])",                                      # app:X@host, ://:X@host
    rf"({SECRET_NAME}(?:\s(?:for|of|to)\s\S{{1,40}})?\s(?:(?:is|was)\s)?[\"'`(]?+){HELD}{SHOWS}\S{{4,}}",              # "the password X is refused"
    rf"({SECRET_NAME}(?:\s(?:for|of|to)\s[^\s:=]{{1,40}})\s?[:=]\s?[\"'`]?+){HELD}\S+",                             # "password for app: X"
    rf"((?i:\bbearer)\s)(?!(?i:tokens?|auth\w*|scheme|header|credentials?|missing|expired|invalid|rejected|refused|failed)\b){HELD}\S{{6,}}", r"((?i:code)\\*[\"']?\s?[:=]\s?\\*[\"']?)\d{4,8}(?!\d)"))          # {"code": "482913"}
# the words of a text, what is withheld already each one of them; the parts of a plain path or file name, each one word with a number
# at most after it, a number, a time or a short id; its ending; and words as a sentence has them, which are no piece of a key
BITS = re.compile(r"([\ue000\ue001]|\[[a-z -]{1,24} withheld\]|[A-Za-z0-9+/=_%~-]+(?:(?:\.|::)[A-Za-z0-9+/=_%~-]+)*)")
PART = re.compile(r"(?:[A-Z]+|[A-Z]?[a-z]+(?:[A-Z][a-z]+)*)?\d{0,4}|\d{5,8}|\d{2,8}T\d{2,6}Z?|[0-9a-f]{6,8}")
PARTS, EXT = re.compile(r"[-_+=/%~.:]+"), re.compile(r"\.[A-Za-z]{1,7}\d?$")
WORD = re.compile(r"(?:[A-Z]?[a-z]+|[A-Z]+|)\d*(?:[-_/.](?:[A-Z]?[a-z]+|[A-Z]+|)\d*)*")
STARTS = re.compile(r"(?:sk-(?:ant|proj|svcacct)-|gsk_|gh[posu]_|github_pat_|xox[abprs]-|AKIA|AIza|ya29\.|[rs]k_live_|eyJ)[\w-]{2}")   # as a key known by its start
LONG, ODD, PIECE, NEAR = 16, 12, 6, 6          # characters: of a long word, of it in parts no word has, of a piece of one, between two pieces
# a path words.no_paths leaves: in quotes, spaces and all; after a scheme that is no web page's; after a colon; a Windows one
QUOTED = re.compile(r"([\"'`])(?:(?:~|\.{1,2})?/|[A-Za-z]:[/\\]|\\\\)[^\"'`]*\1")
SCHEME = re.compile(r"(?<![\w+.-])(?!https?:)([a-z][a-z0-9+.-]{1,15})://([^\s/\"'`<>]*)/([^\s\"'`<>]*)")
LOCAL = re.compile(r"(?<![\w/.])(?:~|\.{1,2})?(?:/(?:[\w.@+%,=~-]|\\ )+){2,}/?")
WINDOWS = re.compile(r"(?<!\w)(?:[A-Za-z]:|\\)\\+(?:[^\s\\\"'`<>|]+\\+)*([^\s\\\"'`<>|]*)")
ADDON = re.compile(r"^mcp__([A-Za-z0-9_-]+?)(?:__([A-Za-z0-9_-]+))?$")   # a room's add-on tool, or all of its server's
# a path a brief names: absolute or ~/, at a word's start or after an opening bracket, a quote, a backtick or "="; a closing
# bracket, a quote or a backtick ends it, and the sentence's punctuation after it is not part of it (NAMED_END)
NAMED, NAMED_END, WILD = re.compile(r"(?<![^\s(\[{<'\"`=])~?/[^\s'\"`()\[\]{}<>]*"), ".,;:!?", re.compile(r"[*?]")
CREDENTIAL = re.compile(r"key|token|secret|pass|auth|cookie|credential", re.I)   # an env name or header that hands one over
TAIL_MOST, TAIL_BLOCK = 8 << 20, 1 << 20       # bytes: the most of a stdout.jsonl read back for its last result event, a read's size
LAST_MOST = 200_000                            # characters of a last message that is a report (last_words): the masker's time on the loop, a fifth of a second
# bytes the daemon reads of a file in a worker's own folder (own_file), each caller's: TASKS.md for the card's rows, the head of
# REPORT.md for its first line, exit.json, a worktree's .git pointer; the report's text reads 4 bytes a character it shows
ROWS_MOST, LINE_MOST, EXIT_MOST, POINTER_MOST = 256 << 10, 64 << 10, 64 << 10, 8 << 10
PUMP_EVERY = 5.0                               # seconds between looks for an idle room with a relay waiting
TOGETHER_MOST = 30000                          # characters of the reminders and findings, or of the reports, told in one turn, at most (Workers.together)
REPLY_GROWS = 3                                # the one reply to several reports: as long as one's for each, and for this many at most (reply_cap)
YOUNG = 120.0                                  # seconds after its start a worker missing from the unit list is not lost yet
MEMORY_MAX = "4G"                              # a worker unit's memory ceiling (MemoryMax), no swap past it
TASKS_MAX = 1500                               # a worker unit's processes and threads at most (TasksMax), as a room's (cgroups.LIMITS)
HOLD_MOST = 60.0                               # [workers] hold_most: minutes a worker waits in line while the PC is held
WEEK_CEILING = 97.0                            # a worker moved off its full account goes only to one whose week reads under this
NEED_MOST = 2                                  # a need's workers at once on one account above [needs] at_once 1 (Pipeline.pick, most)
EARLY = 20.0                                   # seconds: a limit death this soon after its launch is a start that never ran (Yerkd.worker_limit)
CGROUP, OWN_CGROUP = Path("/sys/fs/cgroup"), Path("/proc/self/cgroup")   # cgroup v2: where a unit's memory.events is
SIZE, SUFFIXES = re.compile(r"([1-9][0-9]*)([KMGT]?)"), ("", "K", "M", "G", "T")   # a size as systemd reads it, base 1024
HOMES = ("open", "needs", "hidden")            # [workers] home: the owner's home as a worker's unit sees it (Systemd.sandbox)
GITS = ("own", "shared")                       # [workers] git: a hidden worker's git, a folder of its own (owngit.py) or the repository's (GIT_RW)
GIT_RW = ("objects", "refs", "logs", "FETCH_HEAD")   # all of .git a commit and a fetch write; the list of worktrees apart (Systemd._repo)
# told before it is met, to a worker whose home is hidden and whose room answers the owner alone (Workers.start): what its git reaches, and what of it
# goes back (Workers.hands_back)
GIT_WALL = ("- Git works in here, all of it, the name to commit under set already: each repository you are shown has a .git of your own in its place, so what "
            "you commit, fetch, tag or tidy stays in here while you run. As you end one branch of each goes back: the one your brief names, else the one your "
            "report's first line names (`branch NAME`). It goes back only as what it was with new commits on top, so never delete, amend, reset or "
            "rebase what was there. Any other branch you make or move stays in here.\n")
# told in its place where [workers] git is "shared": the rest of
# .git is read-only by decision, so git prints that packed-refs.lock could not be created and succeeds; workers that took it
# for a failure wrote files of their own under .git to see, and one left under refs/heads broke every later fetch
GIT_SHARED = ("- Git works in here: a worktree add, a commit, a merge and a fetch each write where they should. Some of them print that "
            "packed-refs.lock could not be created (Read-only file system): that is your unit's wall round the rest of .git, and "
            "nothing failed. Put no file of your own in any .git, not even to see whether git can: one there has broken every fetch "
            "of a repository.\n")
# told with it: RestrictSUIDSGID (WALLS) refuses openat2, which tar 1.35 opens what it unpacks with; Python's tarfile does not use it
TAR_WALL = ("- tar cannot unpack in here (\"Function not implemented\"): that is your unit's wall and nothing is broken, and "
            "`python3 -m tarfile -e FILE DIR` does it.\n")
# told before it is met, to a worker whose home is open (one it is hidden from sees no process but its own) where the kernel has the wall
# (scope.walled): its unit's signals reach only what it started, and a script that outlived its shell has the user's systemd for a parent
SIGNAL_WALL = ("- A signal from in here reaches only what your run started: kill, pkill and killall on any other process answer "
               "\"Operation not permitted\", which is your unit's wall and nothing broken. Stop a script of yours by its own number, "
               "never by its parent's: once its shell has ended, that parent is the system's own.\n")
# told beside the text about its folder to every worker but a room with people's (Workers._start): what nothing in its unit writes (Systemd.closed)
# and the way instead; {but}: its job's own folder in there (its spec's `writes`). To one whose home is open, what git does there too (GIT_SHARED)
CLOSED = ("- Nothing in here can write to the owner's private folder ({private}{but}) or the code Yerk AI runs from ({code}, and each add-on's own "
          "checkout): write a change to either as a file in your folder, and name it in your report with where it goes, for the room to put in place.")
CLOSED_GIT = (" Git still makes worktrees, commits and fetches from there, and a line of theirs that packed-refs.lock could not be created means nothing "
              "failed; it writes no config and deletes no branch.")
# git's own setting in an open unit's environment (claude_env). A branch cut from a remote's gets an upstream, which git writes to .git/config: where
# that is closed, `git worktree add -b NAME DIR origin/main` ended 255 with the branch made and no worktree (a month's builders typed it 137 times)
NO_UPSTREAM = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "branch.autoSetupMerge", "GIT_CONFIG_VALUE_0": "false"}
# outside the home, the doors a hidden home shuts with it (2026-11-24, each measured in a throwaway unit): /run empty and
# read-only but for the unit's own runtime folder (the user bus, rootless Docker, the SSH agent, the system bus, every service's
# socket, WSL's interop, tailscaled's: what nobody listed is shut too); /mnt empty (Windows' drives, and the whole disk again
# under WSLg); /dev/shm the unit's own; the cgroup tree, whose names are the services that run now (54 of them to a worker until
# 2026-12-17), empty but for the unit's own folder (own_cgroup, which its stop step reads); the journals (every other program's
# log) and /var/backups (the box's package state of the last days) not there. Each only when it is there; /tmp is the unit's own
# too (PrivateTmp). A room with people's shell is denied the same list (walls.wall), and a deploy's checks run behind it (check_props)
MNT = Path("/mnt")         # Windows' drives, and the whole disk again under WSLg: a people room's wall shuts it too (Yerkd.wall)
DOORS = ((Path("/run"), "empty"), (Path(f"/run/user/{os.getuid()}"), "own"), (MNT, "empty"), (Path("/dev/shm"), "own"),
         (CGROUP, "empty"), (Path("/var/log"), "gone"), (Path("/var/backups"), "gone"), (Path("/dev/vsock"), "gone"),
         (Path("/dev/fuse"), "gone"), (Path("/dev/dxg"), "gone"))
# what else a hidden unit may not do: sockets past FAMILIES (WSL's Windows side answers any process on the virtual machine's, the
# drives' file server too, with no path and no bus involved), by the other ABI or by io_uring either; a setuid program's rights;
# the owner's other processes (its list of them is its own, so none is seen, signalled or traced; process 1 of it is INIT, which
# reaps every orphan, and the command its child); the kernel's log; a write anywhere but its own folders.
# Not ProtectControlGroups: it lays the real tree, read-only, back over the empty one the DOORS put there.
# Not PrivateDevices (it leaves no pseudo-terminal, and a suite opens them), nor
# RestrictNamespaces (a run in bubblewrap makes them; what it inherits stays locked). Not PrivateIPC: under a user manager the unit's stop step
# cannot join its namespace ("Failed at step NAMESPACE"), so no exit.json is written and the worker never ends (seen 2026-11-24)
FAMILIES, NO_CALLS = "AF_UNIX AF_INET AF_INET6 AF_NETLINK", "~io_uring_setup io_uring_enter io_uring_register"
WALLS = ("PrivateTmp=yes", "PrivatePIDs=yes", "ProtectSystem=strict", "ProtectKernelTunables=yes", "ProtectKernelLogs=yes",
         "NoNewPrivileges=yes", "RestrictSUIDSGID=yes", "LockPersonality=yes", f"RestrictAddressFamilies={FAMILIES}",
         "SystemCallArchitectures=native", f"SystemCallFilter={NO_CALLS}", "SystemCallErrorNumber=ENOSYS")
CHECK_UNIT, CHECK_ENV = "yerk-deploy-check-", ("HOME", "USER", "LOGNAME", "LANG", "PATH")   # a deploy's walled check (checked)
CHECK_PASS = ("YERK_DENYLIST_FILE", "YERK_INDEX_SEEN")   # the two of the deploy's own variables its check is given, when set
OWN_CONFIG = ".claude-home"     # a hidden worker's Claude config folder, in its own folder (Systemd.own)
OWN_XDG = ".config-home"        # every other program's config folder, beside it (own): a Chromium with none it can write dies at its launch
# a people room's worker (Yerkd.people): its cap at most; its uv cache, where it stands; its memory token, add-on tables and their sockets, in its record
PEOPLE_CAP, OWN_UV, MEMORY_TOKEN, ADDONS, SOCKETS, ADDONS_UNIT = 45.0, ".uv-cache", "memory.token", "addons.json", "addons", "-addons"
ADDONS_WAIT = 10.0              # seconds its add-ons unit has to open its sockets before its worker's unit starts (Systemd.serve)
PEOPLE_ADDON = "YERK_PEOPLE_WORKER"   # 1 in the env of each add-on its add-ons unit serves (a people room's worker's alone): web_browser
                                    # then starts only with a room named, never on the worker's own folder
UNIT_GIT = ".git-unit"          # a hidden worker's worktree's .git from its end on (needs.tidy): out here it names another's record
# [workers] scratch (barred, carry): of its disk's blocks, the part that is free or no new worker stands there; the copies one carry makes of a file at most
LEAST, CARRIES = 0.15, 20
# the install's own sweep, which a worker's start runs now when that disk is under retention.EARLY free (Workers.sweep_early), and the seconds
# between two such starts at least
SWEEP, SWEEP_AGAIN = "yerk-retention.service", 600.0
# told to a worker with a ground, after its report's line (Workers.start); {report}: its record's
ON_DISK = ("- Your folder is on a disk for work that is thrown away: what must outlive it goes in the report, or in a folder inside it "
           "that holds a file named KEEP (one at your folder's own top keeps nothing). If a write there says \"No space left on device\", empty a big file of yours with `truncate -s 0 FILE` (a deleted "
           "one keeps its space for a day), or write the report to {report} and end.\n")


@dataclass
class Settings:
    """[workers] in the private yerkd.toml; every key optional."""
    root: Path
    cap_minutes: float = 65.0
    memory_max: str = MEMORY_MAX        # the unit's memory ceiling, no swap past it (Systemd.start); a size, see memory_max()
    tasks_max: int = TASKS_MAX          # its processes and threads at most; see tasks_max()
    model: str = ""                     # "" = the room's own model
    account: str = ""                   # "" = the first account in order that is not resting
    effort: str = ""                    # "" = the room's own effort; one of EFFORTS (config.py)
    tools: list[str] = field(default_factory=lambda: list(TOOLS))
    permission_mode: str = "bypassPermissions"     # headless: nobody is there to answer a prompt
    idle_seconds: float = 60.0          # the relay runs only after this long without a human message
    relay_message: int = 1500           # budgets.toml [relay]; 0, an uncapped install's: none
    relay_reply: int = 1500
    per_account: int = 1                # heavy workers at once on one account; the next waits in line (a need's workers counted apart)
    yerk_tools: list[str] = field(default_factory=list)   # read-only Yerk AI tools (WORKER_TOOLS); none by default
    home: str = "open"                  # one of HOMES; "hidden": the home empty but what a worker's job reaches; "needs": a need's workers only
    git: str = "own"                    # one of GITS, a hidden worker's; an open one's and a room with people's are as they are
    hold_minutes: float = hold.MINUTES  # [needs] hold_minutes: how old the hold file's time may be and still hold
    hold_most: float = HOLD_MOST        # past this many minutes in line a held worker starts anyway; 0: no limit
    hold_key: str = "[needs] hold"      # the key the hold file came from, as the machine room's line names it
    hold: str = ""                      # the hold file a worker's start waits on: [workers] hold when set, else [needs] hold; "" none
    compact_window: int | None = None   # its autoCompactWindow in tokens, clamped; None (unset): the starting room's; 0: the model's
    scratch: Path | None = None         # the folder on a disk of its own a new worker's ground is made in (ground); None: it stands in its record


def settings(state: Path, conf: dict[str, Any], budgets: dict[str, Any] | None = None,
             needs: dict[str, Any] | None = None) -> Settings:
    """[workers] as Settings; `needs`, the [needs] table, gives the hold file when [workers] hold is not set (even empty:
    off) and the hold's minutes."""
    relay, whole, needs = (budgets or {}).get("relay", {}), uncapped(budgets or {}), needs or {}
    own = "hold" in conf                                 # [workers] hold = "" turns the worker hold off
    return Settings(root=Path(str(conf.get("root", state / "workers"))).expanduser(),
                    cap_minutes=float(conf.get("cap_minutes", 65.0)), model=str(conf.get("model", "")),
                    account=str(conf.get("account", "")), effort=str(conf.get("effort", "")), tools=list(conf.get("tools", TOOLS)),
                    permission_mode=str(conf.get("permission_mode", "bypassPermissions")),
                    idle_seconds=float(conf.get("idle_seconds", 60.0)),
                    relay_message=0 if whole else int(relay.get("message", 1500)), relay_reply=0 if whole else int(relay.get("reply", 1500)),
                    per_account=max(1, int(conf.get("per_account", 1))), yerk_tools=yerk_tools(conf), memory_max=memory_max(conf),
                    tasks_max=tasks_max(conf),
                    home=home(conf), git=git(conf), hold=str((conf if own else needs).get("hold") or ""),
                    hold_key="[workers] hold" if own else "[needs] hold",
                    hold_minutes=hold.minutes(needs.get("hold_minutes"), hold.MINUTES),
                    hold_most=hold.minutes(conf.get("hold_most"), HOLD_MOST),
                    compact_window=int(conf["compact_window"] or 0) if "compact_window" in conf else None, scratch=scratch(conf, state))


def scratch(conf: dict[str, Any], state: Path) -> Path | None:
    """[workers] scratch, None when it is not set: an absolute folder (after ~), its links read, that is neither the state folder,
    in it nor holding it; any other value stops yerkd at its start, as a home misspelt does, since a worker would then stand in
    the current folder of whoever started yerkd, or among the rooms' own."""
    if "scratch" not in conf:
        return None
    at, own = Path(os.path.expanduser(str(conf["scratch"]))), state.expanduser().resolve()
    if not at.is_absolute() or (real := at.resolve()).is_relative_to(own) or own.is_relative_to(real):
        raise SystemExit(f"yerkd.toml: [workers] scratch must be an absolute folder outside the state folder and not around it, not {conf['scratch']!r}")
    return real


def home(conf: dict[str, Any]) -> str:
    """[workers] home, one of HOMES; any other value stops yerkd at its start, since a wall misspelt is no wall."""
    if (v := str(conf.get("home", "open"))) not in HOMES:
        raise SystemExit(f"yerkd.toml: [workers] home must be one of {', '.join(HOMES)}, not {v!r}")
    return v


def git(conf: dict[str, Any]) -> str:
    """[workers] git, one of GITS; any other value stops yerkd at its start, as a home misspelt does."""
    if (v := str(conf.get("git", "own"))) not in GITS:
        raise SystemExit(f"yerkd.toml: [workers] git must be one of {', '.join(GITS)}, not {v!r}")
    return v


def reach(repos: Sequence[Path], gate: str = "", trash: Sequence[str] = ()) -> list[tuple[Path, str]]:
    """What a hidden home gives back of itself besides the worker's own folder and account, as (path, "ro" | "rw" | "repo"): every repository
    a need is built in (a "repo": Systemd._own, or _repo where [workers] git is shared), uv with its pythons, its tools and the workers' own cache, each
    python's user site-packages (the trash a delete becomes runs from them), Playwright's browsers and the pull request gate."""
    data, cache = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"), uv_cache().parents[1]
    out = [(Path(r), "repo") for r in repos] + [(Path(t), "ro") for x in ("uv", "uvx", *trash[:1]) if (t := shutil.which(x))]
    out += [(uv_cache(), "rw"), (data / "uv", "ro"), *((p, "ro") for p in sites()),
            (Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or cache / "ms-playwright"), "ro")]
    return out + ([(Path(gate).expanduser(), "ro")] if gate else [])


def sites() -> list[Path]:
    """Each python's user site-packages, as a hidden unit binds them back read-only (reach, Systemd.back)."""
    return sorted({Path(site.getusersitepackages()), *(Path(site.getuserbase()) / "lib").glob("python3*/site-packages")})


def pythons() -> list[Path]:
    """The python the daemon runs, as a people room's worker's unit binds it back read-only: its venv, its base install as
    named and as resolved, and the install its interpreter's file resolves to."""
    return list(dict.fromkeys(Path(p) for p in (sys.prefix, sys.base_prefix, Path(sys.base_prefix).resolve(), Path(sys.executable).resolve().parents[1])))


def uv_cache() -> Path:
    """The uv cache hidden workers share, never the owner's: uv links what it installs to its cache, so the owner's holds the
    running daemon's own files (2026-11-24: 3,382 of its venv), and a worker that wrote there would write what runs outside."""
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "yerk" / "uv"


def resolver(at: Path = Path("/etc/resolv.conf"), doors: Sequence[Path] | None = None) -> list[Path]:
    """The file that says where DNS is, when it lives under one of `doors`, the DOORS when none are named (systemd-resolved's
    in /run, WSL's in /mnt): bound back read-only, or a hidden worker finds no host; a people room's wall re-opens it the same
    way under the doors it shuts (walls.wall)."""
    real = at.resolve()
    return [real] if real.is_file() and any(real.is_relative_to(p) for p in ([d for d, _ in DOORS] if doors is None else doors)) else []


def doors() -> list[str]:
    """Each of the DOORS that is there shut as its kind says, then the resolver's file back: a hidden unit's (walled) and a
    deploy check's (check_props)."""
    shut = {"own": "TemporaryFileSystem={}:mode=0700", "gone": "InaccessiblePaths={}", "empty": "TemporaryFileSystem={}:ro"}
    return [*(shut[how].format(p) for p, how in DOORS if p.exists()), *(f"BindReadOnlyPaths={p}" for p in resolver())]


def own_cgroup(unit: str) -> Path:
    """Where this user's manager keeps the cgroup of a service started with no slice named, as every worker's is (Systemd.start):
    its memory.events is how its stop step counts what the kernel killed for memory (oom_kills)."""
    uid = os.getuid()
    return CGROUP / "user.slice" / f"user-{uid}.slice" / f"user@{uid}.service" / "app.slice" / f"{unit}.service"


def twins(table: Path = Path("/proc/self/mountinfo")) -> list[Path]:
    """Where the root's whole disk is mounted a second time (WSL's /mnt/wslg/distro): there every path has another name, so what a
    unit hides by its own stays readable by that one."""
    with contextlib.suppress(OSError, IndexError):
        rows = [r.split() for r in table.read_text().splitlines() if r.strip()]
        disk = [r[2] for r in rows if r[4] == "/"][-1]
        return [Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), r[4])) for r in rows if r[2] == disk and r[3] == "/" and r[4] != "/"]
    return []


def memory_max(conf: dict[str, Any]) -> str:
    """[workers] memory_max, a worker unit's memory ceiling: a whole number of bytes, or one with K, M, G or T after it (any
    case, base 1024, as systemd reads MemoryMax). Anything else (a word, a fraction, a percentage, infinity, zero, past 64
    bits) never reaches systemd: dropped with a warning, as a wrong yerk_tools name is, and the default used."""
    value = conf.get("memory_max", MEMORY_MAX)
    text = str(value).strip().upper() if isinstance(value, (int, str)) and not isinstance(value, bool) else ""
    if (m := SIZE.fullmatch(text)) and int(m[1]) * 1024 ** SUFFIXES.index(m[2]) < 2 ** 64:
        return text
    log.warning("workers: memory_max %r is not a size; a worker gets %s", value, MEMORY_MAX)
    return MEMORY_MAX


def tasks_max(conf: dict[str, Any]) -> int:
    """[workers] tasks_max, how many processes and threads a worker's unit may hold: a whole number above 0, anything else the default with a warning."""
    value = conf.get("tasks_max", TASKS_MAX)
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 63:
        return value
    log.warning("workers: tasks_max %r is not a count; a worker gets %d", value, TASKS_MAX)
    return TASKS_MAX


def yerk_tools(conf: dict[str, Any]) -> list[str]:
    """[workers] yerk_tools, kept to WORKER_TOOLS: any other name (send, hold, worker, schedule) is
    dropped with a warning, never given."""
    want = [str(t).removeprefix("mcp__yerk__") for t in conf.get("yerk_tools", [])]
    for t in want:
        if t not in WORKER_TOOLS:
            log.warning("workers: yerk_tools %r is not given to a worker; only %s are", t, ", ".join(WORKER_TOOLS))
    return [t for t in WORKER_TOOLS if t in want]


def walled_trash(gate: dict[str, Any], folder: Path) -> dict[str, Any]:
    """A hidden home's gate: the owner's Trash is not there and the state folder is not either, so trash-cli's `trash` puts a
    worker's deletes in its own folder's .trash (in a throwaway unit of 2026-11-10: exit 74 without it, 0 with it)."""
    t = list(gate.get("trash") or [])
    return {**gate, "trash": [*t, "--trash-dir", str(folder / ".trash")]} if t and os.path.basename(t[0]) in ("trash", "trash-put") else gate


CLEANS = shlex.join([sys.executable, "-I", "-S", str(PACKAGE / "hidden.py")])   # a worker's PostToolUse hook, before its folder: the standard library alone


def gate_settings(folder: Path, window: int = 0, shell: dict[str, Any] | None = None) -> Path:
    """A worker's --settings: the room's gates as one local process before every tool call (gates.py worker-hook), and hidden.py
    after it, which takes out the characters a screen does not show and says how much of the cap has gone (clock.py). `window`:
    its autoCompactWindow, 0 for none; `shell`: a people room's worker's sandbox (walled_shell)."""
    cmd = shlex.join(["env", f"PYTHONPATH={PACKAGE.parent}", sys.executable, "-P", "-m", "yerk_ai.gates", "worker-hook", str(folder)])
    path = folder / "settings.json"
    gate: dict[str, Any] = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
        # Claude Code lets a call through when its hook cannot start, times out or dies
        {"type": "command", "command": cmd, "timeout": 15, "onFailure": "block"}]}],
        # the clock's line rides here, never on the hook before a call: one there that meets its timeout refuses its call
        "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": f"{CLEANS} {shlex.quote(str(folder))}", "timeout": 15}]}]}}
    path.write_text(json.dumps({**gate, **({"autoCompactWindow": window} if window else {}), **({"sandbox": shell} if shell else {})}, indent=1))
    return path


def walled_shell(conf: dict[str, Any], token: str, work: Path) -> dict[str, Any]:
    """A people room's worker's shell: the daemon's wall for a trusted room (WALL: no command outside it), its room's own network
    allowlist (none: no domain at all), its account's token file denied a read, and its room's work folder `work` written as the
    room's shell does, but its `browser` and the room's own denyWrite."""
    box = dict(conf.get("sandbox") or {})
    net, own = dict(box.get("network") or {"strictAllowlist": True, "allowedDomains": []}), dict(box.get("filesystem") or {}).get("denyWrite") or []
    return {**WALL, "network": net, "filesystem": {"denyRead": [token] if token else [], "allowWrite": [str(work)],
                                                    "denyWrite": list(dict.fromkeys([str(work / "browser"), *map(str, own)]))}}


def mcp_config(state: Path, room: str, tools: list[str], path: Path, servers: dict[str, Any] | None = None, token: str = "",
               folder: str = "") -> Path:
    """A worker's --mcp-config: its own stdio server with `problem`, which writes in its own folder (`folder`; none: the texting
    writer's, which has no `problem`), the read-only `tools` it was given and the add-on servers it was given (`servers`, from
    room_addons). `token`: the file of a people room's worker's own memory token, sent in place of the worker secret."""
    cfg: dict[str, Any] = dict(servers or {})
    if tools or folder:
        args = ["-P", "-m", "yerk_ai.mcp_server", "worker", str(state), room, ",".join(tools), *([token] if token else [])]
        cfg["yerk"] = {"type": "stdio", "command": sys.executable, "args": args,
                       "env": {"PYTHONPATH": str(PACKAGE.parent), **({"YERK_WORK_DIR": folder} if folder else {})}}
    path.write_text(json.dumps({"mcpServers": cfg}, indent=1))
    return path


def room_addons(conf: dict[str, Any], want: Sequence[str], wid: str, folder: Path, room: str = "") -> tuple[dict[str, Any], list[str]] | str:
    """The room's own add-on tools a worker asks for, each a tool as the room has it (mcp__hands__browser) or a server's name for
    every one the room allows: (its servers as the room runs them, the worker's folder and room set over their env; the tools), or
    why not: a tool the room has not, or a server whose table hands over a credential, which the worker's shell could read."""
    servers = {str(k): v for k, v in dict(conf.get("mcp") or {}).items() if isinstance(v, dict)}
    have = [str(t) for t in conf.get("allow") or [] if (m := ADDON.match(str(t))) and m.group(1) in servers]
    tools: list[str] = []
    for w in (str(x).strip() for x in want if str(x).strip()):
        hit = [t for t in have if t == w or ADDON.match(t).group(1) == w.removeprefix("mcp__")]  # type: ignore[union-attr]
        if not hit and (m := ADDON.match(w)) and m.group(2) and f"mcp__{m.group(1)}" in have:   # the room allows all of it
            hit = [w]
        if not hit:
            return f"this room has no add-on tool {w!r}; its add-on tools: {', '.join(have) or 'none'}"
        tools += [t for t in hit if t not in tools]
    out: dict[str, Any] = {}
    for name in dict.fromkeys(ADDON.match(t).group(1) for t in tools):  # type: ignore[union-attr]
        table = {k: v for k, v in servers[name].items() if k not in ("hand", "tick", "settle", logins.MARK)}    # bare, no mark (mcp_server.handed)
        if any(CREDENTIAL.search(str(k)) for part in ("env", "headers") for k in dict(table.get(part) or {})):
            return f"the add-on {name} is not given to a worker: its rooms.toml table passes a credential, which a worker's shell could read"
        env = {**dict(table.get("env") or {}), "YERK_WORKER": wid, "YERK_WORK_DIR": str(folder), **({"YERK_ROOM": room} if room else {}),
               TOLD_COST: str(int(owner_alone(room, conf)))}
        if isinstance(table.get("timeout"), int):
            env["YERK_TOOL_TIMEOUT"] = str(table["timeout"])
        out[name] = {**table, "env": env}
    return out, tools


def with_defaults(conf: dict[str, Any], given: tuple[dict[str, Any], list[str]], wid: str,
                  folder: Path, room: str = "") -> tuple[dict[str, Any], list[str]]:
    """A start's own add-ons (`given`, from room_addons) and the room's worker_addons after them, one list with no repeat. A
    default is never a refusal: one the room's allow has not is skipped, one whose server's table passes a credential
    skipped with one warning. `room`: a people room's worker's, as room_addons takes it."""
    servers, tools, said = dict(given[0]), list(given[1]), set()
    for w in conf.get("worker_addons") or []:
        if isinstance(got := room_addons(conf, [str(w)], wid, folder, room), str):
            if got not in said and not got.startswith("this room has no"):
                log.warning("worker %s: worker_addons %s is skipped: %s", wid, w, got)
            said.add(got)
            continue
        servers |= {k: v for k, v in got[0].items() if k not in servers}
        tools += [t for t in got[1] if t not in tools]
    return servers, tools


def picked(conf: dict[str, Any], addons: Sequence[str], given: tuple[dict[str, Any], list[str]], wid: str, folder: Path) -> str:
    """A people room's start: the first of `addons` that names a tool outside its room's own worker_addons (`given`,
    with_defaults'), else "": it picks among them and gets no other."""
    for a in addons:
        if isinstance(got := room_addons(conf, [a], wid, folder), str) or not set(got[1]) <= set(given[1]):
            return str(a)
    return ""


def served(given: tuple[dict[str, Any], list[str]]) -> tuple[dict[str, Any], list[str]]:
    """A people room's worker's add-ons: those with a process to run outside its unit (a stdio table with a command); one a url
    serves is skipped with a warning, as a default the room cannot give is."""
    keep = {k: v for k, v in given[0].items() if str(v.get("type", "stdio")) == "stdio" and v.get("command")}
    if (gone := sorted(set(given[0]) - set(keep))):
        log.warning("workers: add-on %s skipped: a people room's worker's add-ons run outside its unit, and it has no command", ", ".join(gone))
    return keep, [t for t in given[1] if (m := ADDON.match(t)) and m.group(1) in keep]


def bridge(folder: Path, server: str) -> dict[str, Any]:
    """The stdio server a people room's worker's claude starts for one of its add-ons: BRIDGE to that add-on's socket in its
    folder, the add-on itself running outside its unit (serve_addons). The standard library only, nothing of the folder's."""
    return {"type": "stdio", "command": sys.executable, "args": ["-I", "-S", "-c", BRIDGE, str(folder / SOCKETS / f"{server}.sock")]}


def named(brief: str) -> list[str]:
    """The paths a brief names, each once in its order: every absolute path, and every ~/ one as the daemon's user's."""
    out: list[str] = []
    for m in NAMED.finditer(brief):
        if (raw := m[0].rstrip(NAMED_END)) and (s := str(Path(os.path.expanduser(raw)))) not in out:
            out.append(s)
    return out


def own_token(acct: Account) -> str:
    """The token file a worker's unit gets as YERK_TOKEN_FILE (Systemd.sandbox binds it back): its account's, when there."""
    return str(acct.token_file) if acct.token_file and acct.token_file.is_file() else ""


# the unit; systemctl and unit_line are the jobs' and the deploy's too
def systemctl(*args: str, check: str = "", timeout: float = 60) -> subprocess.CompletedProcess[str]:
    """`systemctl --user ARGS`; with `check`, an OSError naming it and the stderr when it fails."""
    p = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=timeout)
    if check and p.returncode:
        raise OSError(f"systemctl --user {check} exited {p.returncode}: {p.stderr.strip()[:200]}")
    return p


def unit_line(*argv: str) -> str:
    """argv as one unit-file command line: quoted, with systemd's % and $ escaped."""
    return " ".join(shlex.quote(a).replace("%", "%%").replace("$", "$$") for a in argv)


# process 1 of a unit with a process list of its own (PrivatePIDs, in WALLS): every orphan in the unit is handed to it, and a
# command that is process 1 reaps none, so a grandchild its group's kill ended stayed a dead process answering signal 0. This
# init starts the command as its child with the environment it was given (read before this interpreter set LC_CTYPE for a C
# locale), the working folder, the three standard streams and the signals at their defaults; reaps every child that ends; and
# ends with the command's code, 128 plus the signal's number when a signal ended it, 127 and one line on stderr (never one
# NO_START matches) when it could not start it. TERM, INT, HUP and QUIT go on to the command: under KillMode=control-group a
# stop's TERM reaches it from the group too, and the model's command in print mode takes the first and only logs a second
# (its own bundled code), while a signal to process 1 alone still ends it. Run -I -S: no PYTHON* variable, no folder on the
# path, no site-packages, nothing out of a folder the unit writes; only the standard library.
INIT = """import os, signal, sys
SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT)
try:
    with open("/proc/self/environ", "rb") as f:
        env = dict(x.split(b"=", 1) for x in f.read().split(b"\\0") if b"=" in x)
except OSError:
    env = dict(os.environb)
mask = signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
pid = os.fork()
if pid == 0:
    try:
        for s in (signal.SIGPIPE, signal.SIGXFSZ):
            signal.signal(s, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        os.execvpe(sys.argv[1], sys.argv[1:], env)
    except BaseException as e:
        os.write(2, ("yerk init: cannot start %r: %s\\n" % (sys.argv[1:2], e)).encode(errors="replace"))
    os._exit(127)
def on(n, _):
    try:
        os.kill(pid, n)
    except OSError:
        pass
for s in SIGNALS:
    signal.signal(s, on)
signal.pthread_sigmask(signal.SIG_SETMASK, mask)
while True:
    p, st = os.wait()
    if p == pid:
        os._exit(os.WEXITSTATUS(st) if os.WIFEXITED(st) else 128 + os.WTERMSIG(st))
"""


# a people room's worker's add-on inside its unit (bridge): its claude's stdin to the add-on's socket and the socket to its stdout,
# until either side ends. Run -I -S: only the standard library, nothing of the folder's. The socket is reached by its name from its
# own folder, so a folder whose path is longer than a socket's address allows still connects.
BRIDGE = """import os, socket, sys, threading
d, n = os.path.split(sys.argv[1])
os.chdir(d)
s = socket.socket(socket.AF_UNIX)
s.connect(n)
def up():
    try:
        while (b := os.read(0, 65536)):
            s.sendall(b)
        s.shutdown(socket.SHUT_WR)
    except OSError:
        pass
threading.Thread(target=up, daemon=True).start()
try:
    while (b := s.recv(65536)):
        while b:
            b = b[os.write(1, b):]
except OSError:
    pass
"""


def init(argv: Sequence[str]) -> list[str]:
    """argv behind INIT, run by this interpreter, which a hidden worker's unit and a deploy's check already run."""
    return [sys.executable, "-I", "-S", "-c", INIT, *argv]


class Systemd:
    """systemd-run --user: the unit outlives the daemon; --collect unloads it once it has ended
    (exit.json is the record). With the daemon's state folder, the unit sees it through systemd's own
    namespacing (`sandbox`), so no tool or shell shape gets around it. Every unit gets `memory_max` as its memory ceiling with no swap
    past it, outlives a kill for memory (OOMPolicy=continue) and holds `tasks_max` processes and threads at most."""

    def __init__(self, state: Path | None = None, hidden: Sequence[Path] = (), memory_max: str = MEMORY_MAX, home: str = "open",
                 reach: Callable[[], Sequence[tuple[Path, str]]] | None = None, hold: Callable[[], str] | None = None, scratch: Path | None = None,
                 private: Path | None = None, git: str = "own", tasks_max: int = TASKS_MAX):
        self.state, self.hidden, self.memory_max, self.scratch, self.private, self.git = state, tuple(hidden), memory_max, scratch, private, git
        self.home, self.reach, self.hold, self.tasks_max = home, reach or (lambda: ()), hold or (lambda: ""), tasks_max

    def hides(self, spec: dict[str, Any]) -> bool:
        """[workers] home: "hidden" hides the home from every worker, "needs" from a need's builder, cold read and fix (their
        spec carries the need: Workers.start), "open" from none; a people room's worker's (its spec says `people`) always."""
        return bool(spec.get("people")) or self.home == "hidden" or (self.home == "needs" and bool(spec.get("need")))

    def owns(self, spec: dict[str, Any]) -> bool:
        """[workers] git: is a git of its own this worker's? A hidden one's, but a room with people's, whose unit has no .git at all."""
        return self.git == "own" and self.hides(spec) and not spec.get("people")

    def own(self, folder: Path, env: dict[str, str], spec: dict[str, Any] | None = None) -> dict[str, str]:
        """A hidden worker's environment, its three folders made: a Claude config folder of its own (its account's holds every
        room's transcripts), one for other programs' config, and the workers' uv cache (a people room's worker's in its own
        ground). OSError with no token file, its one login, or with its ground's disk gone."""
        if not env.get("YERK_TOKEN_FILE"):
            raise OSError("its account has no token file (accounts.toml, token), and a worker whose home is hidden has no other login")
        people, at = bool((spec or {}).get("people")), ground(folder)
        if people and at != folder and mount(at) is None:
            raise OSError(words.SCRATCH_GONE)
        for d in (folder / OWN_CONFIG, conf := (at if people else folder) / OWN_XDG):
            d.mkdir(mode=0o700, exist_ok=True)
        (cache := at / OWN_UV if people else uv_cache()).mkdir(mode=0o700, parents=True, exist_ok=True)
        # never XDG_CACHE_HOME, by which Playwright finds its browsers
        return {**env, "CLAUDE_CONFIG_DIR": str(folder / OWN_CONFIG), "XDG_CONFIG_HOME": str(conf), "UV_CACHE_DIR": str(cache)}

    def sandbox(self, folder: Path, env: dict[str, str]) -> list[str]:
        """An open unit's view: the state folder read-only but for the worker's own folder and its account's config folder, its gate files
        read-only inside it; the owner's folder and the code that runs read-only (closed); and the install's secret, the private secrets/ (its
        own token alone bound back) and every room's folder not there at all. A worker the home is hidden from gets `walled` instead."""
        if self.state is None:
            return []
        if self.hides(spec := self._spec(folder)):
            return [x for p in [*self.walled(spec, folder, env), *self.shown(spec)] for x in ("-p", p)]
        config, (tops, shut) = Path(env.get("CLAUDE_CONFIG_DIR") or folder), self.closed(spec)
        inside = config.is_relative_to(self.state) or any(config.resolve().is_relative_to(p) for p in tops)
        rw = [folder, *([config] if config != folder and inside else [])]
        props = ["PrivateUsers=yes", f"ReadOnlyPaths={self.state}", *(f"ReadWritePaths={p}" for p in rw), *shut]
        if (at := ground(folder)) != folder:
            props += [f"ReadOnlyPaths={at.parent}", f"ReadWritePaths={at}"]
        # its own gate (the spec the hook reads on every call, the hook, its tools) stays as the daemon wrote it: each file
        # read-only inside the writable folder, so no tool, shell shape or program of the worker's rewrites, moves or removes it
        props += [f"ReadOnlyPaths={folder / n}" for n in GATE_FILES if (folder / n).is_file()]
        rooms, token = self.state / "rooms", env.get("YERK_TOKEN_FILE", "")
        for p, back in self._fence(self._room(folder), token):
            if p != rooms and back:
                # secrets/ holding the worker's own token (secrets/claude-<name>.token, the default): an empty read-only
                # filesystem with that one file bound back, since nothing comes back inside an InaccessiblePaths (systemd.exec)
                props += [f"TemporaryFileSystem={p}:ro", f"BindReadOnlyPaths=-{token}"]
                continue
            if p != rooms:      # "-": outside the state folder (the private layer's secrets/) a path may not be there
                props.append(f"InaccessiblePaths={'' if p.is_relative_to(self.state) else '-'}{p}")
                continue
            # every room's folder (its token, settings, conversation) under an empty read-only filesystem,
            # with the worker's own room's work folder bound back at its own path, read and write: the
            # one room folder a brief may name (systemd.exec's TemporaryFileSystem plus BindPaths pattern)
            props.append(f"TemporaryFileSystem={rooms}:ro")
            if back:
                props.append(f"BindPaths=-{back}")
        props += [f'InaccessiblePaths="-{t}"' for t in twins()]       # all of the above again, under the disk's other name
        return [x for p in [*props, *self.shown(spec)] for x in ("-p", p)]

    def closed(self, spec: dict[str, Any]) -> tuple[list[Path], list[str]]:
        """What no program in an open unit writes, one that writes by itself (scp, tar, git) and that no gate reads among them, and the unit's lines
        for it: the owner's private folder, and the code that runs, Yerk's checkout and each plug-in's own (`reach`). The one exception goes by
        the spec: `writes`, the folders a worker's job is to write in."""
        # one mount on each folder and none on a file in it: a mount stands on a file and not on its name, so one on a file would go with it at a swap
        # outside (yerkd's own write, a rename) and leave the new one open in here
        private = [self.private.resolve()] if self.private and self.private.is_dir() else []
        repos = [p for p, how in self.reach() if how == "repo" and not Path.home().is_relative_to(p)]      # never one that holds the home
        tops = [*private, *repos]
        # a plug-in's repository inside the private folder: git writes there for a need's worker alone, whose job is to build there
        git = [p for p in repos if spec.get("need") or not any(p.is_relative_to(x) for x in private)]
        # each folder above that this user could rename, a mount of its own: a rename would take the mounts along and leave the names free
        above = dict.fromkeys(d for p in tops for d in p.parents if d != d.parent and os.access(d.parent, os.W_OK)
                              and not any(d.is_relative_to(x) for x in (*tops, *([self.state] if self.state else []))))
        return tops, [*(f"BindPaths={d}" for d in above), *(f"ReadOnlyPaths={p}" for p in private if p not in git),
                      *(x for p in git for x in self._repo(p, real=True)), *(f"ReadWritePaths=-{p}" for p in spec.get("writes") or [])]

    @staticmethod
    def _repo(p: Path, real: bool = False) -> list[str]:
        """A checkout that runs, read-only but for what a commit and a fetch write of its .git (GIT_RW), so never its config or its hooks, by which git
        out here runs; one that is no git repository (an installed package) whole. Its list of worktrees: the repository's own when `real` (an open
        unit's: builders add theirs to it), else the unit's, empty."""
        if (at := p / ".git").is_dir():       # git makes these two on first use, and .git is read-only in here
            with contextlib.suppress(OSError):
                (at / "worktrees").mkdir(exist_ok=True)
                if not (at / "FETCH_HEAD").exists():
                    (at / "FETCH_HEAD").touch()
        # the unit's own list where the home is hidden: a worktree whose folder the unit hides reads as gone, so a `git worktree prune` in there
        # (a probe's model ran one by itself, 2026-11-24) would have dropped every other one's record
        own = [f"TemporaryFileSystem={at / 'worktrees'}:mode=0700"] if not real and (at / "worktrees").is_dir() else []
        return [f"BindReadOnlyPaths={p}", *(f"BindPaths={at / n}" for n in (*GIT_RW, *(["worktrees"] if real else [])) if (at / n).exists()), *own]

    @staticmethod
    def _own(p: Path, folder: Path) -> list[str]:
        """A checkout that runs, read-only whole, with a git folder of the worker's own (owngit.make) over its .git, the one part of it written in there; the
        repository's objects read-only where that folder looks for them, so no command in there reaches its refs, its objects, its logs or its config."""
        if not (dot := p / ".git").is_dir():
            return [f"BindReadOnlyPaths={p}"]
        own = owngit.make(folder, p)
        return [f"BindReadOnlyPaths={p}", f"BindPaths={own}:{dot}", f"BindReadOnlyPaths={dot / 'objects'}:{owngit.objects(own)}"]

    def shown(self, spec: dict[str, Any]) -> list[str]:
        """[needs] hold's folder read-only, so a need worker's waiter (hold.py) reads the hold its writer replaces there, and the
        test slots' folder ([needs] test_slots) when it is there; no hold's when none is set, or its path is not one a unit may be
        shown (hold.usable) or holds more than the hold file (hold.alone)."""
        f, d = str(self.hold() or ""), self.state / hold.SLOTS if self.state else None
        slots = [f"BindReadOnlyPaths=-{d}"] if spec.get("need") and d is not None and d.is_dir() else []
        # a need's own workers alone, never a room's worker, a job or the pictures backfill
        if not spec.get("need") or not f.strip() or hold.usable(f, [self.state] if self.state else [], self.hidden) or hold.alone(f):
            return slots
        return [f"BindReadOnlyPaths=-{Path(os.path.normpath(f)).parent}", *slots]

    def walled(self, spec: dict[str, Any], folder: Path, env: dict[str, str]) -> list[str]:
        """A hidden home's unit: the home, the state folder and the workers' disk (_roots) empty, with only what the worker's job
        reaches bound back (back) and its own gate files read-only; then the DOORS that are there shut (the resolver's file back),
        its own folder of the cgroup tree read-only (own_cgroup) and the WALLS."""
        roots, token = self._roots(spec), env.get("YERK_TOKEN_FILE", "")
        props = ["PrivateUsers=yes", *(f"TemporaryFileSystem={r}:ro" for r in roots)]
        if own := self.owns(spec):        # the folder its git folders stand in never its to write, there or not a repository: the daemon goes by what is in it,
            (folder / owngit.GITS).mkdir(mode=0o700, exist_ok=True)      # and its stop step's mounts, made anew from their sources, by the names in it
        for p, how in self.back(spec, folder, env):
            if how == "hide":                 # its room's browser folder: a tmpfs of its own, no source to resolve (systemd lays
                props.append(f"TemporaryFileSystem={p}:ro")   # it after the work folder's bind, its path below; made if gone)
                continue
            if how != "repo":
                props.append(f"{'BindReadOnlyPaths' if how.startswith('ro') else 'BindPaths'}={'-' if how.endswith('-') else ''}{p}")
                continue
            props += self._own(p, folder) if own else self._repo(p)
        props += [f"ReadOnlyPaths={folder / n}" for n in (*GATE_FILES, MEMORY_TOKEN, ADDONS) if (folder / n).is_file()] + [f"ReadOnlyPaths={folder / owngit.GITS}"] * own
        props += [f"TemporaryFileSystem={g}:ro" if g.is_dir() else f"InaccessiblePaths={g}" for g in self._gitless(spec)]
        for p in (h for h in self.hidden if not any(h.is_relative_to(r) for r in roots)):
            mine = bool(token) and Path(token).is_relative_to(p)
            props += [f"TemporaryFileSystem={p}:ro", f"BindReadOnlyPaths=-{token}"] if mine else [f"InaccessiblePaths=-{p}"]
        return [*props, *doors(), f"BindReadOnlyPaths=-{own_cgroup(UNIT + folder.name)}", *WALLS]

    def back(self, spec: dict[str, Any], folder: Path, env: dict[str, str]) -> list[tuple[Path, str]]:
        """What a hidden home binds back, as (path, "rw" | "ro" | "repo", "-" after one that may be missing; "hide": a tmpfs over
        it), each once and only when it is there and inside what is hidden (_roots). Of the state folder only the docs, the same
        need's other workers (_kin) and what a worker's memory server reads (_server)."""
        room, token, roots, state = self._bound(spec), env.get("YERK_TOKEN_FILE", ""), self._roots(spec), self.state or folder
        work = [(state / "rooms" / room / "work", "rw-")] if room and "/" not in room and room not in (".", "..") and not spec.get("need") else []
        # a mount with no source: a bind's source path, which systemd mounts later, could be renamed onto another folder by the room's shell
        shut = [(state / "rooms" / room / "work" / "browser", "hide")] if work else []   # its form browser's profile (daemon wall)
        trash = shutil.which(t) if (t := str((dict(spec.get("gate") or {}).get("trash") or [""])[0])) else None
        own = [(Path(str(spec["ground"])), "rw")] if spec.get("ground") else []
        # a people room's worker: never a repository's .git, the uv cache, docs, kin, the gate or the worker secret
        people = [(folder, "rw"), *own, *([(Path(token), "ro-")] if token else []), *work, *shut, *([(Path(str(spec["layer"])), "ro")] if spec.get("layer") else []),
                  (PACKAGE.parent, "ro"), *((p, "ro") for p in pythons()), *((p, "ro") for p in sites()), *([(Path(trash), "ro")] if trash else []),
                  *([(state / "yerkd.json", "ro")] if spec.get("yerk_tools") else [])]     # its memory server's port; never the worker secret
        kin = [folder.parent / w for w in self._kin(spec) if w != folder.name]
        # never ~/.ssh, ~/.netrc, an account's folder, the owner's uv cache or workspaces, the private folder, or the state's ledger, memory,
        # texts, logs, trash, rooms and other workers
        want = people if spec.get("people") else [(folder, "rw"), *own, *([(Path(token), "ro-")] if token else []),
                *work, *((Path(w), "rw-") for w in spec.get("writes") or []), (state / "docs", "ro"),
                *((p, "ro") for k in kin for p in dict.fromkeys((k, ground(k)))),
                *(self._server() if spec.get("yerk_tools") else ()), *self.reach()]
        out: list[tuple[Path, str]] = []
        for p, how in want:
            if all(p != q for q, _ in out) and any(p.is_relative_to(r) for r in roots) and (how.endswith(("-", "hide")) or p.exists()):
                out.append((p, how))
        return out

    @staticmethod
    def _gitless(spec: dict[str, Any]) -> list[Path]:
        """What a people room's worker's unit shuts inside what it binds back: Yerk's checkout's .git (its history, its other
        branches, its stash), wherever the checkout lives."""
        return [g] if spec.get("people") and (g := PACKAGE.parent / ".git").exists() else []

    def _kin(self, spec: dict[str, Any]) -> list[str]:
        """The same need's workers (its builder, cold reads and fixes) by id, as the need's record keeps them (needs.update):
        one file read at a start, never a scan of the workers' folders; none for a worker that is not a need's."""
        from . import needs                            # late: needs is the pipeline's, and a room's worker never asks
        need = spec.get("need")
        if not isinstance(need, dict) or self.state is None:
            return []
        try:
            row = needs.find(needs.load(self.state), str(need.get("day")), int(need.get("n") or 0)) or {}
        except (OSError, ValueError, TypeError, needs.Unreadable):
            return []
        return [w for w in (str(x) for x in row.get("workers") or []) if w.isalnum()]

    def _server(self) -> list[tuple[Path, str]]:
        """What a worker's own memory server reads to reach the daemon (jobs.post_control): yerkd.json and the worker secret
        it names, read-only; nothing when the daemon has not written it."""
        named = kept_json(self.state / "yerkd.json").get("worker_secret_file") if self.state else ""
        return [(self.state / "yerkd.json", "ro"), (Path(named), "ro")] if self.state and named else []

    def _roots(self, spec: dict[str, Any] | None = None) -> list[Path]:
        """What a hidden home hides whole: the home, the state folder where it lives outside it, and the whole disk workers' grounds are
        on ([workers] scratch, while it is mounted; with the setting taken out since, the one the ground of `spec` is on)."""
        home, state = Path.home(), [self.state] if self.state else []
        disks = [d for p in (self.scratch, (spec or {}).get("ground")) if p and (d := mount(Path(p)))]
        return [home, *(p for p in dict.fromkeys([*state, *disks]) if not p.is_relative_to(home))]

    def _fence(self, room: str, token: str) -> list[tuple[Path, Path | None]]:
        """Each hidden path with what comes back inside it, for a worker of `room` (_room's) whose own token file is `token`:
        rooms/ its room's work folder, a secrets folder holding the token that file, any other nothing. The one reading of
        `hidden` the fence (sandbox) and the question (unseen) share, so the two cannot drift apart."""
        rooms, out = self.state / "rooms" if self.state else None, list[tuple[Path, Path | None]]()
        for p in self.hidden:
            if p != rooms and token and Path(token).is_relative_to(p):
                out.append((p, Path(token)))
            elif p != rooms:
                out.append((p, None))
            else:                                   # rooms/ itself: the one room folder a brief may name comes back
                out.append((p, p / room / "work" if room and "/" not in room and room not in (".", "..") else None))
        return out

    def walls(self, spec: dict[str, Any], folder: Path, env: dict[str, str]) -> list[tuple[Path, tuple[Path, ...]]]:
        """A hidden home's fence, as _fence's for an open one: what is hidden whole (_roots) with all it binds back (back),
        each of the DOORS that is there with nothing (the cgroup tree with the unit's own folder), and a hidden path outside
        both with its token. The one reading the unit (walled) and the question (unseen) share for a hidden worker."""
        roots, token, back = self._roots(spec), env.get("YERK_TOKEN_FILE", ""), self.back(spec, folder, env)
        backs = tuple(p for p, how in back if how != "hide")       # a hidden one (its room's browser folder) is hidden here too
        out = [(r, backs) for r in roots] + [(p, ()) for p, how in back if how == "hide"]
        out += [(p, (own_cgroup(UNIT + folder.name),) if p == CGROUP else ()) for p, _ in DOORS if p.exists()] + [(g, ()) for g in self._gitless(spec)]
        return out + [(h, (Path(token),) if token and Path(token).is_relative_to(h) else ()) for h in self.hidden
                      if not any(h.is_relative_to(r) for r in roots)]

    def unseen(self, room: str, bind: str, token: str, paths: Sequence[str], spec: dict[str, Any] | None = None,
               folder: Path | None = None) -> list[str]:
        """Of `paths`, those this unit hides from a worker of `room` (or of `bind`, as the daemon's caller gave it) whose own token file
        is `token`: a hidden path or one under it, and not what comes back inside it (_fence); for a worker the home is hidden from
        (`spec`, `folder`), what nothing binds back. Each as written and as resolved, a glob by the part before its first wildcard."""
        if self.state is None:
            return []
        s, out = {**(spec or {}), "room": room, "bind": bind}, list[str]()
        fence = (self.walls(s, folder, {"YERK_TOKEN_FILE": token}) if folder is not None and self.hides(s)
                 else [(p, (b,) if b else ()) for p, b in self._fence(self._bound(s), token)])
        for w in paths:
            here = [Path(WILD.split(w, 1)[0])]                  # a glob: the part before its first wildcard
            with contextlib.suppress(OSError, RuntimeError):
                here.append(here[0].resolve())
            if w not in out and any(q.is_relative_to(p) and not any(q.is_relative_to(b) for b in backs) for q in here for p, backs in fence):
                out.append(w)
        return out

    @staticmethod
    def _bound(spec: dict[str, Any]) -> str:
        """The room whose work folder comes back: the `bind` the daemon gave, else the worker's own room."""
        return str(spec.get("bind") or spec.get("room") or "")

    @classmethod
    def _room(cls, folder: Path) -> str:
        """The room whose work folder the worker gets, from the spec Workers.start wrote before the launch: its own, or the
        `bind` the daemon gave it (a pictures backfill: its card in the machine room, the pictures in the owner room's inbox)."""
        return cls._bound(cls._spec(folder))

    @staticmethod
    def _spec(folder: Path) -> dict[str, Any]:
        """The spec Workers.start wrote before the launch; {} when there is none or it is not one."""
        return dict(kept_json(folder / "worker.json"))

    def start(self, unit: str, argv: list[str], env: dict[str, str], cwd: Path, out: Path, err: Path, cap: float, post: list[str]) -> None:
        """systemd-run for one worker: argv the unit's main process, or for a worker the home is hidden from (hides) the child of
        INIT, which reaps every orphan and ends as argv ends. One with a ground stands there, and only while that disk is mounted:
        else OSError in barred's words."""
        at, disk = ground(cwd), None
        if at != cwd and (disk := mount(at)) is None:
            raise OSError(words.SCRATCH_GONE)  # never a start that would write on the root disk
        cmd = ["systemd-run", "--user", "--unit", unit, "--collect", "--quiet", "--working-directory", str(at),
               *(["-p", f"AssertPathIsMountPoint={disk}"] if disk else []), "--description", f"Yerk AI worker {unit.removeprefix(UNIT)}",
               "-p", f"RuntimeMaxSec={max(1, int(cap))}", "-p", f"StandardOutput=append:{out}",
               "-p", f"StandardError=append:{err}", "-p", f"ExecStopPost={unit_line(*post)}",
               "-p", "KillMode=control-group", "-p", "TimeoutStopSec=20",
               # past the ceiling the kernel kills the unit's biggest process, never the box's; the unit goes on without it
               "-p", f"MemoryMax={self.memory_max}", "-p", "MemorySwapMax=0", "-p", "OOMPolicy=continue",
               "-p", f"TasksMax={self.tasks_max}", *self.sandbox(cwd, env),
               *[f"--setenv={k}={v}" for k, v in env.items()], "--", *(init(argv) if self.hides(self._spec(cwd)) else scope.behind(argv))]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if p.returncode:
            raise OSError(words.SCRATCH_GONE if disk and mount(at) is None else f"systemd-run exited {p.returncode}: {p.stderr.strip()[:300]}")

    def serve(self, unit: str, argv: list[str], env: dict[str, str], cwd: Path, cap: float, sockets: Sequence[Path]) -> None:
        """systemd-run for a people room's worker's add-ons (serve_addons), a unit of its own so a daemon restart leaves them
        running: open, as a room's own servers run outside the room's sandbox. Back once each of `sockets` is there, so the tables
        were read before the worker that writes its folder runs; OSError when they are not in ADDONS_WAIT seconds."""
        cmd = ["systemd-run", "--user", "--unit", unit, "--collect", "--quiet", "--working-directory", str(cwd),
               "--description", f"Yerk AI worker add-ons {unit.removeprefix(UNIT)}", "-p", f"RuntimeMaxSec={max(1, int(cap))}",
               "-p", f"StandardOutput=append:{cwd / 'addons.log'}", "-p", f"StandardError=append:{cwd / 'addons.log'}",
               "-p", "KillMode=control-group", "-p", "TimeoutStopSec=20", "-p", f"MemoryMax={self.memory_max}", "-p", "MemorySwapMax=0",
               "-p", f"TasksMax={self.tasks_max}",
               *[f"--setenv={k}={v}" for k, v in env.items()], "--", *argv]
        if (p := subprocess.run(cmd, capture_output=True, text=True, timeout=60)).returncode:
            raise OSError(f"systemd-run exited {p.returncode}: {p.stderr.strip()[:300]}")
        end = time.monotonic() + ADDONS_WAIT
        while not all(x.is_socket() for x in sockets):
            if time.monotonic() > end:
                raise OSError(f"its add-ons opened no socket in {ADDONS_WAIT:g} s")
            time.sleep(0.1)

    def stop(self, unit: str) -> None:
        systemctl("stop", "--no-block", f"{unit}.service")

    def running(self) -> set[str]:          # unreadable is not empty (OSError): nobody is declared lost on it
        p = systemctl("list-units", f"{UNIT}*", "--all", "--plain", "--no-legend", "--no-pager", check="list-units")
        rows = [x.split() for x in p.stdout.splitlines() if x.strip()]
        return {u for r in rows if len(r) > 2 and r[2] not in ("inactive", "failed") and not (u := r[0].removesuffix(".service")).endswith(ADDONS_UNIT)}


# a deploy's checks behind the wall (deploy.py: the fast tests, each add-on's, the recall controls): one command in a unit of
# its own, waited for, built from a hidden worker's parts, so a wall added to them is in it with no other change
CHECK_SECONDS, PYTEST_WALLED = 900, ("-p", "no:cacheprovider", "--basetemp=/tmp/pytest")   # pytest writes only the unit's /tmp
NO_START = re.compile(r"(?m)^(Failed to |Unknown assignment)")     # systemd-run's own words when no unit started
NO_EXEC = "could not run its interpreter (203)"     # systemd's 203: the unit's command could not be executed (checked)
_checks = iter(range(1, 1 << 62))


class NoWall(OSError):
    """A deploy check with no wall to run behind (checked): it ran nowhere, and the deploy deploys nothing."""


class Ran(subprocess.CompletedProcess[str]):
    """What checked returns: subprocess.run's, with `limit`, the seconds of the time limit systemd ended the check at (0 when it
    ended on its own), and `word`, systemd's Result for one that came back non-zero (oom-kill, timeout, exit-code; "" when it
    could not be read), neither ever read from the check's output, which could carry systemd's words."""
    limit, word = 0, ""


def links(path: str | Path) -> tuple[list[Path], list[Path]]:
    """The way the kernel takes from `path` to the file it ends at: each link met on it by its own path (the links before it
    followed: a folder on the way that is itself a link, and the file's own), and every path the way passes through. Both
    empty when the way cannot be read or loops (more than 40 links, the kernel's own bound)."""
    todo, at, found, way = list(Path(os.path.abspath(path)).parts[1:]), Path("/"), list[Path](), list[Path]()
    try:
        while todo:
            part = todo.pop(0)
            way.append(step := at.parent if part == ".." else at / part)
            if not step.is_symlink():
                at = step
                continue
            if len(found) == 40:
                return [], []
            found.append(step)
            to = Path(os.readlink(step))
            todo[:0], at = (list(to.parts[1:]), Path("/")) if to.is_absolute() else (list(to.parts), at)
    except OSError:
        return [], []
    return found, way


def check_props(tree: Path, private: Path, state: Path, cwd: Path, denylist: str = "", reads: Sequence[Path] = ()) -> list[str]:
    """A deploy check's unit (checked) from a hidden worker's parts: the same roots hidden (_roots); bound back read-only the
    tree, the interpreter with the links on the way to it, the private layer, the state folder, the folder the command runs in and
    each file of `reads`; no secrets/ but `denylist` when it is a file in the private one; then the DOORS and the WALLS."""
    roots, priv = Systemd(state)._roots(), Path(os.path.abspath(private))
    hidden, back = [*roots, Path("/tmp"), Path("/var/tmp"), *(d for d, _ in DOORS)], list[Path]()
    for p in (Path(os.path.abspath(x)) for x in (tree, sys.prefix, sys.base_prefix, private, state, cwd)):
        if not any(p.is_relative_to(q) for q in back) and p.exists() and any(p.is_relative_to(r) for r in hidden):
            back.append(p)
    # uv's own python: a venv's bin/python goes through a link to the folder sys.base_prefix names, and without it nothing runs (203)
    found, way = links(sys.executable)
    kept = {s for d in (priv, Path(os.path.abspath(state))) for s in (d / "secrets", Path(os.path.realpath(d / "secrets")))}
    seen = [Path(os.path.realpath(q)) for q in back]                 # what the unit reads already, by where it really is
    if not any(w.is_relative_to(s) for w in way for s in kept):      # an interpreter reached through a secrets/ stays out
        for p, to in ((p, Path(os.path.realpath(p))) for p in found):   # a link is a second name for its target, never a way in
            if (not any(p.is_relative_to(q) for q in back) and p.exists() and any(p.is_relative_to(r) for r in hidden)
                    and (any(to.is_relative_to(q) for q in seen) or not any(to.is_relative_to(os.path.realpath(r)) for r in hidden))):
                back.append(p)
    deny = Path(os.path.abspath(denylist)) if denylist else None
    mine = bool(deny and deny.is_relative_to(priv / "secrets") and deny.is_file() and deny.resolve().is_relative_to(priv.resolve()))
    more = [p for p in (Path(os.path.abspath(x)) for x in reads) if p.is_file() and not any(p.is_relative_to(q) for q in back)]
    props = ["PrivateUsers=yes", *(f"TemporaryFileSystem={r}:ro" for r in roots), *(f"BindReadOnlyPaths={p}" for p in [*back, *more])]
    props += [f"TemporaryFileSystem={priv / 'secrets'}:ro", f"BindReadOnlyPaths={deny}"] if mine else [f"InaccessiblePaths=-{priv / 'secrets'}"]
    # no PrivateNetwork: the controls and the bench ask yerk-index on this machine
    return [*props, f"InaccessiblePaths=-{Path(os.path.abspath(state)) / 'secrets'}", *doors(), *WALLS]   # nor the install's own secrets


def unseen(cwd: Path, paths: Sequence[str], tree: Path, private: Path, state: Path, reads: Sequence[Path] = ()) -> Path | None:
    """The first of a check's folder `cwd` and its test `paths` (a pytest node's file, links followed; an option is not one) that
    its unit would hide, by the deepest mount of check_props that holds it; None when each is there. Nothing is bound back for it:
    a path a setting or a link names never widens the wall."""
    props, mounts = check_props(tree, private, state, cwd, os.environ.get("YERK_DENYLIST_FILE", ""), reads), list[tuple[str, bool]]()
    for p in props:
        key, _, value = p.partition("=")
        where = value.lstrip("-+").split(":")
        if key in ("BindReadOnlyPaths", "BindPaths", "TemporaryFileSystem", "InaccessiblePaths"):
            mounts.append((os.path.realpath(where[1] if key.startswith("Bind") and len(where) > 1 else where[0]), key.startswith("Bind")))
    mounts += [(os.path.realpath(t), False) for t in ("/tmp", "/var/tmp")] if "PrivateTmp=yes" in props else []
    for q in [Path(cwd), *(Path(cwd) / x.split("::")[0] for x in paths if not x.startswith("-"))]:
        real = Path(os.path.realpath(q))
        if (over := [(len(Path(m).parts), there) for m, there in mounts if real.is_relative_to(m)]) and not max(over)[1]:
            return q
    return None


def check_env(tree: Path, private: Path, state: Path) -> dict[str, str]:
    """A deploy check's environment, a short fixed list and never the deploy's own: HOME, USER, LOGNAME, LANG and PATH, the unit's
    own /tmp, the layer and the tree, no bytecode written, and when the deploy has them (CHECK_PASS) YERK_DENYLIST_FILE and
    YERK_INDEX_SEEN (the pid yerk-index was seen alive under: the unit's process list is its own)."""
    env = {k: os.environ[k] for k in CHECK_ENV if os.environ.get(k)}
    env.update(HOME=str(Path.home()), TMPDIR="/tmp", YERK_PRIVATE=os.path.abspath(private), YERK_STATE=os.path.abspath(state),
               PYTHONPATH=os.path.abspath(tree), PYTHONDONTWRITEBYTECODE="1")
    return env | {k: os.environ[k] for k in CHECK_PASS if os.environ.get(k)}


def checked(argv: Sequence[str], cwd: Path, tree: Path, private: Path, state: Path, timeout: float | None = None,
            run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run, reads: Sequence[Path] = (),
            clock: Callable[[], float] = time.monotonic) -> subprocess.CompletedProcess[str]:
    """One command of a deploy's checks behind the wall (check_props, check_env), in a unit of its own that systemd stops at
    `timeout` (CHECK_SECONDS when None), waited for: what subprocess.run returns, with `limit` and `word` (Ran). NoWall, in
    systemd's words, when no wall was built, never a run outside it; a command that cannot start is 127, a failed check (INIT)."""
    argv, cap = list(argv), max(1, int(timeout or CHECK_SECONDS))
    argv[3:3] = PYTEST_WALLED if argv[1:3] == ["-m", "pytest"] else ()
    unit = f"{CHECK_UNIT}{os.getpid()}-{next(_checks)}"
    cmd = ["systemd-run", "--user", "--wait", "--pipe", "--quiet", f"--unit={unit}", "--description",
           "Yerk AI deploy check", f"--working-directory={os.path.abspath(cwd)}", "-p", f"RuntimeMaxSec={cap}", "-p",
           "TimeoutStopSec=10", "-p", f"MemoryMax={MEMORY_MAX}", "-p", "MemorySwapMax=0",
           *(x for p in check_props(tree, private, state, cwd, os.environ.get("YERK_DENYLIST_FILE", ""), reads) for x in ("-p", p)),
           *(f"--setenv={k}={v}" for k, v in check_env(tree, private, state).items()), "--", *init(argv)]
    try:
        began = clock()
        p = run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=cap + 60)
    except BaseException as e:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            systemctl("stop", f"{unit}.service", timeout=30)
        ended(unit, read=False)  # a unit a fault or Ctrl-C left: stopped and reset, so none stays loaded
        if isinstance(e, (OSError, subprocess.SubprocessError)):
            raise NoWall(f"systemd-run: {type(e).__name__}: {e}"[:300]) from e
        raise
    spent = clock() - began if p.returncode else 0.0     # the caller's clock, read before anything else is asked
    word = ended(unit) if p.returncode else ""          # a check that ends 0 leaves no unit: nothing to read or reset
    if p.returncode >= 200 or p.returncode and not p.stdout.strip() and NO_START.search(p.stderr):
        said = " ".join(p.stderr.split())[:300]
        # the unit's own start step failed: its codes are 200 and up; 203, its command could not be executed
        raise NoWall(NO_EXEC + (f": {said}" if said else "") if p.returncode == 203 else f"systemd-run exited {p.returncode}: {said}")
    r = Ran(argv, p.returncode, p.stdout, p.stderr)
    r.limit = cap if p.returncode and spent >= cap else 0     # RuntimeMaxSec ended it: it never ends sooner on its own
    r.word = word
    return r


def ended(unit: str, read: bool = True) -> str:
    """A deploy check's unit (checked) once it has ended: its Result read (`read`), then the unit reset-failed, each once, so
    no failed unit stays loaded. systemd's word, or "" when it cannot be read (no bus, a timeout, no systemctl) or reads
    success, what systemd says of a unit it does not hold. Never raises: a read or a reset that fails changes nothing else."""
    word = ""
    if read:
        with contextlib.suppress(Exception):
            p = systemctl("show", f"{unit}.service", "-p", "Result", "--value", timeout=30)
            said = "" if p.returncode else p.stdout.strip()
            word = said if re.fullmatch(r"[a-z][a-z-]*", said) and said != "success" else ""
    with contextlib.suppress(Exception):
        systemctl("reset-failed", f"{unit}.service", timeout=30)
    return word


def run(spec_path: Path) -> int:
    """Inside the unit: claude under the account the environment names, the prompt on stdin."""
    spec = json.loads(spec_path.read_text())
    tok = os.environ.get("YERK_TOKEN_FILE")
    account = Account(str(spec["account"]), Path(os.environ["CLAUDE_CONFIG_DIR"]), token_file=Path(tok) if tok else None)
    env = claude_env(spec, account)
    argv = [str(spec["claude"]), "-p", "--output-format", "stream-json", "--verbose", "--model", str(spec["model"]),
            "--session-id", str(spec["session_id"]), "--setting-sources", "", "--strict-mcp-config",
            "--tools", ",".join(spec["tools"]), "--disallowedTools", "Agent", "--permission-mode",
            str(spec["permission_mode"]), *(["--effort", str(spec["effort"])] if spec.get("effort") else [])]
    granted = [f"mcp__yerk__{t}" for t in (*ALWAYS, *(x for x in spec.get("yerk_tools") or [] if x in WORKER_TOOLS))] + list(spec.get("addon_tools", []))
    if spec.get("mcp_config"):     # its own server: `problem`, the read-only tools it was given; and the room's add-on tools
        argv += ["--mcp-config", str(spec["mcp_config"]), "--allowedTools", ",".join(granted)]
    if spec.get("settings"):                                   # the gates' hook (gate_settings)
        argv += ["--settings", str(spec["settings"])]
    os.dup2(os.open(spec["prompt"], os.O_RDONLY), 0)         # the prompt on stdin; the opened fd closes on exec
    with contextlib.suppress(OSError):                       # when its clock starts (clock.py); without it, when PROMPT.md was written
        (spec_path.parent / ".started").write_text(f"{time.time():.0f}")
    os.execvpe(argv[0], argv, env)


def claude_env(spec: dict[str, Any], account: Account) -> dict[str, str]:
    """claude's environment in the unit: the unit's own as ENV_KEEP allows it, on its account, and for a hidden one the config
    folder Systemd.own made, for an open one NO_UPSTREAM. A people room's worker has no CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: with it
    Claude Code asks approval for a pipe, a $(...) or a redirect, which a worker cannot give, and the sandbox keeps the token from its shell already."""
    keep = (*ENV_KEEP, "XDG_CONFIG_HOME") if spec.get("hidden") else ENV_KEEP
    return {**account_env(account, {k: v for k, v in os.environ.items() if k in keep}), **({} if spec.get("hidden") else NO_UPSTREAM)}


def serve_addons(folder: Path) -> int:
    """A people room's worker's add-ons unit (Systemd.serve), outside its own as a room's servers run outside the room's sandbox:
    the tables in its folder's addons.json read once, each env given PEOPLE_ADDON after its own (no table clears it), then one
    socket each in its folder's addons/, 0600, served one connection at a time (pump_addon)."""
    servers = {str(k): {**dict(v), "env": {**dict(dict(v).get("env") or {}), PEOPLE_ADDON: "1"}}
               for k, v in dict(json.loads((folder / ADDONS).read_text()).get("servers") or {}).items()}
    (folder / SOCKETS).mkdir(mode=0o700, exist_ok=True)
    os.chdir(folder / SOCKETS)                          # each socket by its own name: a long folder still binds
    threads, old = [], os.umask(0o177)                  # each socket 0600 from its bind; its server's files as the unit's own
    for name, table in servers.items():
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f"{name}.sock")
        (sock := socket.socket(socket.AF_UNIX)).bind(f"{name}.sock")
        sock.listen(1)
        threads.append(threading.Thread(target=pump_addon, args=(sock, table), daemon=True))
    os.umask(old)
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return 0


def pump_addon(sock: socket.socket, table: dict[str, Any]) -> None:
    """One add-on's socket, a connection at a time: its server started from its table, its stdout to the connection and the
    connection to its stdin, and ended with it. It runs in the cwd its rooms.toml table names, else in the worker's own work
    folder (YERK_WORK_DIR); a link, a FIFO, a file or nothing there starts no server."""
    argv, env = [str(table.get("command") or ""), *(str(a) for a in table.get("args") or [])], {**os.environ, **{str(k): str(v) for k, v in dict(table.get("env") or {}).items()}}
    work = "" if table.get("cwd") else str(dict(table.get("env") or {}).get("YERK_WORK_DIR") or "")
    while True:
        conn, _ = sock.accept()
        try:
            # entered by its descriptor, never by its path again, which the worker's shell can swap
            with nolink.Folder(Path(work).parent, Path(work).name, make=False) if work else contextlib.nullcontext() as at:
                proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,   # in its own work folder
                                        cwd=str(at.proc()) if at else str(table.get("cwd") or "") or None)
        except OSError as e:
            print(f"add-on {argv[0]!r} did not start: {e}", file=sys.stderr, flush=True)
            conn.close()
            continue
        down = threading.Thread(target=lambda: _pump(proc.stdout.read1, conn.sendall, lambda: conn.shutdown(socket.SHUT_WR)), daemon=True)  # type: ignore[union-attr]
        down.start()
        _pump(lambda n: conn.recv(n), lambda b: (proc.stdin.write(b), proc.stdin.flush()), proc.stdin.close)  # type: ignore[union-attr]
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)
        proc.kill()
        proc.wait()
        down.join(timeout=5)
        conn.close()


def _pump(read: Callable[[int], bytes], write: Callable[[bytes], Any], done: Callable[[], Any]) -> None:
    """Bytes from `read` to `write` until either ends, then `done`; a side that closed ends it quietly."""
    with contextlib.suppress(OSError, ValueError):
        while (b := read(65536)):
            write(b)
    with contextlib.suppress(OSError, ValueError):
        done()


def post(folder: Path) -> int:
    """ExecStopPost: how the unit ended, as systemd tells it, and how many of its processes the kernel killed for memory (oom_kills), in exit.json. First, so
    its record has both with the daemon down too, its report and tasks are copied from its ground (carry) and what a hidden one committed in its own git is
    packed up (owngit.pack), behind its own wall; a fault in either is a line in its log, since with no exit written the worker would be lost."""
    try:
        carry(folder)
    except Exception as e:
        print(f"its report and its tasks were not copied from its ground ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
    spec = Systemd._spec(folder)
    cold = isinstance(need := spec.get("need"), dict) and need.get("role") == "read"      # a cold read hands back none
    back = [f"need-{need.get('day')}-{need.get('n')}"] if isinstance(need, dict) else sorted(reported(folder / REPORT))     # as hands_back, with no store in here
    lost = owngit.pack(folder, back) if spec.get("git") == "own" and not cold else []       # before the exit is there, by which the daemon looks for them
    rec: dict[str, Any] = {"result": os.environ.get("SERVICE_RESULT", ""), "code": os.environ.get("EXIT_CODE", ""),
                           "status": os.environ.get("EXIT_STATUS", ""), "ended": round(time.time(), 3)}
    if (n := oom_kills()) is not None:
        rec["oom_kill"] = n
    if lost:
        rec["git"] = lost
    if n and (rec["result"], rec["code"], rec["status"]) == ("exit-code", "exited", "137") and spec.get("hidden"):
        # a hidden worker's INIT ends 137 where the kernel's KILL ended its command: told as an open unit's
        rec.update(result="signal", code="killed", status="KILL")
    write_private(folder / EXIT, json.dumps(rec))
    return 0


def oom_kills() -> int | None:
    """memory.events' oom_kill of the cgroup this process runs in: the processes any OOM killer killed there, its children's
    included; None when it cannot be read. Only inside a unit (systemd's INVOCATION_ID): ExecStopPost runs in the unit's own
    cgroup, which still exists then (seen on systemd 259, 2026-11-11), and anywhere else the count is another cgroup's."""
    if not os.environ.get("INVOCATION_ID"):
        return None
    try:
        own = next(x[3:] for x in OWN_CGROUP.read_text().splitlines() if x.startswith("0::"))
        events = (CGROUP / own.lstrip("/") / "memory.events").read_text().split()       # "low 0 high 0 ... oom_kill 1 ..."
        return int(events[events.index("oom_kill") + 1])
    except (OSError, ValueError, IndexError, StopIteration):
        return None


# the watch
class Watch:
    """inotify on each running worker's folder, read on the event loop: the daemon wakes when a file
    there is written or moved in (TASKS.md ticked, exit.json written), never on a timer."""
    EVENT = struct.Struct("iIII")
    MASK = 0x8 | 0x80                   # IN_CLOSE_WRITE | IN_MOVED_TO

    def __init__(self, loop: asyncio.AbstractEventLoop, on_file: Callable[[Path, str], None]):
        import ctypes
        self.libc = ctypes.CDLL("libc.so.6", use_errno=True)
        self.fd = int(self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC))
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1 failed")
        self.dirs: dict[int, Path] = {}
        self.on_file = on_file
        loop.add_reader(self.fd, self._read)

    def add(self, d: Path) -> None:
        if (wd := int(self.libc.inotify_add_watch(self.fd, os.fsencode(d), self.MASK))) < 0:
            raise OSError(f"inotify_add_watch failed for {d}")
        self.dirs[wd] = d

    def drop(self, d: Path) -> None:
        for wd, x in list(self.dirs.items()):
            if x == d:
                self.libc.inotify_rm_watch(self.fd, wd)
                del self.dirs[wd]

    def _read(self) -> None:
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        i = 0
        while i + self.EVENT.size <= len(data):
            wd, _, _, n = self.EVENT.unpack_from(data, i)
            name = data[i + self.EVENT.size:i + self.EVENT.size + n].split(b"\0", 1)[0].decode(errors="replace")
            i += self.EVENT.size + n
            if wd in self.dirs and name:
                self.on_file(self.dirs[wd], name)


# the card
def own_file(folder: Path, *parts: str, most: int, tail: bool = False) -> bytes | None:
    """A file of a worker's own folder as the daemon reads it, outside the worker's unit, whose shell writes that folder: each
    part opened from the one above with no link followed (nolink.pinned), a regular file alone, at most `most` bytes (its last
    with `tail`). None for anything else at any part, which each caller reads as no report, no rows, no message."""
    *up, name = parts
    try:
        at = nolink.pinned(folder, *up, make=False)
    except OSError:
        return None
    try:
        # one open and its descriptor, never a look and then an open: the shell could swap the file between
        fd = os.open(nolink.plain(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=at)
    except OSError:
        return None
    finally:
        os.close(at)
    try:
        if not stat.S_ISREG((st := os.fstat(fd)).st_mode):
            return None
        if tail and st.st_size > most:
            os.lseek(fd, st.st_size - most, os.SEEK_SET)
        got: list[bytes] = []
        while (left := most - sum(map(len, got))) > 0 and (b := os.read(fd, min(left, TAIL_BLOCK))):
            got.append(b)
        return b"".join(got)
    except OSError:
        return None
    finally:
        os.close(fd)


# a worker's ground ([workers] scratch): the folder it stands and writes in, on a disk of its own, beside its record
def mount(folder: Path) -> Path | None:
    """The mount point `folder` is on, the nearest at or above it; None for the root's and for one the home folder lies under: what
    is written there lands on the owner's own disk."""
    at = next((p for p in (folder, *folder.parents) if os.path.ismount(p)), None)
    return None if at is None or Path.home().resolve().is_relative_to(at) else at


def ground(folder: Path) -> Path:
    """Where the worker whose record is `folder` stands: the `ground` its worker.json names, else `folder`, whatever [workers]
    scratch says now, so those already on that disk are still followed. Asked of a record, never of a ground: a worker.json in
    there would be the worker's own. Read here, not through the launcher's class, as started_for reads it."""
    at = kept_json(folder / "worker.json").get("ground")   # none, or no table: it stands in its record
    return Path(at) if isinstance(at, str) and os.path.isabs(at) else folder


def space(scratch: Path) -> os.statvfs_result | None:
    """The disk `scratch` is on as its file system counts it, in blocks; None while it is not mounted."""
    try:
        return os.statvfs(at) if (at := mount(scratch)) else None
    except OSError:                                      # gone between the two
        return None


def low(disk: os.statvfs_result | None, part: float) -> bool:
    """Are less than `part` of a mounted disk's blocks (space) free to this user? The one reading of how full the workers' disk is: a
    start's (barred at LEAST, Workers.sweep_early at retention.EARLY), the sweep's (retention.run) and the doctor's."""
    return disk is not None and disk.f_bavail < part * disk.f_blocks


def barred(scratch: Path) -> str:
    """Why no new worker may stand on the disk `scratch` is on, in words, else "": it is not mounted, or less than LEAST of its blocks
    are free to this user. That worker stands on the root, as with no such setting (Workers.start): none is stopped by this disk."""
    return words.SCRATCH_GONE if (disk := space(scratch)) is None else words.SCRATCH_FULL if low(disk, LEAST) else ""


def carry(folder: Path) -> None:
    """A worker's report and tasks copied from its ground to its record `folder`, where the card, the relay and `worker report`
    read them: each a regular file (own_file), not empty and changed no earlier than the record's, by ctime, which a rename moves
    too; an empty one in the record always gives way. A copy, since `sed -i` renames a new file over a link."""
    if (at := ground(folder)) == folder:
        return
    for name in (REPORT, TASKS):
        mine: bytes | None = None
        with contextlib.suppress(FileNotFoundError):     # one taken away between two reads: no file
            for _ in range(CARRIES):  # again while the ground's changed under the copy: a write that lands then has the earlier time
                new, old = (own_file(p, name, most=TAIL_MOST) for p in (at, folder))
                # a report written straight to the record, the disk full, is never lost to the older one
                if not new or new == old or old and old != mine and \
                        os.lstat(at / name).st_ctime_ns < os.lstat(folder / name).st_ctime_ns:
                    break
                with nolink.Folder(folder.parent, folder.name, make=False) as f:
                    f.write(name, mine := new)


def keep_out(folder: Path) -> None:
    """Each top folder of a worker's ground that holds a file named KEEP, copied whole to its record `folder`, which outlives that
    disk's clocks; one there already is left. A link in it stays a link; a FIFO, a socket or a device is left out. One that will
    not be copied keeps no other from it: the first such error is raised at the end."""
    from .retention import KEEP, opened                  # late: retention reads this module
    if (at := ground(folder)) == folder:
        return

    def aside(d: str, names: list[str]) -> list[str]:
        return [n for n in names if stat.S_IFMT(os.lstat(os.path.join(d, n)).st_mode) not in (stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK)]
    bad: Exception | None = None
    for sub in sorted(at.iterdir()):
        to, tmp = folder / sub.name, folder / f".keep-{secrets.token_hex(4)}.tmp"
        if sub.is_symlink() or not os.path.isfile(sub / KEEP) or os.path.islink(sub / KEEP) or to.is_dir() and not to.is_symlink():
            continue
        try:
            shutil.copytree(sub, tmp, symlinks=True, ignore=aside)
            if to.is_symlink():                          # a link at its name (the record's own `ground` too) is replaced, never followed
                to.unlink()
            tmp.rename(to)  # under a name of its own until here, so no half of one ever stands there
        except (OSError, RecursionError) as e:
            bad = bad or e
            opened(tmp)
            shutil.rmtree(tmp, ignore_errors=True)
    if bad is not None:
        raise bad


def kept_tops(home: Path) -> list[str]:
    """The kept folders of a worker in `home`, its record or its ground, by name: each real top folder of it holding a regular file
    named KEEP, as keep_out reads one. Never a dot folder, and never the record's own git (owngit.GITS), which Yerk AI marks and reads."""
    from .retention import KEEP                          # late: retention reads this module
    with contextlib.suppress(OSError):
        return sorted(e.name for e in os.scandir(home) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")
                      and e.name != owngit.GITS and os.path.isfile(k := os.path.join(e.path, KEEP)) and not os.path.islink(k))
    return []


def trash_kept(folder: Path, state: Path, paths: list[str], now: float) -> dict[str, Any]:
    """`worker` trash: each of `paths`, a kept folder (kept_tops) of the ended worker whose record is `folder` or a part of one, moved to the trash
    where it stands: the record's to <state>/trash/<day>/workers/<id>/, the ground's to that ground's own .trash, on its disk. Each is renamed
    through its parent held from the worker's folder (nolink): a link on the way moves nothing. {ok, trashed, size, moved, ground, alone, failed}."""
    from .retention import day, size, tree               # late: retention reads this module
    wid, at = folder.name, ground(folder)
    homes: list[tuple[Path, Path, tuple[str, ...]]] = [(folder, state, ("trash", day(now), "workers", wid))]
    if at != folder and at.name == wid and at.is_dir() and not at.is_symlink():     # as the sweep takes a ground: its worker's id, a folder of its own
        homes.append((at, at, (BIN, day(now))))
    kept = {home: kept_tops(home) for home, _, _ in homes}
    trashed, alone, failed, moved, there = list[str](), list[str](), list[dict[str, str]](), [0, 0], False
    for raw in paths:                                    # as a path inside the worker's folder, or a whole one under its record or its ground
        inside = next((Path(raw).relative_to(home) for home, _, _ in homes if Path(raw).is_absolute() and Path(raw).is_relative_to(home)), Path(raw))
        parts, went, why = inside.parts, list[Path](), ""
        if inside.is_absolute() or not parts or ".." in parts or not any(parts[0] in tops for tops in kept.values()):
            names = ", ".join(sorted({t for tops in kept.values() for t in tops})) or words.PEOPLE_NONE
            failed.append({"path": raw, "why": words.KEPT_NOT_KEPT.format(path=words.line(raw, 200), id=wid, kept=names)})
            continue
        for home, root, bin_ in homes:
            if parts[0] not in kept[home]:
                continue
            try:
                with nolink.Folder(home, *parts[:-1], make=False) as src:
                    os.stat(name := nolink.plain(parts[-1]), dir_fd=src.fd, follow_symlinks=False)
                    nbytes = size(tree(home / inside, src.fd))
                    with nolink.Folder(root, *bin_, *parts[:-1], mode=0o700) as dst:
                        to = name
                        with contextlib.suppress(FileNotFoundError):     # one of that name went there today already: beside it
                            os.stat(name, dir_fd=dst.fd, follow_symlinks=False)
                            to = f"{name}.{time.time_ns()}"
                        os.rename(name, to, src_dir_fd=src.fd, dst_dir_fd=dst.fd)
                went.append(home)
                moved[home != folder] += nbytes * (len(went) == 1)     # a part's size once: the record's, or the ground's where that held it alone
            except FileNotFoundError:                    # not in this one of the two: the other may hold it
                continue
            except OSError as e:
                why = why or (words.KEPT_LINK if isinstance(e, nolink.Linked) else words.KEPT_STUCK.format(why=e.strerror or type(e).__name__))
                break                                    # the record's stays: so does the ground's, which its own trash would keep a day
        if went:                                         # from one of the two at least: what kept the other is said beside it
            trashed.append(str(inside))
            alone, there = alone + [str(inside)] * (went[0] != folder), there or len(went) > 1
        if why or not went:
            failed.append({"path": raw, "why": why or words.DELETE_NOT_THERE.format(path=words.line(raw, 200))})
    # moved: the bytes that went from the record, and from the ground alone; ground: a part went from both; alone: those the record held nothing of
    return {"ok": not failed, "trashed": trashed, "size": words.size(sum(moved)), "moved": moved, "ground": there,
            **({"alone": alone} if alone else {}), **({"failed": failed} if failed else {})}


def cut(text: str, most: int) -> str:
    """`text` held to `most` characters, between two words of it, so no half of a key is left: half of one has no shape."""
    return text if len(text) <= most else text[:most].rpartition(" ")[0].rstrip(" ") or f"{len(text):,} characters with no space"


def whole(text: str) -> str:
    """`text` on one line: a break a secret runs over taken out, so the masker sees its shape, any other one space (half a
    character, and a break spelled out as JSON spells it, left as it stands)."""
    from . import sources
    bits = BREAK.split(text)                                         # a piece, a break, a piece, ...
    if len(bits) == 1:
        return text
    bare = "".join(bits[::2])
    over, read = bytearray(len(bare) + 1), GIANT.sub(lambda m: "w" * len(m[0]), bare)
    for rx in (sources.SECRET, GIANT, *VALUES):                      # every place inside one, its two ends aside
        for m in rx.finditer(bare if rx is GIANT else read):
            over[m.start() + 1:m.end()] = b"\1" * (m.end() - m.start() - 1)
    out, at = [], 0
    for piece, gap in zip(bits[::2], [*bits[1::2], ""]):
        at += len(piece)
        out += [piece, "" if over[at] else " " if gap == "\n" else gap]
    return "".join(out)


def odd(word: str) -> int:
    """The characters of a word that stand in parts no word has: a part that is neither one word with a number after it, a number, a
    time nor a short id (PART), and has a digit in it or letters in the cases no word has (they change at every third or oftener)."""
    return sum(len(x) for x in PARTS.split(word) if not PART.fullmatch(x) and (
        not x.isalpha() or sum(a.isupper() != b.isupper() for a, b in zip(x, x[1:])) * 3 >= len(x)))


def key_like(word: str) -> bool:
    """A word that may be a key, whole or most of one: one that starts as a known kind does (STARTS); with ODD characters or more in
    parts no word has (odd); or a run of LONG or more, its dots aside, with a letter and a digit in it, but for a path or a file name."""
    return bool(STARTS.match(word)) or odd(word) >= ODD or not ("/" in word or EXT.search(word)) and any(
        len(x) >= LONG and any(map(str.isdigit, x)) and any(map(str.isalpha, x)) for x in word.split("."))


def long_out(text: str) -> str:
    """`text` with every long word that may be a key withheld (key_like), one broken into pieces too (two or more in a row that no
    word is, LONG characters in all), and with each what is broken off beside it: one mark for them together. One pass."""
    gaps, said = [""], list[str]()                                   # what stands before each word, and the words
    for i, x in enumerate(BITS.split(text)):
        if i % 2 and (x[0] in "[" + OUT + LONG_OUT or any(map(str.isalnum, x))):
            said.append(x)
            gaps.append("")
        else:
            gaps[-1] += x
    n = len(said)
    out = [x[0] in "[" + OUT + LONG_OUT or key_like(x) for x in said]
    near = [0 < i and len(gaps[i]) <= NEAR for i in range(n)]        # beside the word before it
    piece = [len(x) >= PIECE and odd(x) > 0 for x in said]
    i = 0
    while i < n:
        k = i + 1
        while k < n and piece[i] and piece[k] and near[k]:
            k += 1
        if k > i + 1 and sum(map(len, said[i:k])) >= LONG:
            out[i:k] = [True] * (k - i)
        i = k
    loose = [len(x) >= PIECE and not WORD.fullmatch(x) for x in said]
    for i in range(1, n):
        out[i] = out[i] or near[i] and out[i - 1] and loose[i]
    for i in range(n - 1, 0, -1):
        out[i - 1] = out[i - 1] or near[i] and out[i] and loose[i - 1]
    got = [gaps[0]]
    for i, x in enumerate(said):
        x = x if not out[i] or x[0] in "[" + OUT else LONG_OUT
        if i and out[i] and out[i - 1] and near[i] and (LONG_OUT in (x, got[-2]) or x == got[-2]):
            got[-2:] = [got[-2] if x == LONG_OUT else x, gaps[i + 1]]
        else:
            got += [x, gaps[i + 1]]
    return "".join(got)


def masked(text: str) -> str:
    """`text` with every secret out: what the masker knows by its shape, then the values it does not (VALUES), then the long
    words and what is broken off beside one that is withheld (long_out)."""
    from . import sources
    text = sources.scrub(BY_NAME_QUOTED.sub(r"\1" + OUT, GIANT.sub(LONG_OUT, text)))
    for rx in VALUES:
        text = rx.sub(r"\1" + OUT, text)
    return long_out(text).translate(MARKS)


def problem_of(kind: Any, what: str) -> tuple[str, str]:
    """A problem as both who take it read it, the worker's server before its write and the daemon after its read: its kind (one of
    PROBLEM_KINDS, else "other") and its words on one line, no secret in them. The steps stand in this order, since each would
    break what the next looks for. It errs to withholding; the cut to PROBLEM_MOST is the caller's."""
    from . import hidden                             # late, as sources above: it reads the mail and memory modules, and only a problem needs it
    text = PEM.sub("[private-key withheld]", UNSEEN.sub("", hidden.out(cut(what, 4 * PROBLEM_READ))))
    # cut before the masker, whose time on a line made to slow it grows by the square with the daemon's loop held for it
    text = cut(GAP.sub(lambda m: "\n" if m[0].strip(" ") else " ", text).strip(), PROBLEM_READ)
    bits = CODES.split(PEM.sub("[private-key withheld]", whole(text)))                # its numbers every second one
    text = "".join(x if i % 2 else masked(x) for i, x in enumerate(bits))
    return str(kind) if kind in PROBLEM_KINDS else "other", " ".join(text.encode("utf-8", "replace").decode().split())


def pathless(text: str) -> str:
    """`text` with each file path in it as its last name, as words.no_paths gives one, and the ones that leaves too: in quotes
    with spaces in it, after file://, ssh:// and the like (the host kept), after a colon, a Windows one."""
    def last(m: re.Match[str]) -> str:
        q = m[0][0] if m[0][0] in "\"'`" else ""                     # a quoted one's, kept; a path of one name stays as it is
        parts = [x for x in re.split(r"[/\\]", m[0].strip("\"'`")) if x.strip("~.")]
        return q + parts[-1] + q if len(parts) > 1 else m[0]
    text = QUOTED.sub(last, text)
    text = SCHEME.sub(lambda m: (f"{m[1]}://{m[2]}/" if m[2] else "") + m[3].rstrip("/").rpartition("/")[2], text)
    return words.no_paths(LOCAL.sub(last, WINDOWS.sub(r"\1", text)))


def filed(line: str, started: float, now: float) -> tuple[str, str, float] | None:
    """One line of a worker's PROBLEMS as the daemon takes it: (its kind, its words, when), the words as problem_of gives them,
    no path in them (pathless), then cut; its own time where that lies in the worker's run so far, else `now`. None for a line
    that is no JSON object with words in `what`."""
    try:
        x = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(x, dict) or not isinstance(x.get("what"), str):
        return None
    (kind, what), at = problem_of(x.get("kind"), x["what"]), x.get("at")
    what = pathless(what)[:PROBLEM_MOST].strip()
    return (kind, what, float(at) if type(at) is int and started <= at <= now else now) if what else None


def tasks_of(path: Path) -> list[tuple[bool, str]]:
    """TASKS.md's checklist lines: (ticked, text), read through own_file (none at a link, a FIFO or no file)."""
    lines = (own_file(path.parent, path.name, most=ROWS_MOST) or b"").decode(errors="replace").splitlines()
    return [(m.group(1) != " ", m.group(2)) for x in lines if (m := TICK.match(x))]


def first_line(path: Path) -> str:
    """The report's first non-empty line, heading marks dropped; "" when there is no report (own_file: none at a link)."""
    return first_of(io.TextIOWrapper(io.BytesIO(own_file(path.parent, path.name, most=LINE_MOST) or b""), errors="replace"))


def first_of(lines: Iterable[str]) -> str:
    """The first of `lines` with a word in it, heading marks dropped (first_line); "" for none."""
    return next((short(x.strip().lstrip("#").strip(), 200) for x in lines if x.strip()), "")


def reported(path: Path) -> set[str]:
    """The branch the report's first line names, as a need's builder writes it (`branch NAME at SHA: ...`); none for any other line."""
    from . import needs                                      # late: needs is the pipeline's, and imports nothing of a room's worker
    return {m[1]} if (m := needs.BRANCH.search(first := first_line(path))) and not needs.NO_BRANCH.match(first) else set()


def second_line(path: Path) -> str:
    """The report's second non-empty line as `first_line` reads the first, but whole, since a command cut short is another command: a cold
    read's `rehearse:` line (Pipeline.ended). "" when there is none."""
    rows = [x.strip().lstrip("#").strip() for x in (own_file(path.parent, path.name, most=LINE_MOST) or b"").decode(errors="replace").splitlines() if x.strip()]
    return rows[1] if len(rows) > 1 else ""


def last_message(folder: Path) -> str:
    """A worker's last message: the `result` of the last result event in its stdout.jsonl (last_result's)."""
    return str((last_result(folder / "stdout.jsonl") or {}).get("result") or "").strip()


def unsaid(said: str) -> str | None:
    """What stands above the last line of a run's last message where that line is exactly NO_REPLY, "" for the token alone: it ends quiet, whatever it wrote
    first (a small model closes on a sentence, a blank line and the token). None for any other last line: the token inside a line or above one asks nothing."""
    above, _, last = said.strip().rpartition("\n")
    return above.strip() if last.strip() == words.NO_REPLY else None


def shown(said: str) -> str:
    """A worker's last message as its room reads it: its hidden characters out and each secret's shape withheld (sources.scrub), LAST_MOST characters of it at most."""
    from . import hidden, sources                         # late, as in masked
    return sources.scrub(hidden.out(cut(said, LAST_MOST))) + "\n..." * (len(said) > LAST_MOST)


def last_words(row: dict[str, Any]) -> str:
    """The report of a worker that wrote no REPORT.md, or an empty one: its last message (shown), less a last line of exactly NO_REPLY (unsaid). "" for one whose
    REPORT.md has a word in it, for the token alone, for none, and for a run that ended in an error, whose last message is Claude Code's own and may speak of the account."""
    at = Path(str(row["report"]))
    if (own_file(at.parent, at.name, most=LINE_MOST) or b"").strip():
        return ""
    ev = last_result(Path(str(row.get("staging") or at.parent)) / "stdout.jsonl") or {}
    said = "" if ev.get("is_error") else str(ev.get("result") or "").strip()
    return shown(said if (above := unsaid(said)) is None else above)


def last_result(path: Path, most: int = TAIL_MOST) -> dict[str, Any] | None:
    """The last result event in a stdout.jsonl, read through own_file from the file's end and never past its last `most`
    bytes, so a long run's file is never read whole; None when none is there, or the file cannot be read (a link, a FIFO)."""
    if (data := own_file(path.parent, path.name, most=most + 1, tail=True)) is None:
        return None
    lines = data[-most:].split(b"\n") if most > 0 else []
    if len(data) > most:                                 # the window starts inside the file: its first piece may be a cut line
        lines = lines[1:]
    for line in reversed(lines):
        if b'"result"' not in line:
            continue
        try:
            ev = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(ev, dict) and ev.get("type") == "result":
            return ev
    return None


def exit_of(folder: Path) -> dict[str, Any]:
    """The exit record its unit's ExecStopPost wrote (post), read through own_file: {} for none, a link, a FIFO or no table."""
    try:
        x = json.loads(own_file(folder, EXIT, most=EXIT_MOST) or b"{}")
    except (ValueError, RecursionError):
        return {}
    return x if isinstance(x, dict) else {}


def exited(folder: Path) -> bool:
    """An exit record is there: a regular file at exit.json, never one a link names (own_file)."""
    return own_file(folder, EXIT, most=0) is not None


def run_use(folder: Path) -> dict[str, Any]:
    """A worker's use of its account, from the last result event in its stdout.jsonl: its run's tokens by model summed
    (modelUsage) and its estimate (total_cost_usd, None where it is no finite number). {} when it left no result, a crash's, or
    one whose modelUsage is missing, empty or no table of counts: its use is unknown."""
    ev = last_result(folder / "stdout.jsonl")
    if ev is None or ev.get("subtype") == CRASHED:
        return {}
    by = ev.get("modelUsage")
    # never zero tokens, which would count and move the record's start (Ledger.use_from)
    if not by or not isinstance(by, dict) or not all(isinstance(m, dict) for m in by.values()):
        return {}
    n = dict.fromkeys(("inputTokens", "cacheCreationInputTokens", "cacheReadInputTokens", "outputTokens"), 0)
    for m in by.values():
        for k in n:
            if (c := count_of(m.get(k) or 0)) is None:
                return {}
            n[k] += c
    return {"tokens_in": n["inputTokens"] + n["cacheCreationInputTokens"], "tokens_written": n["cacheCreationInputTokens"],
            "tokens_cached": n["cacheReadInputTokens"], "tokens_out": n["outputTokens"], "usd": total_of(ev.get("total_cost_usd"))}


def took(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}h {s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m {s % 60:02d}s"


def settled_state(row: dict[str, Any], items: list[tuple[bool, str]], end: dict[str, Any]) -> tuple[str, str]:
    """(mark, words) of a worker that ended, from its exit and its rows."""
    state, ticked = str(end["exit"]), sum(1 for t, _ in items if t)
    if end.get("unrun"):
        state = "unrun"
    elif state == "done" and not (end.get("has_report") or end.get("last")):
        state = "no report"
    elif state == "done" and items and ticked < len(items):
        state = "partly"
    why = words.died("oom-kill" if for_memory(end) else str(end.get("result_code") or "")) if state == "died" else ""
    return words.outcome(state, cap=words.span(float(row["cap"])), why=why, ticked=ticked, rows=len(items))


def for_memory(end: dict[str, Any]) -> bool:
    """A death for memory: systemd says oom-kill (a unit under OOMPolicy=stop exits 143), or the main
    process was killed with KILL in a unit whose cgroup counted a kill for memory (OOMPolicy=continue says signal)."""
    return end.get("exit") == "died" and (end.get("result_code") == "oom-kill"
                                          or (str(end.get("status") or "") == "KILL" and int(end.get("oom_kill") or 0) > 0))


def past_note(row: dict[str, Any]) -> str:
    """The line of a running worker that started while the machine was held ([workers] hold): asked to (`now`), or held
    past [workers] hold_most, with how long it was in line; else ""."""
    if row.get("past") == "most":
        return words.PAST_MOST.format(span=words.span(float(row["started"]) - float(row.get("queued") or row["started"])))
    return words.PAST_NOW if row.get("past") == "now" else ""


def oom_note(end: dict[str, Any]) -> str:
    """The line of a worker that lost a process to memory and ended any other way; "" when none was or it died for memory."""
    n = int(end.get("oom_kill") or 0)
    return words.OOM_LOST[n > 1].format(n=n) if n > 0 and not for_memory(end) else ""


def cut_off(end: dict[str, Any]) -> bool:
    """A worker that died from a stop nobody asked for, a box shutdown: settled "died", which a row with a stop request never is,
    and ended by TERM, exited 143 or killed (exit.json's status is systemd's EXIT_STATUS). Never a death for memory, which would
    only run out again."""
    return end.get("exit") == "died" and str(end.get("status") or "") in ("143", "TERM") and not for_memory(end)


def limit(folder: Path, end: dict[str, Any], failures: FailureTable, now: float) -> dict[str, Any] | None:
    """A worker that died on its account's limit, its stream read with a room's own Turn and failure table: {kind, until (the
    reset the event or its text names, else None), type (the rejected event's rateLimitType), tools (the tool_use blocks its
    messages hold)}. None for any other end, a stop nobody asked for and a death for memory among them."""
    if end.get("exit") != "died" or cut_off(end) or for_memory(end):
        return None
    turn, window, tools = Turn(started=now), "", 0
    for line in (own_file(folder, "stdout.jsonl", most=TAIL_MOST, tail=True) or b"").split(b"\n"):
        with contextlib.suppress(ValueError, RecursionError):
            if isinstance(ev := json.loads(line), dict):
                turn.observe(now, ev)
                info, msg = ev.get("rate_limit_info"), ev.get("message") if ev.get("type") == "assistant" else None
                if ev.get("type") == "rate_limit_event" and isinstance(info, dict) and info.get("status") == "rejected":
                    window = str(info.get("rateLimitType") or "")
                if isinstance(msg, dict) and isinstance(blocks := msg.get("content"), list):
                    tools += sum(1 for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use")
    text = " ".join([turn.text, *turn.errors])
    if turn.outcome == "ok" or (f := failures.classify(turn.error_type, text, turn.flags)).cls != "quota":
        return None
    said = re.search(r"\bresets (?:at )?([^·\n]+)", text, re.I)
    return {"kind": f.kind or "rate_limit", "until": turn.resets or (reset_at(said[1].strip(), now) if said else None),
            "type": window, "tools": tools}


def rested(row: dict[str, Any], end: dict[str, Any], cooldowns: Cooldowns, failures: FailureTable, now: float) -> dict[str, Any] | None:
    """A worker that died on its account's limit (limit): the account rests until the limit's reset, else by failures.toml's
    [cooldown], keyed as a room's quota failure keys it. {account, until} with limit's own read; None for any other end or a row
    with no account. What the rest store raises is raised: its callers log it."""
    name = str(row.get("account") or "")
    if not name or (hit := limit(Path(row["staging"]), end, failures, now)) is None:
        return None
    kind = str(hit["kind"])
    model = str(row.get("model") or "") if kind == "rate_limit" else ""
    # never to an end before the rest it has already, a room's or health's, to a weekly reset
    longest = max((x for x in (hit["until"], cooldowns.until(name, now, model)) if x), default=None)
    until = cooldowns.fail(name, kind, lambda k: failures.cooldown_seconds(kind, k), now, model=model, until=longest)
    return {**hit, "account": name, "until": until}


def footer(parts: Sequence[str]) -> list[str]:
    """A card's small lines: its parts joined by commas, a part that would pass phone width starting a line."""
    foot: list[str] = []
    for x in (x for x in parts if x):
        if foot and words.width(f"{foot[-1]}, {x}") <= words.PHONE:
            foot[-1] += f", {x}"
        else:
            foot.append(x)
    return [words.SUB + x for x in foot]


def card_text(row: dict[str, Any], items: list[tuple[bool, str]], end: dict[str, Any] | None = None,
              accounts: int = 1, privacy: str = "owner", look: words.Look | None = None,
              now: float | None = None) -> str:
    """The worker's card, state first (STYLE.md). Running: its state, its rows and the time so far against the cap. Settled: the
    outcome in plain words, the report's first line, the rows as they were, how long it ran and the command that opens the report;
    settled quiet (end["quiet"]), the done mark and no rows. A job's worker names its job first in the footer."""
    look = look or words.LOOK
    now = time.time() if now is None else now
    ticked = sum(1 for t, _ in items if t)
    started, cap = float(row["started"]), float(row["cap"])
    who, said = words.WORKER.format(id=row["id"]), ""
    job = words.named(words.WORKER_JOB, str(row["job"])) if row.get("job") else ""
    if end is None and row.get("waiting"):               # in line for its account or the PC: no time against the cap yet
        lines = [words.line(f"{words.WORKING} {words.WORKER_HEAD.format(state=words.WAITING_PC if row.get('held') else words.WAITING_ACCOUNT)}"),
                 *([words.line(f"{words.WAITING} {words.PC_ROOM}")] if row.get("held") else []),
                 words.line(f"{words.WAITING} " + (words.IN_LINE if privacy == "owner" else words.IN_LINE_PEOPLE).format(
                     nth=words.nth(int(row.get("line") or 1)), name=row["account"]))]     # a room with people: no account named
        lines += [words.closed(words.line(f"{words.WAITING} {text}")) for _, text in items[-ROWS_SHOWN:]]
        return "\n".join([*lines, *footer([job, who])])
    if end is None:
        mark, state = words.outcome("ticking" if items else "running", ticked=ticked, rows=len(items))
        when = (words.of_cap(now - started, cap) if look.times == "relative"
                else f"started {words.clock(started, now)}, cap {words.span(cap)}")
    else:
        mark, state = settled_state(row, items, end)
        said = str(end.get("result") or "") if end.get("has_report") or end.get("last") else ""
        if end.get("quiet"):                             # its last message ended on a line of exactly NO_REPLY: no token, no rows
            said = "" if said.strip() == words.NO_REPLY else said
            mark, state, items = words.DONE, words.outcome("done")[1] if said else words.QUIET_WORKER, []
        ran = float(end["finished"]) - started
        when = ((f"done in {words.span(ran)}" if end["exit"] == "done" else f"ran {words.of_cap(ran, cap)}")
                if look.times == "relative" else f"ended {words.clock(float(end['finished']), now)}, "
                                                  f"after {words.span(ran)}")
    lines = [words.line(f"{mark} {words.WORKER_HEAD.format(state=words.UNRUN[0] if (end or {}).get('unrun') else state)}")]
    if end is None and row.get("moved") and privacy == "owner":      # its account was full: where it started and why (Workers.move)
        lines += words.wrap(str(row["moved"]))
    if end is None and (note := past_note(row)):
        lines += words.wrap(note)
    if end is not None and (note := oom_note(end)):
        lines.append(words.line(note))
    if end is not None and end["exit"] == "did not start" and end.get("detail") == words.SCRATCH_GONE:   # its disk went while it waited in line
        lines += words.wrap(words.SCRATCH_GONE)
    lines += words.wrap(said)
    current = next((i for i, (t, _) in enumerate(items) if not t), None)
    stuck = words.WORKING if end is None else words.NOT_DONE if mark == words.NOT_DONE else words.WAITING
    rows = [words.closed(words.line(f"{words.DONE if t else stuck if i == current else words.WAITING} {text}")) for i, (t, text) in enumerate(items)]
    if len(rows) > ROWS_SHOWN:
        lines.append(words.SUB + words.EARLIER_ROWS.format(n=len(rows) - ROWS_SHOWN))
    lines += rows[-ROWS_SHOWN:]
    extra = [f"account {row['account']}"] if (accounts > 1 or look.footer == "full") and not (end or {}).get("unlaunched") \
        and privacy == "owner" else []                   # an account is the owner's: never on a card in a room with people
    if end is not None and end["exit"] == "did not start":
        when = ""                                        # it never ran: no time to tell
    elif (end or {}).get("unrun"):                       # nor for one stopped in its line, which says so here: its head has no room for both
        when = words.UNRUN[1]
    lines += footer([job, *([who] if end is None else []), when, *extra])
    if look.footer == "full" and row.get("model"):
        lines.append(words.SUB + f"model {row['model']}")
    if end is not None:
        lines.append(words.SUB + (words.REPORT_SAVED if end.get("has_report") or end.get("last") else words.NO_REPORT).format(id=row["id"]))
        if end.get("has_report") and look.paths == "owner" and privacy == "owner":
            lines.append(words.SUB + str(row["report"]))
    return "\n".join(lines)


# the relay
class Told(str):
    """A worker's report as its room is told it alone, and as it stands in a turn of several (`report`, Inbound.report): as one value, from one read."""
    report: str = ""


def relay_text(row: dict[str, Any], end: dict[str, Any], cap: int, tail: str = "") -> Told:
    """The one harness line the room's session gets: the outcome in plain words, the report's first line and start (with no file the last message, end's `last`,
    called that), and the line the reply ends with; never the path, never the exit (STYLE.md). At most `cap` characters, 0 for all of it; `tail` (a telling a
    restart cut, told again: RELAY_AGAIN) ends it inside the cap. In a turn of several (Told.report) the same, its ask and `tail` left to that turn."""
    _, state = settled_state(row, tasks_of(Path(row["tasks"])), end)
    ran, last = float(end["finished"]) - float(row["started"]), str(end.get("last") or "")
    head = (f"[worker {row['id']} finished] {state}" + f", {words.of_cap(ran, float(row['cap']))}" * (not end.get("unrun"))
            + "".join(f"; {note}" for note in (oom_note(end), *(end.get("git") or ())) if note) + "\n"
            + (f"first line: \"{end['result']}\"\n" if end.get("result") and not last else ""))
    raw = None if last else own_file((at := Path(row["report"])).parent, at.name, most=(most := 4 * cap + 4 if cap else TAIL_MOST))
    body = last or ("(no report file)" if raw is None else raw.decode(errors="replace").strip())
    saved, it = relay_line(row, end), "its last message" if last else "the report"
    whole = (f"{it}, all of it:\n", words.RELAY_ASK.format(under=words.under(cap), saved=saved, where="it is all here, so "
                                                           "there is no file to open"))
    part = (f"{it} begins:\n", words.RELAY_ASK.format(under=words.under(cap), saved=saved, where="the rest is in the report"))
    fits = (raw is None or len(raw) < most) and (not cap or len(head) + len(whole[0]) + len(body) + 1 + len(whole[1]) + len(tail) <= cap)
    label, ask = whole if fits else part                 # a read that filled `most` may have left more of it in the file
    room = cap - len(head) - len(label) - 1 - len(ask) - len(tail)
    if cap and len(body) > room:
        body = body[:max(room - 4, 0)]
        body = (body[:body.rfind("\n")] if "\n" in body else body).rstrip() + "\n..."
    told = Told(f"{head}{label}{body}\n{ask}"[:max(cap - len(tail), 0) if cap else None] + tail)
    told.report = f"{head}{label}{body}"
    return told


def relay_line(row: dict[str, Any], end: dict[str, Any] | None = None) -> str:
    """The line a relay reply always carries: the report is saved, and the command that opens it, or,
    when the worker left neither a report file nor a last message (`end`'s `last`), that there is none. The relay asks for it and
    names it as the line its reply must carry (room.fit adds it when the reply lacks it)."""
    there = (end or {}).get("last") or own_file((at := Path(str(row["report"]))).parent, at.name, most=0) is not None
    return words.SUB + (words.REPORT_SAVED if there else words.NO_REPORT).format(id=row["id"])


def spec_of(row: dict[str, Any]) -> dict[str, Any]:
    """A worker's worker.json (in its folder: `staging`, else its report's); {} when there is none or it is not one. Read
    here, not through the launcher's class, which a test or a stand-in daemon replaces."""
    return dict(kept_json(Path(str(row.get("staging") or Path(str(row["report"])).parent)) / "worker.json"))


def started_for(row: dict[str, Any]) -> str:
    """Who a worker was started for, from its worker.json (spec_of); "" when none."""
    return str(spec_of(row).get("audience") or "")


def uncarded(row: dict[str, Any]) -> bool:
    """A worker started with no card (start's `card` false), as its worker.json says (spec_of): nothing of it is posted in its
    room, and its result is read with `wait`. One a restart found is known too; False when none says so."""
    return spec_of(row).get("card") is False


def kind_of(row: dict[str, Any]) -> str:
    """What a worker is, in a word for a log line: a need's builder, cold read, fix or fold, a job's run, a room with people's
    worker, the pictures backfill's, or a room's."""
    spec = Systemd._spec(Path(str(row["staging"])))
    if isinstance(need := spec.get("need"), dict):
        return {"read": "cold read", "": "builder"}.get(role := str(need.get("role") or ""), role)
    return "job" if row.get("job") else "people room" if spec.get("people") else "pictures" if spec.get("pictures") else "room"


def ending(row: dict[str, Any], x: dict[str, Any], state: str, detail: str, finished: float | None = None,
           result: str | None = None) -> dict[str, Any]:
    """`end`, a worker's end as its card, its hooks and its relay read it: how it settled and its exit record `x`. Built at
    the settle (Workers.complete) and again from the settled ledger row and the same record when a restart cut its relay
    (Workers.retell), so the second telling reads what the first did."""
    report, last = Path(row["report"]), last_words(row)     # with no report file, its last message is its report, here and in the relay
    named = words.LAST_SAID.format(line=first_of(last.split("\n"))) if last else first_line(report) or ("no report file" if state == "done" else "")
    end: dict[str, Any] = {"exit": state, "detail": detail, "finished": float(x.get("ended") or finished or time.time()),
           "result": named if result is None else result, "last": last, "unrun": state == "stopped" and detail == words.UNRUN_SAID,
           "has_report": own_file(report.parent, report.name, most=0) is not None, "result_code": x.get("result") or "", "status": str(x.get("status") or ""),
           "oom_kill": x["oom_kill"] if isinstance(x.get("oom_kill"), int) else 0}
    # its last message read as jobs.py's worker_done reads it: a last line of exactly NO_REPLY (unsaid) settles the card quiet (card_text), no relay
    end["quiet"] = state == "done" and unsaid(last_message(Path(row["staging"])) or end["result"]) is not None
    return end


def retold(end: dict[str, Any]) -> str:
    """The line a relay told again after a restart ends with when its first telling had begun (RELAY_AGAIN): run and cut short by a
    crash ("again", its tries), or by a planned stop, which counts no try ("cut": the session that was cut hears cuts.of's line
    in its place, relay); RELAY_TRIED for one whose turn failed ("tried", Workers.failed_once); "" else."""
    return "\n" + words.RELAY_AGAIN if end.get("again") or end.get("cut") else "\n" + words.RELAY_TRIED if end.get("tried") else ""


def bare(m: Inbound) -> str:
    """A reminder's, a finding's or a failed job's text for a turn of several: without its reply's limit and the line on its cut reply, each said once there.
    A worker's report: what was kept for that as it was asked (Inbound.report)."""
    if m.report:
        return m.report
    text, limit = m.text.removesuffix(m.cut[0][1] if m.cut else ""), words.under(m.cap)
    return "".join(text.rsplit(limit, 1)) if limit else text


def one_turn(turn: list[Inbound]) -> None:
    """The reminders, findings and failed jobs of `turn` (Workers.together) made one message (Inbound.along): Yerk AI's own line above them, then each
    bare, a blank line between two, and under the last the line on their cut reply, the same for each, since one turn was cut."""
    cut = turn[-1].cut
    for m in turn:
        m.text, m.cut = bare(m) + "\n", ()
    turn[-1].text, turn[-1].cut = turn[-1].text[:-1] + (cut[0][1] if cut else ""), cut
    turn[0].text = f"{words.together(len(turn), sum(map(mends, turn)), turn[0].cap)}\n\n{turn[0].text}"
    turn[0].along = tuple(turn[1:])


def reply_cap(turn: Sequence[Inbound], over: Sequence[Inbound] = ()) -> int:
    """The most the one reply to the reports of `turn` may be: one report's for each of them, REPLY_GROWS at most, and on top of it what the turn they go under
    (`over`) may say alone. 0: no limit, an uncapped install's, or where `over` has none (what goes on, whose reply goes out whole)."""
    most = turn[0].cap * min(len(turn), REPLY_GROWS)
    return most if not over else most and (own := min(m.cap for m in over)) and most + own


def reports_turn(turn: list[Inbound], over: Sequence[Inbound] = ()) -> None:
    """The workers' reports of `turn` (Workers.together) made one message (Inbound.along): Yerk AI's own line above them, each under its worker's name with no ask of
    its own (bare), and under the last ONE ask with every worker's own line (`must`) in it, then the line on their cut reply or that they are told again (retold), once.
    `over`: the turn they go along with, made already as it is alone: they stand under it, in words of their own, and the limit they carry is the whole reply's."""
    cap, cut = reply_cap(turn, over), next((m.cut for m in turn if m.cut), ())
    again = cut[0][1] if cut else "\n" + words.RELAY_AGAIN if any(m.text.endswith(words.RELAY_AGAIN) for m in turn) else ""
    for m in turn:                                       # each still its own row, `then` and `must`; `over`'s limit stays on it, for what its turn leaves (Room._rest)
        m.text, m.cut, m.cap = bare(m) + "\n", (), cap
    turn[-1].cut, turn[-1].passed = cut, any(m.passed for m in turn)
    above, ask = (words.REPORTS_ALONG, words.REPORTS_ALONG_ASK) if over else (words.REPORTS, words.REPORTS_ASK)
    turn[-1].text += "\n" + ask.format(under=words.under(cap) + " in all" * bool(cap and over), saved=", ".join(f'"{m.must}"' for m in turn)) + again
    turn[0].text = f"{above.format(n=len(turn))}\n\n{turn[0].text}"
    if not over:
        turn[0].along = tuple(turn[1:])
        return
    said = [m for m in over if m.text]                   # of what several long turns left the first alone says anything (goes_on)
    if again:                                            # one restart cut them all: that is said once, at the end
        said[-1].text, said[-1].cut = said[-1].text.removesuffix(said[-1].cut[0][1] if said[-1].cut else "\n" + words.RELAY_AGAIN), ()
    said[-1].text += "\n"
    over[0].along = (*over[1:], *turn)


def turn_of(ms: Iterable[Inbound]) -> list[Inbound]:
    """Those of `ms` one turn holds, the oldest first: whole ones, TOGETHER_MOST characters of them at most, the reports' own lines half of their one reply."""
    turn, size = list[Inbound](), 0
    for m in sorted(ms, key=lambda m: m.due):
        if turn and (size + len(bare(m)) > TOGETHER_MOST or m.report and m.cap and 2 * sum(len(x.must) + 1 for x in (*turn, m)) > reply_cap([*turn, m])):
            break
        turn, size = [*turn, m], size + len(bare(m))
    return turn


def cut_in(row: dict[str, Any] | None) -> str | bool:
    """Which turn a message was in as a restart cut it, by its row: the key of the one a planned stop cut, True for one a crash did, which leaves no key; False
    for a message never begun. Two alike were cut in one turn, or neither was begun."""
    return str((row or {}).get("cut_turn") or "") or bool((row or {}).get("attempts"))


def goes_on(turn: list[Inbound], ends: list[float], since: bool = False) -> None:
    """What the long turns that ended at `ends` left (`turn`, Workers.together), as its own turn starts: one message, the first one's, with the
    line on their cut reply under it, one for all, since one turn was cut; the others go along with no text of their own."""
    turn[0].cut, turn[0].passed = next((m.cut for m in turn if m.cut), ()), any(m.passed for m in turn)
    # `since`: another's long turn was asked to end after these, so the last one here is not the one meant (pump)
    turn[0].text = words.go_on(ends, turn[0].late or since, any(m.role for m in turn)) + (turn[0].cut[0][1] if turn[0].cut else "")
    for m in turn[1:]:
        m.text = ""
    turn[0].along = tuple(turn[1:])


class Workers:
    """The daemon's workers: start, stop, the watch, the cards, completion, the relay, re-attach.
    Lives on the daemon's event loop; `rooms` and `channels` are the daemon's own tables."""

    def __init__(self, ledger: Ledger, conf: Settings, accounts: list[Account], cooldowns: Cooldowns,
                 rooms: dict[str, Any], channels: dict[str, Any], room_confs: dict[str, dict[str, Any]],
                 launcher: Systemd | None = None, state: Path | None = None, hidden: Sequence[Path] = (), models: dict[str, str] | None = None,
                 reach: Callable[[], Sequence[tuple[Path, str]]] | None = None, hold: Callable[[], str] | None = None,
                 private: Path | str = "", window: Callable[[str], int] | None = None):
        self.ledger, self.conf, self.accounts, self.cooldowns = ledger, conf, accounts, cooldowns
        self.state = state or conf.root.parent             # the daemon's state folder (a worker's tools reach it)
        # the hold a worker's start waits on (`held`): its path checked as the pipeline checks [needs] hold's, against the
        # daemon's state and private folders and its hidden paths; a refused one said once a daemon run (`say`, the daemon's
        # line to the machine room), on `told`; `clock` is time.time, a test's own
        self.private, self.hidden, self.clock = private, tuple(hidden), time.time
        self.say: Callable[[str], Awaitable[Any]] | None = None
        self.most: Callable[[], int] | None = None      # a need's workers at once on one account, the pipeline's (Pipeline.most); unset: per_account
        self.week: Callable[[Account, float], dict[str, Any] | None] | None = None   # an account's week as a job's line reads it (Jobs.week); unset: none moves
        self.told: set[str] = set()
        # a problem a worker filed, told (the daemon's, as `say` is): the ledger's rows it counts with, itself last, to where its
        # post is, "" where there is no room to say it in; an error is a post the room refused. `teller`, the one task that tells
        # them (tell_problems), `untold` its call to go round, `later` a row's id to when one refused may be tried again; `due`,
        # the workers whose file waits for a look; `seen`, a running worker's id to what was read of its file; `unread`, the rows of
        # those whose last look failed, ended or not, which the minute's pass reads again
        self.problem: Callable[[list[dict[str, Any]]], Awaitable[str]] | None = None
        self.teller: asyncio.Future[Any] | None = None
        self.untold = False
        self.later: dict[int, float] = {}
        self.due: set[str] = set()
        self.seen: dict[str, bytes] = {}
        self.unread: dict[str, dict[str, Any]] = {}
        # a worker's id to the lock its carries take in turn (_carry), and the ids of those with one waiting already
        self.carries: dict[str, asyncio.Lock] = {}
        self.backs: dict[str, asyncio.Future[tuple[list[str], dict[str, str]]]] = {}    # a worker's id to the one take of its own git (_back)
        self.behind: set[str] = set()
        self.swept = float("-inf")                      # when the sweep was last started early (sweep_early), on time.monotonic
        self.rooms, self.channels, self.room_confs, self.models = rooms, channels, room_confs, models or {}
        self.window = window       # a room's compaction window by its name (the daemon's Yerkd.window): its workers' unless [workers] says
        # a unit sees the state folder, the private one and the code that runs read-only, its own folder writable and `hidden` not at all
        # (the daemon's: the install's secret, every room's folder, the private layer's secrets/); Systemd.sandbox;
        # and every unit gets [workers] memory_max as its memory ceiling; with [workers] home hidden, the home is not there
        # but what `reach` names (the daemon's: its repositories, the toolchains, the gate)
        self.launcher: Systemd = launcher or Systemd(self.state, hidden, conf.memory_max, conf.home, reach, hold, conf.scratch,
                                                     Path(private) if private else None, conf.git, conf.tasks_max)
        self.gate: dict[str, Any] = {}       # the daemon's [gates] for a worker's hook: trash, private, external (room_gate)
        self.key_file: Callable[[Path], bool] = lambda p: False      # is a path a key file (the daemon's, Yerkd.key_file): never a brief
        self.people_paths: dict[str, list[str]] = {}     # each room with people's own files, by its name: the daemon's (room_gate)
        self.watch: Watch | None = None
        self.live: dict[str, dict[str, Any]] = {}      # id -> its ledger row, while its unit runs
        self.starting: dict[str, str] = {}   # room -> the id of its own walled worker starting, its row not yet written (start)
        self.shorts: dict[str, str] = {}     # a worker with no card whose start is under way -> its room (start)
        self.tasks: set[asyncio.Future[Any]] = set()
        # completion hooks (jobs.py): each gets (row, end) after the card settles; True means it
        # delivered the result itself, so the default relay does not run
        self.hooks: list[Callable[[dict[str, Any], dict[str, Any]], Awaitable[bool]]] = []
        # launch hooks (jobs.py): each reads a worker's row as its unit is about to start, on every road to it (_launch); words
        # back hold it there (held_back), the hook's own to tell; "" lets it start
        self.launches: list[Callable[[dict[str, Any]], Awaitable[str]]] = []
        # harness turns waiting for an idle room (relays, notes): in order, one at a time
        self.waiting: dict[str, list[Inbound]] = {}
        self.asked: dict[str, str] = {}                 # room -> the harness turn it is running now, each message of it
        self.filling = False                            # a start is putting the lines back (Jobs.reattach): none starts until each is whole
        self.walking = False                            # ... its three walks (reattach, Jobs.reattach, go_on_left) are not over: what one puts back last (front)
        self.tokens: dict[str, tuple[str, str]] = {}    # a people room's worker's id -> its memory token and its room (token_room)
        self.heard_by: dict[str, str] = {}              # and -> who its worker.json says it was started for (heard_in)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.began = time.time()                        # what a crash cut, which leaves no time, was cut before this (passed_by)

    def begin(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self._spawn(self._pumper())
        try:
            self.watch = Watch(loop, self._changed)
        except OSError as e:                             # no inotify: the minute backstop still completes them
            log.warning("workers: no file watch (%s); completion falls back to the reap pass", e)

    def token_room(self, value: str) -> str | None:
        """The room of the people room's worker whose own memory token `value` is (start; a re-attach reads it back), compared in
        constant time as every secret is: its /control calls read that room's memory alone (Yerkd.control). None for any other."""
        return next((room for token, room in list(self.tokens.values()) if value and token and hmac.compare_digest(token, value)), None)

    def heard_in(self, room: str) -> str:
        """Who a read by a people room's worker answers (Yerkd.control, the room its token opened): the audience its worker.json
        says it was started for, whatever the room answers now (D4); two of the room's with tokens started for different
        audiences, neither's: memory.NOBODY, which no line carries."""
        made = {self.heard_by.get(wid, "") for wid, (_, r) in list(self.tokens.items()) if r == room}
        return made.pop() or memory.NOBODY if len(made) == 1 else memory.NOBODY

    def answering(self, room: str) -> str:
        """Who `room` answers now: config.audience over the conf its Room reads (the daemon's room_confs entry, one dict)."""
        conf = getattr(self.rooms.get(room), "conf", None)
        return audience(room, conf if isinstance(conf, dict) else self.room_confs.get(room, {}))

    def briefed(self, room: str) -> str:
        """Who a worker of `room` is started for, kept in its worker.json (read-only to its unit): the audience the room's
        session was made for, the session that briefs a worker its tool starts, else who the room answers now."""
        spec = getattr(getattr(self.rooms.get(room), "rp", None), "spec", None)
        return str(getattr(spec, "audience", "") or "") or self.answering(room)

    def calling(self, room: str) -> str:
        """Who the session that calls `room`'s worker tool was made for: its live process's audience, read once at the call (an
        unstamped one, built by hand, read as the owner's, as the room reads it); with no process, who the room answers now."""
        spec = getattr(getattr(self.rooms.get(room), "rp", None), "spec", None)
        return self.answering(room) if spec is None else str(getattr(spec, "audience", "") or "") or OWNER_AUDIENCE

    def withheld(self, row: dict[str, Any], session: str = "") -> str:
        """Why a worker's report is kept from its room, "" when it is not: its room answers others than its worker.json says it
        did at the start (none said: told in a room that answers the owner alone). `session` (the room's tool): kept too from a
        session made for others than it was briefed for, the stricter of the two."""
        made = started_for(row)
        mine = made or OWNER_AUDIENCE
        return "" if mine == self.answering(str(row["room"])) and mine == (session or mine) else words.HELD_CHANGED if made else words.HELD_UNKNOWN

    def keep_token(self, row: dict[str, Any]) -> None:
        """A people room's worker's memory token back from its folder, where its start kept it (0600), at a re-attach, read
        through own_file: only for one its worker.json says was given Yerk tools, the one case where the start wrote it. Any other
        holds no token, whatever its folder holds."""
        spec = self.launcher._spec(d := Path(row["staging"]))
        if spec.get("people") and spec.get("yerk_tools") and (token := (own_file(d, MEMORY_TOKEN, most=256) or b"").decode(errors="replace").strip()):
            self.tokens[str(row["id"])], self.heard_by[str(row["id"])] = (token, str(row["room"])), str(spec.get("audience") or "")

    def _spawn(self, coro: Any) -> asyncio.Future[Any]:
        t = asyncio.ensure_future(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return t

    def _changed(self, d: Path, name: str) -> None:
        if (row := self.live.get(d.name)) is None:
            return
        if d != Path(row["staging"]):                    # its ground: its report and its tasks go to its record, whose own watch
            if name in (REPORT, TASKS) and d.name not in self.behind:   # shows them; any other name in there says nothing, an
                self.behind.add(d.name)                  # exit.json or a problems.jsonl the worker made least of all
                self._spawn(self._carry(row))
            return
        if name == TASKS:
            self._spawn(self._show(row))
        elif name == PROBLEMS and d.name not in self.due:   # one look waiting at most, whatever the worker's shell does
            self.due.add(d.name)
            self._spawn(self._problems(row))
        elif name == EXIT:
            self._spawn(self.complete(d.name))

    def _follow(self, row: dict[str, Any]) -> None:
        """The watch on a worker's record, and on its ground when it has one (_changed). A ground that is not there, its disk not
        mounted, is one log line: the worker is followed by its record, and every worker after it as ever."""
        if self.watch is None:
            return
        self.watch.add(d := Path(row["staging"]))
        try:
            if (at := ground(d)) != d:
                self.watch.add(at)
        except OSError as e:
            log.warning("worker %s: its folder on the workers' disk is not watched (%s); its files there are looked at each minute", row["id"], e)

    def _unfollow(self, row: dict[str, Any]) -> None:
        if self.watch:
            for p in dict.fromkeys((d := Path(row["staging"]), ground(d))):
                self.watch.drop(p)

    async def _carry(self, row: dict[str, Any]) -> None:
        """A worker's report and tasks from its ground to its record (carry), off the loop, one at a time for each worker; for one
        with no ground nothing is waited for. An error is one log line and never a card's, a pass's or an end's."""
        wid, d = str(row["id"]), Path(row["staging"])
        if ground(d) == d:
            return self.behind.discard(wid)
        async with self.carries.setdefault(wid, asyncio.Lock()):
            self.behind.discard(wid)                     # what changes from here on asks for the next one
            try:
                await asyncio.to_thread(carry, d)
            except Exception as e:
                self._once(f"carry {wid}", "worker %s: its report and its tasks were not copied from its ground (%s: %s)", wid, type(e).__name__, e)

    def hands_back(self, row: dict[str, Any], spec: dict[str, Any]) -> set[str] | None:
        """The names the one branch of a worker with a git of its own may go back under (owngit.take): its need's (needs.branches; None for a cold read, which
        hands back none), else the one its report's first line names."""
        from . import needs                                  # late, as in `reported`
        return needs.branches(self.state, need) if isinstance(need := spec.get("need"), dict) else reported(Path(row["report"]))

    async def _back(self, row: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
        """What a worker's own git hands back (owngit.take), off the loop, one take however many settle it at once, and before its end is written: a stop of
        yerkd in between leaves it to the next start. Never raises: ([a line for each branch that did not come], {repository: the head that came})."""
        wid, d = str(row["id"]), Path(row["staging"])
        if (spec := self.launcher._spec(d)).get("git") != "own" or (self.ledger.worker_get(wid) or {}).get("finished"):
            return [], {}
        if (f := self.backs.get(wid)) is None:
            lost = None if not (x := exit_of(d)) else [str(n) for n in got] if isinstance(got := x.get("git"), list) else []
            f = self.backs[wid] = asyncio.ensure_future(asyncio.to_thread(owngit.take, d, self.hands_back(row, spec), lost))
        try:
            return await asyncio.shield(f)
        except Exception as e:
            log.exception("worker %s: what its git hands back could not be taken", wid)
            return [words.GIT_REFUSED.format(repo="its repository", why=f"an error ({type(e).__name__})")], {}

    async def _card(self, row: dict[str, Any]) -> None:
        """A running worker's card shown again, what its ground took since in its record first; not one that ended meanwhile."""
        await self._carry(row)
        if str(row["id"]) in self.live:                  # else its last card stands: it ended here, or while the one before was shown
            await self._show(row)

    async def _problems(self, row: dict[str, Any]) -> None:
        """A look at a running worker's problems, as its folder's watch asks for one: file_problems, which waits for nothing."""
        self.due.discard(str(row["id"]))
        if str(row["id"]) in self.live:                  # one that ended since was read at its end
            self.file_problems(row)

    def file_problems(self, row: dict[str, Any]) -> None:
        """The problems this worker filed since the last look, each a ledger row, said in the machine room by tell_problems.
        PROBLEMS is the worker's own file, so it is read through own_file and its words masked again here (filed), the first
        PROBLEM_LINES alone; one begun again is read from its first line, what is filed already passed over."""
        wid, d, now = str(row["id"]), Path(row["staging"]), time.time()
        self.unread.pop(wid, None)
        try:
            mine, was = self.ledger.problems(worker=wid), self.seen.get(wid, b"")
            text = own_file(d, PROBLEMS, most=PROBLEM_BYTES) or b""
            lines, last = text.split(b"\n"), was.count(b"\n") + (was != b"") if wid in self.seen else self.ledger.problem_last(wid)
            # a worker of a room with people, or started for others than the owner, keeps its words in its folder: its row has none
            kept = bool(self.launcher._spec(d).get("people")) or started_for(row) != OWNER_AUDIENCE
            if again := not text.startswith(was) or len(lines) - (not lines[-1]) < last:
                log.info("worker %s: its problems file was begun again; read from its first line", wid)
            if len(text) == PROBLEM_BYTES:
                self._once(f"past {wid}", "worker %s: its problems file is past %d KB; what is after that is not read", wid, PROBLEM_BYTES >> 10)
            have, known, new, read = len(mine), {(r["kind"], r["what"]) for r in mine}, 0, 0 if again else last
            try:
                for n, x in enumerate(lines[read:], read + 1):
                    if x.strip() and have >= PROBLEM_LINES:          # before any mask: ten are filed
                        self._once(f"problems {wid}", "worker %s: more than %d problems filed; the rest stay in its folder", wid, PROBLEM_LINES)
                        break
                    got = filed(x.decode(errors="replace"), float(row["started"] or 0), now) if x.strip() else None
                    if got is None and n == len(lines):              # the file's end, or half a line: read again once it is whole
                        break
                    if got is not None and kept and got[1] not in words.SCRATCH_ROOTS:
                        got = (got[0], "", got[2])
                    if got is not None and not (again and got[:2] in known):
                        self.ledger.problem_add(wid, str(row["room"]), got[0], got[1], n, got[2])
                        have, new = have + 1, new + 1
                        log.info("worker %s: a problem filed (%s)", wid, got[0])
                    read = n
            finally:                                                 # an error's too: what is filed is not filed again
                if wid in self.live:
                    self.seen[wid] = b"\n".join(lines[:read])
            if new or any(r["post"] is None for r in mine):
                self.tell_problems()
        except Exception as e:
            self.unread[wid] = row  # never the worker's end: the file is read again by the minute's pass (reconcile)
            self._once(f"unread {wid}", "worker %s: its problems could not all be read (%s)", wid, type(e).__name__)

    def _once(self, what: str, line: str, *args: Any) -> None:
        """A warning said once a daemon run."""
        if what not in self.told:
            self.told.add(what)
            log.warning(line, *args)

    def tell_problems(self) -> None:
        """The problems not told yet, told: one task for the whole daemon, asked to go round (again, when it runs) by a look at a
        worker with one, its last at its end too, by a start and by the minute's pass. None of them waits for it, and nothing of it
        reaches one."""
        self.untold = True
        if self.problem is not None and (self.teller is None or self.teller.done()):
            self.teller = self._spawn(self._tell_problems())

    async def _tell_problems(self) -> None:
        """Every row whose `post` is NULL, PROBLEM_DAY old at most, oldest first, one post or edit at a time, so the same problem from two workers
        at once is one post, counted. A post has PROBLEM_WAIT and a task of its own: one that takes longer is tried at the next round, one the room
        refuses not before PROBLEM_AGAIN, each under its row's own key (Yerkd.worker_problem), so asked again it is the same post."""
        while self.untold:
            self.untold = False
            try:
                behind: set[int] = set()
                for r in self.ledger.problems_untold(time.time() - PROBLEM_DAY):
                    if r["first"] not in behind and not await self._tell_problem(r):
                        behind.add(r["first"])
            except Exception as e:
                log.warning("workers: the problems not told yet could not be read (%s); the next pass tries again", type(e).__name__)

    async def _tell_problem(self, r: dict[str, Any]) -> bool:
        """One problem told, its row saying where; False when it is not yet."""
        if self.problem is None or self.later.get(r["id"], 0.0) > time.monotonic():
            return False
        post: asyncio.Future[str] = asyncio.ensure_future(self.problem(self.ledger.problem_same(r["id"])))
        post.add_done_callback(lambda t: t.cancelled() or t.exception())       # one cut short that ends in an error later: nobody's
        try:
            await asyncio.wait({post}, timeout=PROBLEM_WAIT)
            if not post.done():
                log.warning("worker %s: its problem %d was not told in %g s; tried again within a minute", r["worker"], r["id"], PROBLEM_WAIT)
            elif post.cancelled() or (e := post.exception()) is not None:
                self.later[r["id"]] = time.monotonic() + PROBLEM_AGAIN
                self._once(f"refused {r['id']}", "worker %s: its problem %d could not be told (%s); tried again every %d min for a day",
                           r["worker"], r["id"], "cancelled" if post.cancelled() else type(e).__name__, PROBLEM_AGAIN // 60)
            else:
                self.ledger.problem_told(r["id"], post.result())
                self.later.pop(r["id"], None)
                return True
        finally:
            post.cancel()
        return False

    async def _show(self, row: dict[str, Any], end: dict[str, Any] | None = None) -> None:
        if (ch := self.channels.get(row["room"])) is None or uncarded(row):   # one with no card: nothing posted, whatever its state
            return
        kept = bool(self.withheld(row))                     # its room answers others now: no row of its, no line of its report
        text = card_text({**row, "line": self.place(row)}, [] if kept else tasks_of(Path(row["tasks"])), {**end, "result": ""} if kept and end else end,
                         accounts=len(self.accounts), privacy=str(self.room_confs.get(row["room"], {}).get("privacy", "owner")))
        key = f"worker:{row['id']}"
        said = CardText.of(text, lambda: not self.withheld(row))   # who it was started for, who its room answers: made on the
        try:                                                      # loop right before each post and edit (worker_card)
            mid = await (ch.worker_card(row["room"], key, said, row.get("card")) if end is None
                         else ch.worker_settle(row["room"], key, said, f"settled: {end['exit']}", row.get("card")))
        except Exception:                                # a card that fails never stops the worker
            log.exception("worker %s: card update failed", row["id"])
            return
        if mid and mid != row.get("card"):
            row["card"] = mid
            with self.ledger.went(str(row["room"]), "card", []):    # up: its row never stops the start or the telling that goes on after it
                self.ledger.worker_set(row["id"], card=mid)

    # the tool and the command line
    async def handle(self, caller: str, req: dict[str, Any], people: bool = False, hand: bool = False) -> dict[str, Any]:
        """A `worker` call. `people`: the caller is a room with people behind its own wall (Yerkd.people, never the request's), which
        starts for itself only, one at a time, on the install's own account order and its own model, and lists, reads and stops its own
        alone. `hand`: the command line's start, its worker.json marked so, which a limit death never moves (Yerkd.worker_limit)."""
        action, wid = str(req.get("action", "")), str(req.get("id", ""))
        if people and action in ("stop", "report", "wait", "trash") and (self.ledger.worker_get(wid) or {}).get("room") != caller:
            return {"ok": False, "error": f"no worker {wid!r}"}  # another room's is answered as an id that is no worker's
        if people and action == "start":
            running = next((r["id"] for r in self.ledger.workers(running=True) if r["room"] == caller), None) or self.starting.get(caller)
            if (line := words.WORKER_HERE_ACCOUNT if req.get("account") else words.WORKER_HERE_MODEL if req.get("model") else
                    words.WORKER_HERE_BRIEF if req.get("brief_file") else words.WORKER_HERE_ONE.format(id=running) if running else ""):
                return {"ok": False, "line": line}
            return await self.start(caller, str(req.get("brief") or ""), cap_minutes=float(req.get("cap_minutes") or 0),
                                    tasks=list(req.get("tasks") or []), effort=str(req.get("effort") or ""),
                                    addons=[str(a) for a in req.get("addons") or []], people=True, card=req.get("card") is not False)
        if action == "start":
            room = str(req.get("room") or caller) or (next(iter(self.rooms)) if len(self.rooms) == 1 else "")
            return await self.start(room, str(req.get("brief") or ""),
                                    str(req.get("brief_file") or ""), str(req.get("account") or ""),
                                    str(req.get("model") or ""), float(req.get("cap_minutes") or 0),
                                    list(req.get("tasks") or []), effort=str(req.get("effort") or ""),
                                    addons=[str(a) for a in req.get("addons") or []], now=req.get("now") is True,
                                    stay=req.get("stay") is True, more={"hand": True} if hand else None,
                                    card=req.get("card") is not False)
        if action == "stop":
            return await self.stop(str(req.get("id", "")))
        if action == "wait":
            return await self.wait(caller, wid)
        if action == "list":                             # its own room's session reads no line of a report withheld from it
            session = self.calling(caller)               # or briefed for others than that session was made for (read once)
            return {"ok": True, "workers": [{**r, "result": ""} if r["room"] == caller and self.withheld(r, session) else r
                                            for r in listing(self.ledger, room=caller if people else "")]}
        if action == "report":                           # its git reads off the loop
            if (row := self.ledger.worker_get(wid)) and row["room"] == caller and self.withheld(row, self.calling(caller)):
                return {"ok": False, "line": words.WORKER_HELD.format(id=wid)}
            return await asyncio.to_thread(report, self.ledger, wid)
        if action == "trash":
            return await self.trash(caller, wid, [str(p) for p in req.get("paths") or []])
        return {"ok": False, "error": f"no action {action!r}; actions: start, list, stop, report, wait, trash"}

    async def trash(self, caller: str, wid: str, paths: list[str]) -> dict[str, Any]:
        """`worker` trash: parts of the kept folders of worker `wid` into the trash (trash_kept), off the loop, for the room that started
        it alone (the command line's, no room's, any) and once it has ended; the answer's line says where they wait and how long, those that
        went from the record apart from those that stood on the workers' disk alone (`alone`), whose only trash the sweep empties far sooner."""
        from .retention import keep                      # late: retention reads this module
        if (row := self.ledger.worker_get(wid)) is None or not row["staging"]:
            return {"ok": False, "error": f"no worker {wid!r}"}
        if caller and row["room"] != caller:
            return {"ok": False, "line": words.KEPT_OWN.format(id=wid)}
        if caller and self.withheld(row, self.calling(caller)):     # as its report is: nothing of it is named here
            return {"ok": False, "line": words.WORKER_HELD.format(id=wid)}
        if not row["finished"]:
            return {"ok": False, "line": words.KEPT_RUNNING.format(id=wid)}
        if not paths:
            return {"ok": False, "line": words.KEPT_NO_PATHS}
        conf = Path(self.private) / "yerkd.toml" if self.private else None
        try:                                             # before anything moves: the line says how long each trash keeps it, by the sweep's own days
            days = keep(load_toml(conf) if conf and conf.is_file() else {})
        except Unread as e:
            return {"ok": False, "error": f"nothing was moved: {e}"}
        out = await asyncio.to_thread(trash_kept, Path(row["staging"]), self.state, paths, self.clock())
        (mine, lone), both, n = out.pop("moved"), out.pop("ground"), len(out.get("alone", []))
        log.info("worker %s: %d of %d part(s) of its kept folders to the trash, %s, %d from its ground alone", wid, len(out["trashed"]), len(paths), out["size"], n)
        span = {k: f"{days[k]:g} day" + "s" * (days[k] != 1) for k in ("trash", "built")}
        when = words.KEPT_WHEN.format(built=span["built"])
        said = [words.KEPT_TRASHED.format(n=len(out["trashed"]) - n, size=words.size(mine), days=span["trash"]) + (words.KEPT_GROUND + when) * both]
        said = said * (len(out["trashed"]) > n) + [words.KEPT_ALONE.format(n=n, size=words.size(lone)) + when] * bool(n)
        return {**out, "line": "; ".join(said) or words.KEPT_NONE}

    async def wait(self, caller: str, wid: str) -> dict[str, Any]:
        """`worker` wait: the answer once worker `wid` has ended, as the ledger says, or after WAIT seconds. Ended: what `report`
        gives, withheld as `report` withholds, and its last message (`said`). Still going: its state and one line saying how far
        it is and to wait again. This is how a worker with no card (uncarded) hands its result to its room."""
        if (row := self.ledger.worker_get(wid)) is None:
            return {"ok": False, "error": f"no worker {wid!r}"}
        until = time.monotonic() + WAIT
        while not row["finished"] and time.monotonic() < until:
            await asyncio.sleep(WAIT_STEP)
            row = self.ledger.worker_get(wid) or row
        if not row["finished"]:
            live = self.live.get(wid) or row
            so_far = ((words.WAITING_PC if live.get("held") else words.WAITING_ACCOUNT) if live.get("waiting")
                      else words.of_cap(time.time() - float(row["started"]), float(row["cap"])))
            return {"ok": True, "id": wid, "state": "waiting" if live.get("waiting") else "running",
                    "line": words.WORKER_WAIT_ON.format(id=wid, so_far=so_far)}
        if row["room"] == caller and self.withheld(row, self.calling(caller)):
            return {"ok": False, "line": words.WORKER_HELD.format(id=wid)}
        out = await asyncio.to_thread(report, self.ledger, wid)
        return {**out, "said": (await asyncio.to_thread(lambda: shown(last_message(Path(row["staging"])))))[:6000]} if out.get("ok") else out

    # the machine's hold ([workers] hold, else [needs] hold): a worker's start waits in line while it holds
    def refused(self) -> str:
        """Why the hold file's path is not used (hold.usable against the daemon's state and private folders and its hidden
        paths, as the pipeline's own), else ""."""
        return hold.usable(self.conf.hold, (self.state, self.private), self.hidden)

    async def held(self) -> bool:
        """The machine is held for a worker's start: hold.held on [workers] hold, else [needs] hold, [needs] hold_minutes old
        at most. An empty path holds nothing; so does a refused one, said once a daemon run in the machine room."""
        if not self.conf.hold.strip():
            return False
        if (why := self.refused()):
            line = words.WORKER_HOLD_REFUSED.format(key=self.conf.hold_key, path=hold.named(self.conf.hold), why=why)
            if line not in self.told:
                self.told.add(line)
                log.warning("workers: %s", line)
                if self.say is not None:
                    try:
                        await self.say(line)
                    except Exception:                    # a line that fails never stops a start
                        log.exception("workers: the hold's refusal could not be said")
            return False
        return hold.held(self.conf.hold, self.conf.hold_minutes, self.clock())

    def room_gate(self, room: str) -> dict[str, Any]:
        """A worker's gate (its spec's): the daemon's, with the approval rules of the room it starts for (gates.room_external), so a worker
        started from a room with people keeps every rule. With it go the other rooms' own files (people_paths), which it may not write; none
        for a people room's own worker, whose list would name every other such room, nor for one whose unit hides the home."""
        conf = self.room_confs.get(room, {})
        theirs = self.people_paths if str(conf.get("privacy", "owner")) == "owner" else {}
        return {**self.gate, "external": room_external(self.gate.get("external") or dict(EXTERNAL), conf), "people_paths": theirs}

    def _account(self, name: str, model: str = "") -> Account | None:
        if (want := name or self.conf.account):
            return next((a for a in self.accounts if a.name == want), None)
        return pick(self.accounts, self.cooldowns, model=model) if self.accounts else None

    def accounts_for(self, room: str, model: str = "", people: bool = False) -> list[Account]:
        """The accounts a start for `room` naming none may run on, in the order _account tries them, read before the start (a job's
        line, Jobs.under_line): [workers] account alone, else each one not resting for the model the start runs on (start's own:
        a room with people's live one, else `model`, [workers] model, the room's live one), else the last, as pick gives it."""
        if self.conf.account:
            return [a for a in self.accounts if a.name == self.conf.account]
        live = room_settings(self.room_confs.get(room, {}), self.state, room, self.models)["model"][0]
        model = live if people else model or self.conf.model or live
        return [a for a in self.accounts if self.cooldowns.until(a.name, None, model) is None] or self.accounts[-1:]

    async def start(self, room: str, brief: str = "", brief_file: str = "", account: str = "", model: str = "",
                    cap_minutes: float = 0.0, tasks: list[str] | None = None, job: str = "",
                    more: dict[str, Any] | None = None, effort: str = "", addons: list[str] | None = None,
                    now: bool = False, people: bool = False, made: Callable[[str], Any] | None = None,
                    stay: bool = False, card: bool = True) -> dict[str, Any]:
        """A worker started for `room`, or why not; what each word asks, _start says. `card` False: a short worker of which nothing is posted,
        SHORT_MOST of a room's at once."""
        wid = uuid.uuid4().hex[:6]
        while self.ledger.worker_get(wid) or wid in self.shorts:
            wid = uuid.uuid4().hex[:6]
        if not card:                                            # counted and claimed in one step, before any wait: several started at
            run = {i for i, r in self.live.items() if r["room"] == room and uncarded(r)}      # once never pass the four together
            if len(run | {i for i, r in self.shorts.items() if r == room}) >= SHORT_MOST:     # by its id, so one is counted once
                return {"ok": False, "line": words.WORKER_NO_CARD_NOT_NOW}
            self.shorts[wid] = room
        try:
            return await self._start(wid, room, brief, brief_file, account, model, cap_minutes, tasks, job, more, effort, addons, now, people,
                                     made, stay, card)
        finally:                                                # every end of the start lets the claim go
            self.shorts.pop(wid, None)

    async def _start(self, wid: str, room: str, brief: str, brief_file: str, account: str, model: str, cap_minutes: float, tasks: list[str] | None,
                     job: str, more: dict[str, Any] | None, effort: str, addons: list[str] | None, now: bool, people: bool,
                     made: Callable[[str], Any] | None, stay: bool, card: bool) -> dict[str, Any]:
        """`start`'s steps for worker `wid`. `more`: keys the daemon's own callers add to worker.json. `made`: told its id once its row is in
        the ledger. `now`: it never waits, past the hold and past its account's line (room_for). `stay`: never moved to another account.
        `card` False: SHORT_CAP minutes at most, never in line, its result read with `wait`. `addons`: the room's own add-on tools it gets
        (room_addons), beside the room's worker_addons. `people`: a room with people started it (handle), on its own model and tools, its
        unit hidden. With [workers] scratch it stands on that disk, its ground, beside its record `d`; on the root when that disk is barred.
        One whose launch a hook held answers `held`, never an error."""
        if room not in self.rooms:
            return {"ok": False, "error": f"no room {room!r}; rooms: {', '.join(self.rooms)}"}
        if brief_file and self.key_file(Path(brief_file)):      # read here, by the daemon, and copied where the room reads
            return {"ok": False, "error": words.WORKER_BRIEF_KEY}
        if brief_file and not brief:
            try:
                brief = Path(brief_file).expanduser().read_text()
            except OSError as e:
                return {"ok": False, "error": f"cannot read the brief file: {e}"}
        if not brief.strip():
            return {"ok": False, "error": "a worker needs a brief: give `brief` (text) or `brief_file` (a path)"}
        if not card and people and await self.held():
            return {"ok": False, "line": words.WORKER_NO_CARD_NOT_NOW}
        live = room_settings(self.room_confs.get(room, {}), self.state, room, self.models)  # the room's live model and level
        model = live["model"][0] if people else model or self.conf.model or live["model"][0]
        if (effort := (effort or self.conf.effort or live["effort"][0]).strip().lower()) and effort not in EFFORTS:
            return {"ok": False, "error": f"no effort level {effort!r}; levels: {', '.join(EFFORTS)}"}
        if (acct := self._account(account, model)) is None:
            return {"ok": False, "error": f"no account {account or self.conf.account!r}; accounts: "
                                          f"{', '.join(a.name for a in self.accounts)}"}
        conf, private, state = self.room_confs.get(room, {}), Path(self.private).resolve(), self.state.resolve()
        gate = self.room_gate(room)                         # its room's own approval rules, wherever the start came from
        layer = layer_dir(private, conf)                    # a people room's worker reads it: it holds nothing else of the owner's
        if people and (not self.private or any(h.is_relative_to(layer) for h in (private, state))
                       or any(layer.is_relative_to(h) for h in (private / "secrets", state))):
            return {"ok": False, "error": f"room {room} has no layer of its own, and a worker from a room with people reads that alone"}
        if people:                                          # its room's form browser folder before anything of its: its unit hides it
            try:                                            # (a tmpfs over it), the room's wall's denies land on it
                room_browser((browser := self.state / "rooms" / room / "work" / "browser").parent)
            except OSError as e:                            # what it could not make: no start, below
                log.warning("worker of room %s: its room's browser folder could not be made: %s", room, e)
            if not os.path.isdir(browser) or os.path.islink(browser):     # no real folder there: no worker, in words
                return {"ok": False, "line": words.WORKER_HERE_BROWSER}
        if people:                                          # its spec's from the start: its unit, its gate and its fence read them
            more = {**(more or {}), "people": True, "layer": str(layer), "token_file": own_token(acct), "gate": gate}
        disk = self.conf.scratch                            # [workers] scratch, and why this one may not stand there: it is then as on
        off = barred(disk) if disk else ""                  # an install without it, and that is said
        d = self.conf.root / wid
        stand = disk / wid if disk and not off else d       # its ground: where it stands and writes; `d` is its record
        aside, work = stand / "work" if people else stand, self.state / "rooms" / room / "work"   # its add-ons' own folder (named its room); its room's work folder
        given = served(with_defaults(conf, ({}, []), wid, aside, room)) if people else room_addons(conf, addons, wid, stand) if addons else ({}, [])
        if isinstance(given, str):
            return {"ok": False, "error": given}
        if people and (bad := picked(conf, addons or [], given, wid, aside)):
            return {"ok": False, "line": words.WORKER_HERE_ADDON.format(addons=", ".join(given[1]) or "none", name=bad)}
        given, rows = given if people else with_defaults(conf, given, wid, stand), "".join(f"- [ ] {t}\n" for t in tasks or [])
        d.mkdir(mode=0o700, parents=True)
        if stand != d:                                      # made whole with its brief and tasks, or this one stands on the root too
            try:
                stand.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                stand.mkdir(mode=0o700)
                (stand / "BRIEF.md").write_text(brief)
                if tasks:
                    (stand / TASKS).write_text(rows)
                if people and given[1]:
                    aside.mkdir(mode=0o700)
                (d / "ground").symlink_to(stand)            # for a person who opens the record; no code reads it
            except OSError as e:
                log.warning("worker %s: its folder on the workers' disk could not be made (%s)", wid, e)
                stand, off = d, words.SCRATCH_SHUT
                aside = d / "work" if people else d
                for t in given[0].values():                 # its add-ons work where it does (room_addons)
                    t["env"]["YERK_WORK_DIR"] = str(aside)
        if off:                                             # said as a problem of its own (file_problems), before its server can add one
            (d / PROBLEMS).write_text(json.dumps({"at": int(time.time()), "kind": "other", "what": words.SCRATCH_ROOT.format(why=off)}) + "\n")
        own: dict[str, Any] = {"ground": str(stand)} if stand != d else {}   # in its spec and its start's answer
        most = min(SHORT_CAP, PEOPLE_CAP) if not card else PEOPLE_CAP if people else 0.0     # minutes at most; 0: what is asked
        cap = (min(cap_minutes if cap_minutes > 0 else most, most) if most else cap_minutes or self.conf.cap_minutes) * 60
        report, tasks_md = d / REPORT, d / TASKS
        only = self.room_confs.get(room, {}).get("yerk_tools")      # a room whose block names its tools: its workers read with those of them alone
        bind, yerk = str((more or {}).get("bind") or ""), [t for t in WORKER_TOOLS if t in self.conf.yerk_tools   # one list: words, worker.json, server
                                                           and (only is None or t in only or f"mcp__yerk__{t}" in only)]
        hide = self.launcher.hides({**(more or {}), "room": room})            # [workers] home: as the unit will read it
        fenced = not hide and await asyncio.to_thread(scope.walled)
        if (unseen := self.launcher.unseen(room, bind, own_token(acct), named(brief), {**(more or {}), "yerk_tools": yerk, **own}, d)):   # told,
            log.info("worker %s: its brief names %d path(s) its unit hides", wid, len(unseen))   # never refused: a brief may quote what it never reads
        (d / "BRIEF.md").write_text(brief)
        if tasks:
            tasks_md.write_text(rows)
        prompt = d / "PROMPT.md"
        prompt.write_text(
            f"You are a Yerk AI worker: a headless Claude Code run with one brief, started from room {room}.\n"
            f"- Your folder is {stand}. Write your files there unless the brief names another place.\n"
            + (CLOSED.format(private=private, code=PACKAGE.parent, but="".join(f", but for {w}" for w in (more or {}).get("writes") or []))
               + CLOSED_GIT * (not hide) + "\n" if self.private and not people else "") +
            f"- Keep {stand / TASKS} as your checklist: one \"- [ ] step\" line per step, ticked \"- [x]\" the moment "
            "it is done." + (" The room's card shows these lines as you tick them.\n" if card else "\n")
            + f"- Write your report to {stand / REPORT}. Its first line is the one-line result"
            + ("; the card shows it.\n" if card else ": you have no card in the room's chat, and the room reads the report when you end.\n")
            + (ON_DISK.format(report=report) if own else "")
            + "- Your last message is the deliverable: end with it, no tool call after it.\n"
            "- You have no room session and no subagents. Of Yerk AI's tools you have mcp__yerk__problem, for a brief or a machine that looks broken, "
            + (f"and {' and '.join(f'mcp__yerk__{t}' for t in yerk)} and no other: {'they read' if yerk[1:] else 'it reads'} the memory of the "
               "room that started you, as the room does. Where the brief depends on what the owner or the room said, decided or keeps on "
               "file, look there first. " if yerk else "and no other. ")
            + f"Your cap is {cap / 60:g} minutes; past it the run is stopped, and a `[clock]` line beside a tool's result says how many have gone.\n"
            + (f"- You have the room's own {', '.join(given[1])} too. A step that needs the owner's word (`confirmed`) is "
               "refused, since nobody is here to give it: leave that step ready, and say in your report what waits for "
               "the word, for the room to do once the owner says it.\n" if given[1] else "")
            + "- Your tool calls pass Yerk AI's gates: a plain delete in your folder goes to the trash; a delete "
            "elsewhere or after a cd, an external action (a post, a login, money, a message out) and a change to "
            "Yerk AI's own config are refused. Put what you could not do in your report.\n"
            + ((GIT_SHARED if self.launcher.git == "shared" else GIT_WALL) + TAR_WALL if hide and not people else SIGNAL_WALL * fenced)
            + (f"- Not there for you, since your unit hides them: {', '.join(unseen)}. The brief names them; name them in your "
               "report's first lines, with what you did without them.\n" if unseen else "")
            + (f"- A file meant for the room goes in its work folder, {work}: the one place the room can read it, and your shell writes there. "
               "Before you end, copy there what the room needs from your folder, your browser's files too: the room never reads yours.\n" if people else "")
            + "\n"
            f"The brief (also in {d / 'BRIEF.md'}):\n\n{brief.strip()}\n")
        sid = str(uuid.uuid4())
        spec = {"id": wid, "room": room, "account": acct.name, "model": model, "effort": effort, "session_id": sid,
                "claude": shutil.which(claude_bin()) or claude_bin(),
                "tools": [t for t in conf.get("tools") or [] if t in TOOLS] if people else self.conf.tools,
                "permission_mode": self.conf.permission_mode, "prompt": str(prompt), "report": str(report),
                "tasks": str(tasks_md), **own, "cap": cap, "gate": {**walled_trash(gate, d), "people_paths": {}} if hide else gate, "audience": self.briefed(room),
                "asked": {"account": account, "tasks": list(tasks or []), "addons": list(addons or []), "now": now,
                          **({"stay": True} if stay else {})},   # its caller's own (Yerkd.worker_limit)
                "settings": str(gate_settings(d, clamped_window(self.conf.compact_window) if self.conf.compact_window is not None
                                              else self.window(room) if self.window else 0, walled_shell(conf, own_token(acct), work) if people else None))}
        spec.update({k: v for k, v in (more or {}).items() if k not in spec})
        if not card:                                         # the start's own, over any key of `more`: read by uncarded
            spec["card"] = False
        if yerk:
            spec["yerk_tools"] = yerk
        if given[1]:
            spec["addon_tools"] = given[1]
        if people and yerk:                                  # its memory server's own token, for its room alone (token_room)
            self.tokens[wid], self.heard_by[wid] = (write_private(d / MEMORY_TOKEN, secrets.token_hex(16)).read_text(), room), str(spec["audience"])
        if people and given[1]:                             # its add-ons' tables outside its unit, a bridge to each in it
            write_private(d / ADDONS, json.dumps({"servers": given[0]}, indent=1))
            aside.mkdir(mode=0o700, exist_ok=True)
            spec["addons_unit"] = f"{UNIT}{wid}{ADDONS_UNIT}"
        spec["mcp_config"] = str(mcp_config(self.state, room, yerk, d / "mcp.json", {n: bridge(d, n) for n in given[0]} if people else given[0],
                                            str(d / MEMORY_TOKEN) if wid in self.tokens else "", folder=str(d)))
        write_private(d / "worker.json", json.dumps(spec, indent=1))
        if people:                                          # one at a time: its room's own worker starting from here, read
            self.starting[room] = wid                       # with the ledger (handle, Jobs.fire) before any await; its row
        try:                                                # is written with no await after the waits below
            on = await self.held()                          # the machine is held: this one waits for room on the PC
            if not on and self.in_line(acct.name):          # the hold ended and the loop has not looked yet: those in
                await self.next_in_line()                   # line before it go first, in their order
        finally:
            if people:
                self.starting.pop(room, None)
        now = now or not card                               # one with no card: its turn waits for it, so no line does
        held, at = on and not now, round(time.time(), 3)    # `now`: past the hold, and past its account's line (room_for)
        need = bool((more or {}).get("need"))             # a need's worker: counted apart from [workers] per_account (busy)
        row: dict[str, Any] = {"id": wid, "room": room, "account": acct.name, "unit": f"{UNIT}{wid}", "model": model,
               "session_id": sid, "brief": brief_file or str(d / "BRIEF.md"), "staging": str(d),
               "report": str(report), "tasks": str(tasks_md), "cap": cap, "started": at,
               "job": job or None}
        full = not held and self.busy(acct.name, need) >= self.limit(need)   # its account full for its kind: another with room
        if full and not need and (to := self.room_for(row, acct, now, stay, card)) is not None:  # takes it, and given `now` one always
            acct, full = to, False                          # does; a need's worker the pipeline places (Pipeline.pick), as before
        if held or full:                                    # held, or its account full for its kind: this one waits, one line,
            last = max((float(r.get("queued") or 0) for r in self.live.values() if r.get("waiting")), default=0.0)
            row.update(queued=max(at, round(last + 0.001, 3)), waiting=1)   # strictly after the last: two in one ms keep their order
        if now:                                             # "now" on its card once it starts while held, else "ask"
            row["past"] = "now" if on and not row.get("waiting") else "ask"
        self.ledger.worker_add(**row)
        if made:
            made(wid)
        row["card"], row["held"] = None, held               # `held`: its card says it waits for the PC (never in the ledger)
        self.live[wid] = row
        self._follow(row)
        if off:
            self._spawn(self._problems(row))                # why it works on the root, told now and not at its end
        out = {"ok": True, "id": wid, "unit": row["unit"], "room": room, "account": acct.name, "model": model, "effort": effort,
               "staging": str(d), **own, "report": str(report), "tasks": str(tasks_md), "cap_minutes": cap / 60,
               **({"addons": given[1]} if given[1] else {}), **({} if card else {"next": words.WORKER_NO_CARD}),
               **({"moved": row["moved"]} if row.get("moved") and not people else {}),   # where it went and why; a room with people: no account named
               **({"unseen": unseen, "unseen_note": words.WORKER_UNSEEN.format(
                   paths=words.few(unseen), work=self.state / "rooms" / (bind or room) / "work")}
                  if unseen else {})}
        if row.get("waiting"):
            row["line"] = len(self.in_line(acct.name))
            await self._show(row)
            log.info("worker %s: waiting for %s (%s in line for account %s)", wid, "room on the PC" if held else "its account",
                     words.nth(row["line"]), acct.name)
            self._spawn(self.sweep_early())
            return {**out, "waiting": words.WAITING_PC if held else words.WAITING_ACCOUNT, "line": self.place(row), "card": row["card"]}
        await self._show(row)
        if (why := await self._launch(row)):                # `stopped`: by a person's stop, which is no refusal
            stop = {"stopped": True} if (self.ledger.worker_get(wid) or {}).get("exit") == "stopped" else {}
            return {"ok": False, "id": wid, **({"held": why} if row.get("unlaunched") else {"error": words.WORKER_NO_UNIT.format(why=why), **stop})}
        self._spawn(self.sweep_early())
        return {**out, "card": row["card"]}

    async def sweep_early(self) -> None:
        """The workers' disk looked at once a worker is launched or in line: under retention.EARLY of it free, the install's own
        sweep starts now and not at night, once in SWEEP_AGAIN seconds at most. Its unit is a oneshot, so a start of one that runs
        is no second sweep. No start waits for this, and whatever it meets is one log line."""
        if (disk := self.conf.scratch) is None:
            return
        from .retention import EARLY as part             # late: retention reads this module, whose own EARLY is a limit death's
        try:
            if not low(await asyncio.to_thread(space, disk), part) or time.monotonic() < self.swept + SWEEP_AGAIN:
                return
            self.swept = time.monotonic()                # before it is asked, with no await between: of two starts at once one asks
            await asyncio.to_thread(systemctl, "start", "--no-block", SWEEP, check=f"start {SWEEP}")
            log.info("workers: under %d%% of the workers' disk is free; its sweep is started now", round(100 * part))
        except Exception as e:
            log.warning("workers: under %d%% of the workers' disk is free, and its sweep could not be started (%s: %s)",
                        round(100 * part), type(e).__name__, e)

    def busy(self, account: str, need: bool = False) -> int:
        """The workers running on `account` of one kind: a need's (`need`, Pipeline.pick bounds those) apart from the rest
        ([workers] per_account), so a job's worker never waits behind a need's, nor a need's behind a job's."""
        return sum(1 for r in self.live.values() if r["account"] == account and not r.get("waiting") and self.needy(r) == need)

    def limit(self, need: bool) -> int:
        """Workers of one kind at once on one account: [workers] per_account, a need's apart (`most`, else per_account too)."""
        return (self.most() if need and self.most else 0) or self.conf.per_account

    def room_for(self, row: dict[str, Any], own: Account, now: bool = False, stay: bool = False, card: bool = True) -> Account | None:
        """Where a start whose own account `own` is full goes: the first other account with room for it (free), the row moved
        there (move); with none, given `now`, the one with the fewest running, past the line (`own` when it must `stay` or none
        fits); else None: it waits in its own account's line."""
        if not stay and (to := self.free(row)) is not None:
            self.move(row, to, words.WORKER_MOVED)
            return to
        if now:
            why = words.WORKER_PAST_JOB if row.get("job") else words.WORKER_PAST_LINE if card else words.WORKER_PAST_SHORT
            self.move(row, to := own if stay else self.fewest(row) or own, why)
            return to
        return None

    def free(self, row: dict[str, Any]) -> Account | None:
        """The first other account in accounts.toml's order a worker of no need whose own is full may start on: full for none
        of its kind (busy, limit: a need's workers counted apart) and under (under); None for none."""
        return next((a for a in self.accounts if a.name != row["account"] and self.busy(a.name) < self.limit(False)
                     and self.under(a, row)), None)

    def under(self, a: Account, row: dict[str, Any]) -> bool:
        """Account `a` may take a worker moved off its own: not resting for its model (the rest accounts_for reads) and its
        week read under WEEK_CEILING by the reader a job's line reads (`week`, Jobs.week); no reader, no reading: no."""
        if self.cooldowns.until(a.name, None, str(row["model"])) is not None or self.week is None:
            return False
        return (wk := self.week(a, time.time())) is not None and float(wk["pct"]) < WEEK_CEILING

    def fewest(self, row: dict[str, Any]) -> Account | None:
        """Given `now` with no account free: the one under (under) with the fewest workers running, the first in accounts.toml's
        order of those; None for none."""
        return min((a for a in self.accounts if self.under(a, row)), default=None, key=lambda a: (
            sum(1 for r in self.live.values() if r["account"] == a.name and not r.get("waiting")), self.accounts.index(a)))

    def move(self, row: dict[str, Any], to: Account, line: str) -> None:
        """A worker not launched yet, its own account full for its kind, set to start on `to` (start, next_in_line): its row
        and its spec (worker.json; a people room's token file and its shell's deny of it, as start writes them) name `to`, and
        `moved` is its card's line, where it went and why, the ledger's too once the row is there (a worker in line)."""
        was, d = str(row["account"]), Path(row["staging"])
        by = " and ".join(str(r["id"]) for r in self.live.values() if r["account"] == was and not r.get("waiting") and not self.needy(r))
        row.update(account=to.name, moved=line.format(was=was, by=by or "others", to=to.name))
        if spec := self.launcher._spec(d):                   # one that does not read is left as it is, and its launch says so (_launch)
            spec["account"] = to.name
            if spec.get("people"):
                spec["token_file"] = token = own_token(to)
                shell = json.loads((d / "settings.json").read_text())
                shell["sandbox"]["filesystem"]["denyRead"] = [token] if token else []
                write_private(d / "settings.json", json.dumps(shell, indent=1))
            write_private(d / "worker.json", json.dumps(spec, indent=1))
        if row.get("waiting"):
            self.ledger.worker_set(str(row["id"]), account=to.name, moved=row["moved"])
        log.info("worker %s: %s", row["id"], row["moved"])

    def stays(self, row: dict[str, Any]) -> bool:
        """Started with `stay` (its spec's asked): it waits for its own account, never moved."""
        return bool((self.launcher._spec(Path(row["staging"])).get("asked") or {}).get("stay"))

    def needy(self, r: dict[str, Any]) -> bool:
        """A need's worker: its worker.json has `need` (its builder, a cold read, a fix or a fold)."""
        return bool(self.launcher._spec(Path(r["staging"])).get("need"))

    def needs_on(self, account: str) -> int:
        """A need's workers on `account` now, running or in its line (Pipeline.pick)."""
        return sum(1 for r in self.live.values() if r["account"] == account and self.needy(r))

    def place(self, row: dict[str, Any]) -> int:
        """Its place in its account's line as its card and its start tell it: a people room's worker (its spec says `people`)
        counts its own room's workers in that line alone, never another room's; an owner room's, the whole line (`line`)."""
        if not row.get("waiting") or not self.launcher._spec(Path(row["staging"])).get("people"):
            return int(row.get("line") or 1)
        mine = [str(r["id"]) for r in self.in_line(str(row["account"])) if r["room"] == row["room"]]
        return mine.index(str(row["id"])) + 1 if str(row["id"]) in mine else 1

    def in_line(self, account: str) -> list[dict[str, Any]]:
        return sorted((r for r in self.live.values() if r["account"] == account and r.get("waiting")),
                      key=lambda r: (float(r.get("queued") or 0), r["id"]))

    async def _launch(self, row: dict[str, Any]) -> str:
        """The unit, now; "" or why it did not start (then the worker is settled as such). Every road to a unit passes here, so
        each launch hook reads the row first, out of its line already so that no other road launches it meanwhile: words back hold
        it (held_back) and are returned; a hook that fails starts nothing, a start that failed."""
        acct = next((a for a in self.accounts if a.name == row["account"]), None)
        d, wid, cap = Path(row["staging"]), str(row["id"]), float(row["cap"])

        def stopped() -> bool:
            return bool((self.ledger.worker_get(wid) or {}).get("stop_requested"))
        if (waited := bool(row.get("waiting"))):
            row.update(waiting=0, started=round(time.time(), 3))
        for hook in self.launches:
            try:
                why = await hook(row)
            except Exception as e:                       # a hook that fails starts nothing: a start that failed, said as one
                log.exception("worker %s: a launch hook failed", wid)
                why = f"a launch hook failed ({type(e).__name__})"
                await self.complete(wid, failed=why)
                return why
            if why:
                await self.held_back(row, why)
                return why
        if waited:
            self.ledger.worker_set(wid, waiting=0, started=row["started"], **({"past": row["past"]} if row.get("past") else {}))
            await self._show(row)
        if acct is None:
            await self.complete(wid, failed=f"no account {row['account']!r}")
            return f"no account {row['account']!r}"
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONPATH": str(PACKAGE.parent),
               "CLAUDE_CONFIG_DIR": str(acct.config_dir)}
        if (token := own_token(acct)):
            env["YERK_TOKEN_FILE"] = token
        me = [sys.executable, "-P", "-m", "yerk_ai.workers"]    # -P: nothing in the folder can shadow an import
        try:
            if not (spec := self.launcher._spec(d)):         # what it may do is written there: with none it would start as another
                await self.complete(wid, failed="its record (worker.json) cannot be read")
                return "its record (worker.json) cannot be read"
            if self.launcher.hides(spec):
                env = self.launcher.own(d, env, spec)
                # said in its spec, here and never at the start: a worker in line launches under the setting of this moment, and
                # the daemon runs no git in a folder a hidden unit wrote (hid)
                own = {"git": "own"} if self.launcher.owns(spec) else {}     # and whose git it has: its end goes by that, not by the setting then
                write_private(d / "worker.json", json.dumps({**spec, "hidden": True, **own}, indent=1))
            if spec.get("people"):                           # its room's browser folder opened from the room's own folder (nolink):
                try:                                         # a link there refuses the start; its unit hides the folder, nothing held
                    nolink.Folder(self.state / "rooms" / self.launcher._bound(spec), "work", "browser", make=False).close()
                except OSError:
                    await self.complete(wid, failed=words.WORKER_HERE_BROWSER)
                    return words.WORKER_HERE_BROWSER
            if (unit := spec.get("addons_unit")):            # a people room's worker's add-ons: outside its unit, started first
                names = dict(json.loads((d / ADDONS).read_text()).get("servers") or {})
                await asyncio.to_thread(self.launcher.serve, str(unit), [*me, "addons", str(d)], {**{k: v for k, v in account_env(acct).items() if k != TOKEN_ENV},
                                        "PYTHONPATH": str(PACKAGE.parent)}, d, cap + 120, [d / SOCKETS / f"{n}.sock" for n in names])
            if stopped():                                    # by a stop since it left its line, when it had no unit to stop: none is made
                row["unrun"] = True
                await self.complete(wid)
                return "it was stopped before its unit started"
            await asyncio.to_thread(self.launcher.start, row["unit"], [*me, "run", str(d / "worker.json")], env, d,
                                    d / "stdout.jsonl", d / "stderr.log", cap, [*me, "post", str(d)])
            if stopped():                                    # one that came while its unit was made, and found none
                await asyncio.to_thread(self.launcher.stop, row["unit"])
        except (OSError, subprocess.SubprocessError) as e:
            await self.complete(wid, failed=str(e))
            return str(e)
        log.info("worker %s: started in %s on %s (%s), cap %g min", wid, row["room"], acct.name, row["model"], cap / 60)
        return ""

    async def held_back(self, row: dict[str, Any], why: str) -> None:
        """A worker whose launch a hook held: no unit, settled once as one that did not start, its account free at once, no
        completion hook and no relay, since the hook told whom it tells. A ledger another process holds past its wait settles
        nothing: the row goes back among the live ones, held, and the next minute's pass (reconcile) settles it."""
        wid = str(row["id"])
        self.live.pop(wid, None)
        self.tokens.pop(wid, None)                           # a people room's worker's memory token opens nothing
        self.heard_by.pop(wid, None)
        self._unfollow(row)
        row.update(waiting=0, unlaunched=True)
        end = {**ending(row, {}, "did not start", words.NOT_LAUNCHED), "unlaunched": True}
        try:
            self.ledger.worker_set(wid, waiting=0, finished=round(end["finished"], 3), exit="did not start", exit_detail=words.NOT_LAUNCHED,
                                   result=end["result"], relay="skipped", relay_note=UNSTARTED)
        except sqlite3.Error:
            self.live[wid] = {**row, "held_back": why}
            raise
        await self._show(row, end)  # the card says that alone, never the hook's words nor its account
        log.info("worker %s: not started, its launch held: %s", wid, why)

    async def next_in_line(self) -> None:
        """Start the first worker in line on every account that has room, then tell the rest their place. While the machine
        is held (`held`) only one past the hold starts (`passes`); the rest keep their place, each card saying what it waits for."""
        def waits(r: dict[str, Any]) -> bool:                   # asked right before each launch: the one ahead takes a second or
            return self.live.get(str(r["id"])) is r and bool(r.get("waiting"))     # so, and a stop or another look may have had it
        on = await self.held()
        for acct in {str(r["account"]) for r in self.live.values() if r.get("waiting")}:
            for r in [r for r in self.in_line(acct) if not on or self.passes(r)]:     # held: only one past the hold goes
                if not waits(r) or self.busy(acct, need := self.needy(r)) >= self.limit(need):
                    continue                                    # gone, or full for its kind: the next of the other kind may go
                await self._launch(self.passed(r, on))
        for r in sorted((r for r in self.live.values() if r.get("waiting") and (not on or self.passes(r))),
                        key=lambda r: (float(r.get("queued") or 0), r["id"])):   # its own still full: one that freed, oldest first
            if waits(r) and not self.stays(r) and not self.needy(r) and self.busy(str(r["account"])) >= self.limit(False) \
                    and (to := self.free(r)) is not None:
                self.move(r, to, words.WORKER_MOVED)
                await self._launch(self.passed(r, on))
        for acct in {str(r["account"]) for r in self.live.values() if r.get("waiting")}:
            for i, r in enumerate(self.in_line(acct), 1):
                h = on and not self.passes(r)                   # what its card says it waits for: the PC, or its account
                if waits(r) and (r.get("line") != i or bool(r.get("held")) != h):
                    r.update(line=i, held=h)
                    await self._show(r)

    def passed(self, r: dict[str, Any], on: bool) -> dict[str, Any]:
        """A worker in line about to launch while the machine is held (`on`): its card's word, given now, else held past
        [workers] hold_most."""
        if on:
            r["past"] = "now" if r.get("past") in ("ask", "now") else "most"
            if r["past"] == "most":
                log.info("worker %s: held past [workers] hold_most (%g min), it starts anyway", r["id"], self.conf.hold_most)
        return r

    def passes(self, row: dict[str, Any]) -> bool:
        """A worker in line that starts while the machine is held: one given `now`, or one in line [workers] hold_most
        minutes or more (0: never)."""
        most = self.conf.hold_most * 60
        return row.get("past") in ("ask", "now") or 0 < most <= self.clock() - float(row.get("queued") or self.clock())

    async def look(self) -> None:
        """The loop's round for the line: while any worker waits, the hold read again (`next_in_line`), so one held starts
        within a round of the hold's end and each card says what it waits for now. A fault is logged, never the loop's end."""
        if any(r.get("waiting") for r in self.live.values()):
            try:
                await self.next_in_line()
            except Exception:
                log.exception("workers: the line could not be looked at")

    async def stop(self, wid: str) -> dict[str, Any]:
        if (row := self.ledger.worker_get(wid)) is None:
            return {"ok": False, "error": f"no worker {wid!r}"}
        if row["finished"]:
            return {"ok": False, "error": f"worker {wid} already ended: {row['exit']}"}
        self.ledger.worker_set(wid, stop_requested=round(time.time(), 3))
        if (self.live.get(wid) or row).get("waiting"):      # still in line: no unit to stop
            await self.complete(wid)
            return {"ok": True, "id": wid, "stopped": "it was still waiting for an account"}
        await asyncio.to_thread(self.launcher.stop, row["unit"])
        log.info("worker %s: stop asked", wid)
        return {"ok": True, "id": wid, "stopping": row["unit"]}

    # completion
    async def complete(self, wid: str, lost: bool = False, failed: str = "") -> None:
        """Settle the worker once: the ledger row, the card, then the telling half (tell: the hooks, then the relay or the skip), the next in line, its
        use, its KEEP folders and the count of the tool's misses. A relay a restart cuts is told again by retell, which never runs this. A ledger
        another process holds past its wait settles nothing: the row goes back among the live ones, and reconcile settles it as what it was."""
        row = self.live.pop(wid, None) or self.ledger.worker_get(wid)
        try:
            end = await self._settle(wid, row, lost, failed)
        except sqlite3.Error:
            if row is not None:
                self.live[wid] = {**row, "waiting": 0, **({"failed": failed} if failed else {})}
            raise
        if row is None or end is None:
            return
        await self._show(row, end)
        log.info("worker %s: %s (%s)", wid, end["exit"], end["detail"])
        try:
            await self.tell(row, end)
        finally:
            await self.next_in_line()                        # the account is free: the next in line starts
            await self.keep_use(wid, Path(row["staging"]))   # its use last: off the loop, in a write of its own
            await self.keep_folders(wid, Path(row["staging"]))
            self.missed(row, end)

    async def _settle(self, wid: str, row: dict[str, Any] | None, lost: bool, failed: str) -> dict[str, Any] | None:
        """complete's ledger half, up to the write that says the row finished: how it ended, None for a row that is gone or finished already. Cut short by the
        ledger, it is run again whole. First its ground's report goes to its record (_carry) and its own git's branch to the repository (_back), where who reads
        its end next looks for it: both wait, and no two who complete one worker may both find it unfinished."""
        kept, came = list[str](), dict[str, str]()
        # stopped in its line, which its ledger row still says, or on its way out of it: no unit of it was ever made, so none left a record
        unrun = row is not None and bool(row.get("unrun") or (self.ledger.worker_get(wid) or {}).get("waiting"))
        if row is not None:
            await self._carry(row)
            kept, came = await self._back(row) if not (failed or row.get("failed") or unrun) else (kept, came)     # one that never started has committed nothing
        if row is None or (self.ledger.worker_get(wid) or {}).get("finished"):
            return None
        failed = failed or str(row.get("failed") or "")      # a start that failed, its first settle cut short
        self._unfollow(row)
        self.carries.pop(wid, None)
        self.backs.pop(wid, None)
        self.tokens.pop(wid, None)                           # a people room's worker's memory token opens nothing more
        self.heard_by.pop(wid, None)
        if (unit := self.launcher._spec(Path(row["staging"])).get("addons_unit")):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                await asyncio.to_thread(self.launcher.stop, str(unit))
        self.file_problems(row)                              # a line filed just before the end, or while the daemon was down
        self.seen.pop(wid, None)
        fresh = self.ledger.worker_get(wid) or row
        x = exit_of(Path(row["staging"]))
        if failed:
            state, detail = "did not start", short(failed, 200)
        elif fresh.get("stop_requested"):
            state = "stopped"
        elif lost or not x:
            state = "lost"
        elif x.get("result") == "timeout":
            state = "timed out"
        elif x.get("result") == "success" and x.get("code") in ("exited", "") and x.get("status") in ("0", ""):
            state = "done"
        else:
            state = "died"
        if not failed:
            detail = (f"{x.get('result')}, {x.get('code') or 'exited'} {x.get('status') or ''}".strip() if x
                      else words.UNRUN_SAID if unrun and state == "stopped" else "the unit is gone and left no exit record")
        end = ending(row, x, state, detail)
        if said := words.died("oom-kill") if for_memory(end) else oom_note(end):      # memory, in plain words, in the ledger too
            detail = end["detail"] = f"{detail}; {said}"
        end.update(git=kept, came=came)                      # its hooks', its relay's and its note's
        detail = end["detail"] = "; ".join([detail, *kept])
        self.ledger.worker_set(wid, finished=round(end["finished"], 3), exit=state, exit_detail=detail, result=end["result"])
        row["card"] = row.get("card") or fresh.get("card")
        row["job"] = row.get("job") or fresh.get("job")
        return end

    def missed(self, row: dict[str, Any], end: dict[str, Any]) -> None:
        """An end that is not clean of a worker that filed no problem is one log line, after all that its end tells, naming the kind
        of worker and how it ended and no word of its: how often `problem` is called for and not used. Nothing here reaches the end."""
        with contextlib.suppress(Exception):
            if end["exit"] in ("timed out", "died", "lost") and not self.ledger.problems(worker=str(row["id"])):
                log.info("worker %s (%s): ended %s, no problem filed", row["id"], kind_of(row), "stopped for memory" if for_memory(end) else end["exit"])

    async def keep_use(self, wid: str, folder: Path) -> None:
        """A settled worker's use of its account on its row (run_use, read off the loop), in a write of its own after the
        settle's: a figure the ledger cannot take, or any error, is one log line and leaves the use empty."""
        try:
            if use := await asyncio.to_thread(run_use, folder):
                self.ledger.worker_set(wid, **use)
        except Exception as e:
            log.warning("worker %s: its use was not recorded (%s: %s)", wid, type(e).__name__, e)

    async def keep_folders(self, wid: str, folder: Path) -> None:
        """A settled worker's KEEP folders from its ground to its record (keep_out), off the loop; an error is one log line, and the
        sweep tries again before the ground goes."""
        try:
            if ground(folder) != folder:
                await asyncio.to_thread(keep_out, folder)
        except Exception as e:
            log.warning("worker %s: a folder it keeps was not copied from its ground (%s: %s)", wid, type(e).__name__, e)

    async def tell(self, row: dict[str, Any], end: dict[str, Any]) -> None:
        """The telling half of completion, run once at the settle and once more when a restart cut the relay (retell): the
        hooks, then the relay or the skip."""
        for hook in self.hooks:
            try:
                if await hook(row, end):
                    return
            except Exception:                                # a hook that fails never loses the relay
                log.exception("worker %s: a completion hook failed", row["id"])
        if uncarded(row):                                    # its result is its room's to read: no relay turn, however it ended
            self.ledger.worker_set(row["id"], relay="skipped", relay_note=NO_CARD)
            log.info("worker %s: relay skipped: it was started with no card", row["id"])
            return
        if end["quiet"]:                                     # nothing to tell: no relay turn, as a job's NO_REPLY is silence
            self.ledger.worker_set(row["id"], relay="skipped", relay_note="the worker answered NO_REPLY")
            log.info("worker %s: relay skipped: it answered NO_REPLY", row["id"])
            return
        await self.relay(row, end)

    async def relay(self, row: dict[str, Any], end: dict[str, Any], text: str | None = None,
                    after: Callable[[str, list[str], int], None] | None = None) -> str:
        """ONE short turn in the room's own session, alone or with the other reports that wait (together), once the room is idle: "" when it is asked or waiting,
        else why it cannot run. `text` replaces the harness line (a job's result, a turn of its own); `after` hears how the turn ended. One a restart cut (`end`'s
        "again") goes on its own inbound row, so a third run never happens. Held (`withheld`, returned): RELAY_HELD alone, the report left in its folder."""
        return self.lined_up(row, end, text, after)

    def lined_up(self, row: dict[str, Any], end: dict[str, Any], text: str | None = None, after: Callable[[str, list[str], int], None] | None = None) -> str:
        """relay, which waits for nothing: a report whose turn failed is back in line by it before the line goes on."""
        room = self.rooms.get(row["room"])
        why = "no such room in this daemon" if room is None else ""
        if end["exit"] == "did not start":
            why = UNSTARTED
        if why:
            self.ledger.worker_set(row["id"], relay="skipped", relay_note=why)
            log.info("worker %s: relay skipped: %s", row["id"], why)
            return why
        held = self.withheld(row)                            # its room answers others now: the fixed line alone, never its report
        text, n = words.RELAY_HELD if held else text or relay_text(row, end, self.conf.relay_message, retold(end)), end.get("again")
        # it may go in one turn with the other reports that wait, or along with another's; none held and no job's result
        joins = str(getattr(text, "report", "")) + retold(end) * bool(not held and end.get("tried") and not n and not end.get("cut"))
        mid = f"relay-{row['id']}"
        turn = str((self.ledger.inbound_get(mid) or {}).get("cut_turn") or "") if end.get("cut") and not held else ""
        if cut := cuts.of(self.ledger, row["room"], turn, retold(end), self.ledger.files_sent_for([mid])) if turn else ():
            text = text.removesuffix(retold(end)) + cut[0][1]    # any other session gets retold's line back (Room._write)
        if n is None:
            self.ledger.inbound_add(mid, row["room"], "worker", "yerk", len(text))
        else:
            self.ledger.inbound_set(mid, state="received", chars=len(text))
            end["asked"] = True

        def then(state: str, ids: list[str], chars: int) -> None:
            kept = msg.text == words.RELAY_HELD              # held here, or by the room at its write (Room: Inbound.made)
            if state == "failed" and joins and not kept and not end.get("tried") and self.loop is not None and self.failed_once(mid):
                self.loop.call_soon_threadsafe(self.lined_up, row, {**end, "again": 0, "cut": False, "tried": True})      # ahead of the pump its end asks for
                return
            self.ledger.worker_set(row["id"], relay="held" if kept else "relayed" if state == "answered" else "failed", relay_chars=chars,
                                   relay_note=f"inbound {mid}, {state}, message(s) {','.join(ids)}" + f"; {held or words.HELD_CHANGED}" * kept)
            if after and not kept:
                after(state, ids, chars)
        busy = room.idle_reason(self.conf.idle_seconds) if room is not None else ""
        self.ledger.worker_set(row["id"], relay="waiting" if busy or self.waiting.get(row["room"]) or n is not None else "sent",
                               relay_note=f"inbound {mid}" + (f", waiting: {busy}" if busy else "") if n is None else
                               f"inbound {mid}, " + (words.RELAY_TRIED_NOTE if end.get("tried") else "asked again after a restart" + ", a second telling" * bool(n)))
        msg = Inbound(mid, "yerk", text, attempt=n or 0, cap=self.conf.relay_reply, must="" if held else relay_line(row, end),
                      then=then, alone=True, made="" if held else started_for(row) or OWNER_AUDIENCE, card=bool(held), cut=cut,
                      report=joins, due=float(end["finished"]) if joins else 0.0)
        self.ask(row["room"], msg)
        return held

    def failed_once(self, mid: str) -> bool:
        """A report (`mid`) whose turn failed or ran out of time with no word of its reply in the room: its row is open again, as one never begun, for one telling
        more, which goes along with the room's next turn as any does. False, and it stays over: after /stop, since the room had read it; where a part of the
        reply went out; and where a restart had cut a turn of its before, so it is never told a third time."""
        r = self.ledger.inbound_get(mid) or {}
        if r.get("state") != "failed" or int(r.get("attempts") or 0) > 1 or self.ledger.delivered_for(mid):
            return False
        self.ledger.inbound_set(mid, state="received", attempts=0, note=words.RELAY_TRIED_NOTE)
        return True

    # harness turns: one at a time per room, in order, when it is idle, each alone but the reminders and findings that waited, the workers' reports that did,
    # and what long turns left (together)
    def ask(self, room: str, *msgs: Inbound) -> None:
        """Queue a harness turn for `room`, or several at once, all in line before any starts; it runs when the room is idle, no other
        harness turn of this daemon is running there and no copy of the room's session is to be waited for (copying)."""
        self.waiting.setdefault(room, []).extend(msgs)
        self.pump(room)

    def ask_next(self, room: str, msg: Inbound) -> None:
        """ask, ahead of every other harness turn in the room's line but one a restart cut (cut_first): what goes on with a long turn
        that was asked to end (Room._rest). Called from the room's thread, it takes its place on the loop, before the pump that end asks
        for. A /stop that came as the turn ended stops this too; a loop that is gone leaves its row open for the next start."""
        def first() -> None:
            if getattr(self.rooms.get(room), "stopped", False):
                self.ledger.inbound_set(msg.id, state="stopped", note="/stop")
                return
            self.waiting.setdefault(room, []).insert(0, msg)
            self.pump(room)
        if self.loop is None:
            first()
            return
        with contextlib.suppress(RuntimeError):
            self.loop.call_soon_threadsafe(first)

    def stop_rest(self, room: str) -> bool:
        """/stop while what a long turn left waits in line (ask_next): it does not start. True when one waited."""
        q = self.waiting.get(room) or []
        rest = [m for m in q if goes(m)]
        for m in rest:
            q.remove(m)
            self.ledger.inbound_set(m.id, state="stopped", note="/stop")
        return bool(rest)

    def go_on_again(self, r: dict[str, Any]) -> None:
        """What a long turn left, its turn not started or cut when the old process ended (its open row `r`): asked again, ahead of the
        rest of the line, a cut one with what was cut and what of it is done (cuts.of); one whose reply was in the room before
        the restart is answered, and one begun twice already, or of a room this daemon does not have, is not run again."""
        mid, name, n = str(r["message_id"]), str(r["room"]), int(r["attempts"] or 0)
        if posted := self.ledger.delivered_for(mid):
            self.ledger.inbound_set(mid, state="answered", reply_ids=",".join(posted), note="its reply was found delivered after a restart")
        elif n >= 2 or name not in self.rooms:
            self.ledger.inbound_set(mid, state="abandoned", note="redelivered once already" if n >= 2 else "no such room in this daemon")
        else:
            note = str(r.get("note") or "")
            role, _, by = note.partition(AS)[2].partition(" ")       # the last of it (Room._rest)
            msg = go_on(mid.removeprefix(f"{GO_ON}-"), str(r.get("audience") or "") or OWNER_AUDIENCE, 0 if WHOLE in note else self.conf.relay_reply,
                        note.startswith(LATE), role, by)
            msg.attempt, turn = n, str(r.get("cut_turn") or "")
            msg.cut = cuts.of(self.ledger, name, turn, "", self.ledger.files_sent_for([mid])) if turn else ()
            self.ledger.inbound_set(mid, state="received")
            self.waiting.setdefault(name, []).insert(0, msg)

    def pump(self, name: str) -> None:
        """The room, idle, starts one harness turn of its line: the first a restart cut, wherever it stands (cut_first), else the front
        (in_place), with those of its kind that go in the same turn (together), unless it waits for a copy of the session (copying). Busy or
        idle, each note of the line set to reach the turn that runs (Inbound.now) is offered to it first (Room.join)."""
        q, room = self.waiting.get(name), self.rooms.get(name)
        if self.filling or not q or room is None:
            return
        q[:] = [m for m in q if not (m.now and room.join(m))]   # a note set to reach the turn that runs: written into it, out of the line
        if not q or self.asked.get(name) or room.idle_reason(self.conf.idle_seconds):
            return
        self.owners_alone(name, q)
        if not q:
            return
        self.passed_by(name, q, room)
        if (at := self.cut_first(q, room)) is None:
            self.in_place(q)
        if (front := self.front(name, q, q[at or 0])) is None:
            return
        turn = self.together(name, q, front)
        if at is None and self.copying(turn, room):
            return
        q[:] = [m for m in q if not any(m is x for x in turn)]
        for m in turn:
            cuts.again(self.ledger, name, m)             # what a restart cut is told how long ago that was, counted now
        over = [m for m in turn if not m.report]         # what the reports that wait go along with, made as it is alone
        if goes(turn[0]):
            ends = [self.came(m) for m in over]          # a person's or a test sender's: what another's left is no part of it (together)
            goes_on(over, ends, any(m.role for m in over) and self.ledger.owner_left(name, GO_ON, max(ends), TRUST))
        elif len(over) > 1:
            one_turn(over)
        if len(turn) > max(len(over), 1):
            reports_turn(turn[len(over):], over)
        msg, last, mids = turn[0], turn[-1], ",".join(m.id for m in turn)
        done = last.then                                 # the room ends them in order: the line goes on once the last has ended

        def then(state: str, ids: list[str], chars: int) -> None:
            try:
                if done:
                    done(state, ids, chars)
            finally:                                     # an end the ledger did not take (a full disk) is the log's: the line goes on
                self.asked.pop(name, None)
                if self.loop is not None:                # the room's thread: the next one from the loop
                    self.loop.call_soon_threadsafe(self.pump, name)
        last.then = then
        self.asked[name] = mids
        for m in turn:
            if m.id.startswith("relay-"):
                self.ledger.worker_set(m.id.removeprefix("relay-"), relay="sent", relay_note=f"inbound {m.id}")
        log.info("harness turn %s asked in %s", mids, name)   # first: the turn runs on the room's thread, and a short one was over before this line
        room.submit(msg)

    def owners_alone(self, name: str, q: list[Inbound]) -> None:
        """What a failed job asks (mends) is for a room that answers the owner alone, read here, as the line goes on: in any other it is dropped,
        its row closed and nothing said there. The machine room has the job's line."""
        if (asks := [m for m in q if mends(m)]) and self.answering(name) != OWNER_AUDIENCE:
            q[:] = [m for m in q if not mends(m)]
            for m in asks:
                self.ledger.inbound_set(m.id, state="abandoned", note=words.JOB_ASK_DROPPED)
                log.info("harness turn %s dropped in %s: %s", m.id, name, words.JOB_ASK_DROPPED)

    def cut_first(self, q: list[Inbound], room: Any) -> int | None:
        """Where the first turn a restart cut stands in the line of a room with `copy_first_at` or `handover_at`, None when none
        does. It goes ahead of every other, since it was in the middle of something: at once, on its own whole session, never on a
        copy, whose summary could lose which step it had done."""
        if not getattr(room, "copy_first_at", 0) and not getattr(room, "handover_at", 0):
            return None
        return next((i for i, m in enumerate(q) if begun(self.ledger, m)), None)

    def passed_by(self, name: str, q: list[Inbound], room: Any) -> None:
        """Each turn of the line a restart cut that a long turn of the owner's has run after, itself asked to hand over (a room with `handover_owner`;
        with `handover_people`, a person's or a test sender's too): the session is no longer in the middle of it, so it goes as one never begun
        does, after the copy, and is told what was cut all the same."""
        who = (*(("owner",) if getattr(room, "handover_owner", False) else ()), *(PEOPLE if getattr(room, "handover_people", False) else ()))
        for m in q if who else []:
            if begun(self.ledger, m):
                turn = str((self.ledger.inbound_get(m.id) or {}).get("cut_turn") or "")
                m.passed = self.ledger.owner_left(name, GO_ON, self.ledger.cut_of(turn).get("at", self.began), who)

    def together(self, name: str, q: list[Inbound], msg: Inbound) -> list[Inbound]:
        """The turn `msg` of the line `q` is next in: with every other of its kind (Inbound.due, Inbound.report, go_on) for who the room answers now, oldest first, as many
        as one turn holds (turn_of), and under any but reports those that wait, as many as a turn of theirs holds (reports_turn). Alone: a job's result, and a line told in
        something's place, which says nothing more. One a restart cut goes with those of the turn it was cut in alone; one person's ask, with no other's."""
        def like(m: Inbound) -> tuple[str, str, bool]:
            row, kind = self.ledger.inbound_get(m.id) or {}, "report" if m.report else "due" if m.due else GO_ON if goes(m) else ""
            row = {} if m.passed and kind == GO_ON else row          # ... but what goes on, once passed by a turn of the owner's: with what that one left
            return kind if answers(m.made, now) else "", str(row.get("cut_turn") or ""), bool(row.get("attempts"))
        now = self.answering(name)
        if not (kind := like(msg))[0] and (msg.id.startswith("relay-") or msg.text == msg.held or not answers(msg.made, now)):
            return [msg]
        turn = [msg] if not kind[0] else sorted((m for m in q if like(m) == kind), key=self.came) if goes(msg) else turn_of(m for m in q if m.due and like(m) == kind)
        if goes(msg) and (who := next((asker(m) for m in (msg, *turn) if m.role), None)):
            turn = [m for m in turn if not m.role or asker(m) == who]    # one person's ask never with another's or a test sender's, as in any turn (joins)
        cut = {cut_in(self.ledger.inbound_get(m.id)) for m in turn}      # of two kinds alone where what goes on was passed by: with what was cut under it
        return turn if msg.report else [*turn, *turn_of(m for m in q if m.report and answers(m.made, now) and cut_in(self.ledger.inbound_get(m.id)) in cut)]

    def front(self, name: str, q: list[Inbound], msg: Inbound) -> Inbound | None:
        """`msg`, the next of the line `q`. A start puts the reports back ahead of the reminders, the findings, the failed jobs and what a turn that itself went on
        left: for a report with one of those behind it that it was cut under, or that came before it as neither was begun, that one, as it was before the stop.
        None while the start has yet to put that one back (`walking`): the line waits for it, and nothing that came after the report is ever waited for."""
        if not msg.report or not answers(msg.made, now := self.answering(name)):
            return msg
        cut, came, here = cut_in(self.ledger.inbound_get(msg.id)), self.came(msg), {m.id for m in q}

        def over(row: dict[str, Any] | None) -> bool:
            return row is not None and cut_in(row) == cut and bool(cut or float(row["received"]) < came)
        if m := next((m for m in q if (goes(m) or m.due and not m.report) and answers(m.made, now) and over(self.ledger.inbound_get(m.id))), None):
            return m
        late = self.walking and any(r["channel"] in (GO_ON, "note", "watch", REPAIR) and r["message_id"] not in here and over(r) for r in self.ledger.inbound_open(name))
        return None if late else msg

    def in_place(self, q: list[Inbound]) -> None:
        """What a turn that itself went on left (Inbound.late), at the front of the line, goes behind each turn that waited when
        it came, by their rows, so a restart changes nothing. Ahead of them every time, a room whose work has no end never comes
        to its line. What came after it stays behind it, so the work waits for those alone."""
        if q[0].late:
            came = [self.came(m) for m in q]
            q[:] = [*(m for m, t in zip(q, came) if t < came[0]), q[0], *(m for m, t in zip(q[1:], came[1:]) if t >= came[0])]

    def came(self, m: Inbound) -> float:
        """When a turn came into its room's line, by its row; what a long turn left, when that one ended."""
        return float((self.ledger.inbound_get(m.id) or {}).get("received") or m.received)

    def copying(self, q: list[Inbound], room: Any) -> bool:
        """The turn at the front of the room's line, one never begun (cut_first), waits for a copy of its session (Room.copy_first, a room
        with `copy_first_at` alone), and the rest of the line behind it. A report that waits says so in its row."""
        if not getattr(room, "copy_first_at", 0):
            return False
        try:
            why = room.copy_first(q[0].id)
        except Exception:                                # a copy is never worth the turn, nor the loop that looks at every room
            log.exception("room %s: no copy could be made ahead of %s, so it starts", room.name, q[0].id)
            why = ""
        if not why:
            return False
        for m in q:
            wid = m.id.removeprefix("relay-")
            if wid != m.id and (self.ledger.worker_get(wid) or {}).get("relay") == "sent":
                self.ledger.worker_set(wid, relay="waiting", relay_note=f"inbound {m.id}, waiting: {why}")
        return True

    async def _pumper(self) -> None:
        while True:
            await asyncio.sleep(PUMP_EVERY)
            for name in list(self.waiting):
                self.pump(name)
            await self.look()                            # the hold read again while a worker waits in line

    # after a daemon start, and the minute backstop
    async def reattach(self) -> None:
        """At a start: the relay turns and the workers the old process left (_put_back), then the workers in line, each card as it stands and the
        first of them started. No room's line goes on before every report that waited is back in it, so those go in one turn (together), and one that a report
        stands at the front of not before what that goes along with is back too (front)."""
        self.tell_problems()                             # a problem the old process had not told
        self.filling = self.walking = True
        try:
            await self._put_back()
        finally:
            self.filling = False
            for name in list(self.waiting):
                self.pump(name)
        on = await self.held()                           # one held before the restart: its card the same, the PC's
        for i, r in enumerate(sorted((r for r in self.live.values() if r.get("waiting")), key=lambda r: float(r.get("queued") or 0)), 1):
            r.update(line=i, held=on and not self.passes(r))
            await self._card(r)
        await self.next_in_line()

    async def _put_back(self) -> None:
        """reattach's walk: first each relay turn the old process left open, its reply not in the room, asked again in the order they were
        first asked (retell), one whose second run was cut too not a third time. Then every worker the ledger has running: its watch and
        its card back when its unit still runs, completion when it ended while the daemon was away, settled as lost when it vanished."""
        await self.go_on_left(late=False)                # what a long turn left: ahead of the relays
        for r in self.ledger.inbound_open():           # a relay turn the old process left open
            if r["channel"] != "worker":
                continue
            mid, wid = str(r["message_id"]), str(r["message_id"]).removeprefix("relay-")
            posted = self.ledger.delivered_for(mid)
            if posted:                                   # its reply was in the room before the cut
                self.ledger.inbound_set(mid, state="answered", reply_ids=",".join(posted),
                                        note="its reply was found delivered after a restart")
                self.ledger.worker_set(wid, relay="relayed", relay_note=f"inbound {mid}, found delivered after a "
                                                                        f"restart, message(s) {','.join(posted)}")
            elif int(r["attempts"] or 0) + (r["note"] == words.RELAY_TRIED_NOTE) >= 2:       # asked again once already, and that run was cut too
                self.ledger.inbound_set(mid, state="abandoned", note="redelivered once already")
                self.ledger.worker_set(wid, relay="failed", relay_note=words.RELAY_CUT_TWICE)
            else:
                try:
                    await self.retell(r)
                except Exception as e:                   # one worker's fault: its row closed, the next one still asked
                    log.warning("worker %s: the relay could not be asked again after a restart (%s: %s)", wid, type(e).__name__, e)
                    self.lost(mid, wid, f"an error ({type(e).__name__})")
        try:
            units: set[str] | None = await asyncio.to_thread(self.launcher.running)
        except (OSError, subprocess.SubprocessError) as e:
            units = None                                 # unknown: every row without an exit file is watched
            log.warning("workers: the unit list could not be read (%s); re-attaching every running row", e)
        rows = self.ledger.workers(running=True)
        for row in rows:
            if row["id"] in self.live or (self.ledger.worker_get(row["id"]) or {}).get("finished"):
                continue                                 # started or stopped since the list was read: this process has it
            d = Path(row["staging"])
            self.keep_token(row)
            if row.get("waiting"):                       # still in line (its account, or the PC): no unit yet, back in line
                self.live[row["id"]] = row
                self._follow(row)
                log.info("worker %s: back in line for account %s", row["id"], row["account"])
                continue
            if not exited(d) and (units is None or row["unit"] in units or not await self._gone(row)):
                self.live[row["id"]] = row
                self._follow(row)
                await self._card(row)
                log.info("worker %s: re-attached (unit %s still running)", row["id"], row["unit"])
                self._spawn(self._problems(row))         # one it filed while the daemon was away
                if exited(d):                            # it ended between the look and the watch
                    await self.settle_at_start(row["id"])
            else:
                await self.settle_at_start(row["id"], lost=not exited(d))
        for u in sorted((units or set()) - {r["unit"] for r in rows}):
            log.warning("workers: unit %s is not in the ledger; left alone", u)

    async def go_on_left(self, late: bool = True) -> None:
        """What long turns left, asked again after a restart. `late`: what a turn that itself went on left, its own never begun, once the
        reports, and the notes and findings (Jobs.reattach), are back in line: it stands behind those (in_place), and alone it would start. That is
        a start's last walk: a line that waited for what goes ahead of its reports (front) waits no more, come back or not."""
        self.walking = self.walking and not late
        here = {m.id for q in self.waiting.values() for m in q} | set(",".join(self.asked.values()).split(","))
        left = [r for r in self.ledger.inbound_open() if r["channel"] == GO_ON and str(r["message_id"]) not in here
                and late == (str(r.get("note") or "").startswith(LATE) and not r["attempts"] and not r.get("cut_turn"))]
        for r in reversed(left):                         # so the oldest ends up first in line
            try:
                self.go_on_again(r)
            except Exception:                            # its row stays open for the next start, and the rest of the line is asked
                log.exception("room %s: %s could not be asked again after a restart", r["room"], r["message_id"])
        for name in {*(str(r["room"]) for r in left), *self.waiting}:
            self.pump(name)

    async def settle_at_start(self, wid: str, lost: bool = False) -> None:
        """complete() for a row a start found ended: one row's fault is one log line, and every row after it is still re-attached."""
        try:
            await self.complete(wid, lost=lost)
        except Exception as e:
            log.warning("worker %s: its settle at the start failed (%s: %s); the next row goes on", wid, type(e).__name__, e)

    async def retell(self, r: dict[str, Any]) -> None:
        """A relay a restart cut before its reply reached the room (its inbound row `r`, attempts under 2), asked again: the telling
        half once more (tell: the hooks, then the relay), from the settled ledger row and the worker's folder. The settle (the ledger's
        end, the card, the next in line) is never run again. One that cannot be asked again is closed, never left open."""
        mid, n = str(r["message_id"]), int(r["attempts"] or 0)
        row = self.ledger.worker_get(wid := mid.removeprefix("relay-"))
        if row is None or not Path(row["staging"]).is_dir():
            self.lost(mid, wid, "its worker's row is gone" if row is None else "its worker's folder is gone")
            return
        x = exit_of(Path(row["staging"]))
        end = ending(row, x, str(row["exit"]), str(row["exit_detail"] or ""), float(row["finished"]), str(row["result"] or ""))
        end["again"], end["cut"], end["tried"] = n, bool(r.get("cut_turn")), r["note"] == words.RELAY_TRIED_NOTE
        await self.tell(row, end)
        if not end.get("asked"):                         # the telling half told nothing this time: a job silent now, no room
            if (w := self.ledger.worker_get(wid) or {}).get("relay") == "skipped":       # its skip wrote why
                self.ledger.inbound_set(mid, state="abandoned", note=f"not asked again after a restart: {w['relay_note']}")
            else:
                self.lost(mid, wid, "nothing was told this time")
            return
        log.info("worker %s: relay asked again after a restart%s", wid, " (a second telling)" * bool(n))

    def lost(self, mid: str, wid: str, why: str) -> None:
        """A relay a restart cut that cannot be asked again, closed: its inbound row abandoned, its worker's relay failed."""
        self.ledger.inbound_set(mid, state="abandoned", note=words.RELAY_LOST.format(why=why))
        self.ledger.worker_set(wid, relay="failed", relay_note=words.RELAY_LOST.format(why=why))

    async def reconcile(self) -> None:
        """A missed watch event never strands a worker: an exit file that is there completes it, a unit that is gone with none
        settles it as lost. Units are listed first, so an exit written in between is seen. One whose end the ledger would not take
        ends the pass with a log line and is tried last by the next, so none keeps the others from theirs."""
        for name in list(self.waiting):
            self.pump(name)
        for row in [*self.unread.values()]:              # a look that failed, at a worker's end too: read again
            self.file_problems(row)
            await asyncio.sleep(0)
        self.tell_problems()                             # a problem whose post was cut short or refused: tried again
        if not self.live:
            return
        for row in list(self.live.values()):            # "3 min of 15" moves on; an unchanged card is not edited
            await self._card(row)
        try:
            units = await asyncio.to_thread(self.launcher.running)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("workers: the unit list could not be read (%s); the next pass tries again", e)
            return
        for wid, row in list(self.live.items()):
            d = Path(row["staging"])
            if row.get("waiting"):
                continue
            try:
                if row.get("held_back"):                 # held at its launch, the ledger held at its settle: settled as held
                    await self.held_back(row, str(row["held_back"]))
                elif exited(d) or row.get("failed"):
                    await self.complete(wid)
                elif row["unit"] not in units and await self._gone(row):
                    await self.complete(wid, lost=True)
            except sqlite3.Error as e:
                if wid not in self.live:                 # it is settled: what failed is its telling, said as any error is
                    raise
                log.warning("worker %s: the ledger did not take its end (%s); the next pass tries again", wid, e)
                return
        await self.next_in_line()

    async def _gone(self, row: dict[str, Any]) -> bool:
        """A worker one unit list missed is lost only when a fresh look misses its unit too, it left no exit file and it
        started over YOUNG s ago: a row is in the ledger and live before systemd-run makes its unit, so one stale list
        settled a running cold read as lost a second after its start (seen live)."""
        try:
            listed = row["unit"] in await asyncio.to_thread(self.launcher.running)
        except (OSError, subprocess.SubprocessError):
            listed = True                                # unreadable is not empty: nobody is declared lost on it
        if exited(Path(row["staging"])):
            return False                                 # it ended meanwhile: its exit file completes it
        if listed or time.time() - float(row.get("started") or 0) < YOUNG:
            log.info("worker %s: the unit list was stale, re-attached", row["id"])
            return False
        return True


def listing(ledger: Ledger, limit: int = 20, room: str = "") -> list[dict[str, Any]]:
    """The newest workers, running or ended: what `worker list` and `yerk worker list` show; `room`'s alone when given."""
    now, rows = time.time(), ledger.workers(limit=1000 if room else limit)
    rows = [r for r in rows if r["room"] == room][:limit] if room else rows
    unrun = {r["id"] for r in rows if r["exit_detail"] == words.UNRUN_SAID}              # stopped in its line: no time of its own (_settle)
    return [{"id": r["id"], "room": r["room"], "account": r["account"], "unit": r["unit"], "job": r.get("job") or "",
             "state": words.UNRUN_SAID if r["id"] in unrun else r["exit"] or (words.WAITING_ACCOUNT if r.get("waiting") else "running"),
             "elapsed": took(0 if r["id"] in unrun else (r["finished"] or now) - r["started"]),
             "cap_minutes": r["cap"] / 60, "result": r["result"], "report": r["report"],
             "relay": r["relay"], "relay_note": r["relay_note"]} for r in rows]


def worktrees(folder: Path) -> list[str]:
    """Each git worktree in a worker's folder that an owner room's Read reaches (WORKTREES; a linked one's .git is a file),
    by its path, so a room checks the worker's claim about its change there; none once needs.tidy or the sweep took them."""
    return [str(p.parent) for p in sorted(folder.glob("*/.git")) if p.is_file() and any(fnmatch(p.parent.name, w) for w in WORKTREES)]


def pointer(tree: Path) -> Path | None:
    """Where a worktree's .git file points, read as git reads it: one path, absolute, or relative to the worktree (git's
    `worktree add --relative-paths`); None for anything else."""
    try:
        m = re.fullmatch(r"gitdir: (\S(?:[^\n]*\S)?)\n?", (own_file(tree.parent, tree.name, ".git", most=POINTER_MOST) or b"").decode())
        return (Path(m[1]) if m[1].startswith("/") else Path(os.path.normpath(tree.resolve() / m[1]))) if m else None
    except (OSError, ValueError, RuntimeError):
        return None


def hid(folder: Path) -> bool:
    """Did this worker's unit hide the home? Its worker.json says so from the launch (Workers._launch), and that file the worker
    cannot write. All else in such a folder is its own to write, a worktree's .git and whatever that names too, and nothing in
    it is in any repository's list (the unit's began empty), so the daemon runs no git there (branch, needs.tidy)."""
    return Systemd._spec(folder).get("hidden") is True


def linked(tree: Path, record: Path | None = None) -> bool:
    """Is this a worktree its repository knows: its .git names a folder of that repository's .git/worktrees, which names it back
    and no other common folder? Git runs out here only on one that is. `record`: its worker's, else the tree's folder is it: a
    worker with a ground writes both, so a tree in either the records' folder and the grounds' are refused alike."""
    if tree.is_symlink() or (admin := pointer(tree)) is None:      # a link to another's worktree is that one's, never this worker's
        return False
    try:
        real, record = admin.resolve(), record or tree.parent     # where it says, judged before any file there is read (no worker's folder)
        # a .git the worker wrote to name a repository of its making would have git out here run what that repository's config names
        if not (real == admin and real.parts.count(".git") == 1 and real.parts[-3:-1] == (".git", "worktrees")
                and not any(real.is_relative_to(d.resolve()) for d in (tree.parent.parent, record.parent, ground(record).parent, uv_cache()))):
            return False
        back = (admin / "gitdir").read_text().strip()
        return ((Path(back) if back.startswith("/") else Path(os.path.normpath(admin / back))) == tree.resolve() / ".git"
                and (admin / "commondir").read_text().strip() == "../..")
    except (OSError, ValueError, RuntimeError):
        return False


def branch(tree: Path, now: float | None = None, record: Path | None = None) -> dict[str, Any]:
    """A worktree's branch as git has it, so a room checks a worker's claim on its commits: its repository's own checkout (`repo`) and the branch
    that is on (`base`), its branch and head, how many commits each side has that the other lacks, the newest COMMITS of those its base lacks, and
    how many of its files are not committed. Read only: no fetch, no ref, lock or index written. `record`: its worker's, for a tree in a ground."""
    now = time.time() if now is None else now

    def git(*a: str) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false",
                                   "-C", str(tree), *a], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            return subprocess.CompletedProcess([], 127, "", str(e))
    if hid(record or tree.parent) or not linked(tree, record) and ((at := pointer(tree)) is None or at.parent.exists()):   # a pointer to nowhere: git says so itself
        return {"worktree": str(tree), "error": words.BRANCH_UNREAD.format(why=words.BRANCH_UNKNOWN)}
    if (h := git("rev-parse", "--verify", "HEAD^{commit}")).returncode:
        return {"worktree": str(tree), "error": words.BRANCH_UNREAD.format(why=(h.stderr.strip().splitlines() or ["?"])[0][:160])}
    head, first = h.stdout.strip(), git("worktree", "list", "--porcelain").stdout.split("\n\n", 1)[0].splitlines()
    base = next((x.removeprefix("branch refs/heads/") for x in first if x.startswith("branch refs/heads/")), "")
    out: dict[str, Any] = {"worktree": str(tree), "repo": next((x[9:] for x in first if x.startswith("worktree ")), ""), "base": base,
                           "branch": git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip() or None, "head": head[:7]}
    if base and len(n := git("rev-list", "--left-right", "--count", f"refs/heads/{base}...{head}", "--").stdout.split()) == 2:
        out["only_on_base"], out["not_on_base"], out["on_base"] = int(n[0]), int(n[1]), n[1] == "0"
    log_ = git("log", "-n", str(COMMITS), "--format=%H%x1f%ct%x1f%s", f"refs/heads/{base}..{head}" if base and not out.get("on_base") else head, "--")
    out["commits"] = [{"sha": c[0][:7], "subject": words.line(c[2], 120), "when": words.since(now - int(c[1]))}
                      for c in (x.split("\x1f", 2) for x in log_.stdout.splitlines()) if len(c) == 3 and c[1].isdigit()]
    st = git("status", "--porcelain", "--untracked-files=normal")
    out["not_committed"] = len(st.stdout.splitlines()) if st.returncode == 0 else None
    return out


def report(ledger: Ledger, wid: str, limit: int = 6000) -> dict[str, Any]:
    """A worker's report: its path, first line and text (at most `limit` characters), or, where it ended with no file, its last message (`report` says so); its
    worktrees (each a folder of its own holding a .git file, read through own_file) and each one's branch as git has it. Its report is its record's; its
    worktrees are where it stands (ground), named too when that is another folder and still there."""
    if (row := ledger.worker_get(wid)) is None:
        return {"ok": False, "error": f"no worker {wid!r}"}
    last = last_words(row) if row["finished"] else ""
    text = last or (own_file((at := Path(row["report"])).parent, at.name, most=4 * limit + 4) or b"").decode(errors="replace")
    record = Path(row["staging"]) if row["staging"] else None
    stands = ground(record) if record else None
    trees = [t for t in worktrees(stands) if own_file(stands, Path(t).name, ".git", most=0) is not None] if stands else []
    return {"ok": True, "id": wid, "state": row["exit"] or "running", "report": words.LAST_FILE if last else row["report"], "job": row.get("job") or "",
            "first_line": first_of(last.split("\n")) if last else first_line(Path(row["report"])), "text": text[:limit], "trimmed": len(text) > limit,
            "unit": row["unit"], "exit_detail": row["exit_detail"], "staging": row["staging"], **({"ground": str(stands)} if stands and stands != record and stands.is_dir() else {}),
            "account": row["account"], "model": row["model"], "worktrees": trees, "branches": [branch(Path(t), record=record) for t in trees]}


def status_lines(ledger: Ledger, units: set[str] | None, now: float | None = None) -> list[str]:
    """`yerk status --full`: every worker the ledger has running, its room, account, unit and time against the cap, and any
    disagreement with the unit list (None: the unit list could not be read)."""
    now = time.time() if now is None else now
    rows = ledger.workers(running=True)
    out, waiting = [], []
    line: dict[str, int] = {}
    for r in sorted((r for r in rows if r.get("waiting")), key=lambda r: float(r.get("queued") or 0)):
        line[r["account"]] = line.get(r["account"], 0) + 1
        waiting.append(f"worker {r['id']}: room {r['room']}, waiting for account {r['account']}, "
                       f"{words.nth(line[r['account']])} in line, {took(now - float(r['queued'] or now))} so far")
    rows = [r for r in rows if not r.get("waiting")]
    for r in rows:
        gone = units is not None and r["unit"] not in units
        out.append(f"worker {r['id']}: room {r['room']}, account {r['account']}, {took(now - r['started'])} of "
                   f"{r['cap'] / 60:g} min, unit {r['unit']}" + (", NO UNIT RUNNING" if gone else ""))
    out += [f"unit {u}: running, NOT IN THE LEDGER" for u in sorted((units or set()) - {r["unit"] for r in rows})]
    out += waiting                                   # the line for each account, after the running ones
    return out or [words.NONE_RUNNING]


def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    if len(a) == 2 and a[0] == "run":
        return run(Path(a[1]))
    if len(a) == 2 and a[0] == "post":
        return post(Path(a[1]))
    if len(a) == 2 and a[0] == "addons":
        return serve_addons(Path(a[1]))
    print("usage: python -m yerk_ai.workers run SPEC | post FOLDER | addons FOLDER (the units' own steps)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
