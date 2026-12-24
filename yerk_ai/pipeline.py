"""The needs pipeline: a missing ability a room filed (a need, see needs.py) goes built, checked, read cold by a fresh worker,
merged, deployed and live with no person in the loop, except a change to a sensitive part, which waits for one. Yerk maintains
itself this way: one need at a time (two open PRs that change the same lines conflict), the rest queued.

- Start ([needs] auto, default true where the private folder holds a GitHub login and false where it holds none; false is the
  hand road of needs.py exactly): a new need starts its builder when no need
  is in flight (needs.FLIGHT, and for a start a need stuck waiting on its checks too, `waiting`, so none is built off a main
  without it), else it is queued; a need that reaches live, held or stuck first takes up a stuck need whose checks are all
  in and final (`late`, oldest first), and only when none was, starts the oldest queued one. A
  builder that fails starts once more; failed twice, the need is stuck; one cut off by a stop nobody asked for (a box
  shutdown) is queued, uncounted, and the next tick starts it; one that died for memory is held with that, never started
  again by itself (workers.for_memory: it would only run out again). A need still filed that no build ever claimed (filed
  before the pipeline, or with auto off) is queued on a tick (`pickup`); one a build came back from stays, a person's call.
  At the daemon's start a need left building with no worker (the daemon died between the claim and its start) is queued (`begin`).
  A need a test sender's message filed is never started here: needs.file holds it, and need_build's claim takes it by hand alone.
- The watch (`tick`: its own task every EVERY seconds, and once each time the channel connects): built, then its PR
  (github.pr_for), then PR; a PR's head's checks all in ([needs] contexts) and green: the cold read; one red: a fix worker
  while fixes < [needs] fix_cap, else held. Two clocks a head, each in time not held (`run`), a new head starts both: no
  status at all within [needs] reach_minutes of the first tick that saw the head (the box's CI posts pending on each context
  as it starts a head, so none is a head it has not reached): stuck; not all in and final within [needs] checks_minutes of
  the first tick that saw a status: stuck; either is PR again once they are all in and final and no other need is in flight
  (`late`), and a head that does not hold origin/main then gets main folded in first, by a fix worker (it counts toward the
  cap); no PR NO_PR after the build: stuck (the box's sync is down).
- The cold read, a fresh worker and never the builder: `merge` merges with the head's sha (github.merge, the sha guard);
  `fix first: why` is a fix worker (it counts toward the cap) and the checks again; `unsure: why` is held. A fix worker:
  `fixed: sha` is PR again with its new head; `cannot: why` is held. A read or a fix cut off by a stop nobody asked for
  (workers.cut_off, a box shutdown) is no verdict: PR again, a fix's count as it was; one that died for memory is not, so with no verdict it is held with that.
- The deeper check (2026-11-17: review matched to risk, the tier set by the change and never by who built it): before a
  `merge` merges or lands anything, a change on the [needs] sensitive list (SENSITIVE unless it says otherwise; [] is the road
  above exactly) is held, its why NEED_DEEPER naming what it touches and the row's `deeper` its head, paths and plug-ins, so a
  later step finds the needs that wait (`waits`: the paths its head changes against its merge base with origin/main, read by
  git in the daemon's own tree; a change git cannot read waits too). The list is the running daemon's, never the PR's, and
  this file is on it. A person releases one as any held need: merges it and runs `yerk needs done`, and the deploy follows.
- The rehearsal (2026-12-24: a delete passed every test and two cold reads and could never have finished on a real install):
  before that hold the change is run for real over this install, every write thrown away (rehearse.py), by the command the cold
  read names on its second line (needs.rehearsal): `rehearsing` until the unit the tick starts for it (yerk-rehearse-<id>) has
  ended, at [needs] rehearse_minutes at the latest (0: none, the hold as it was). Exit 0 is that hold, the run ahead of its why
  and in `deeper`; nothing ran, or no command named, that hold with `not rehearsed`; cut off by a stop nobody asked for, once
  more, then that hold. Any other exit, or the cap, may be the install's own leftovers and no fault of the change, so main's own
  code runs the command next, the same way (`own`, `main`): main ends so too, that hold (`compared`); it ends otherwise, or could
  not be run, a fix worker (it counts toward the cap), told the command, how each run ended and the change's `frames`, nothing
  else of the output, the owner's own data.
- A plug-in branch (need 36 of 2026-11-02, needs.plugins): the cold read and a fix worker are handed the need's branch in
  a plug-in's own repository at its head then (`heads`); the merge checks each lands as a fast-forward before GitHub's and
  lands it after (needs.land), in the checkout the rooms run; one that cannot land holds the need, said with why.
- The deploy: merged, with no deploy running, `yerk deploy origin/main` in a transient unit yerk-deploy-<id> (the restart
  cannot run inside the daemon), after a `git fetch origin` that authenticates through git_askpass; deploying.
- Live: a proven deploys row after the merge whose commit holds it: live, its branches dropped (`drop`), one line in the
  machine room and one in each room that filed it, each once, in its own words; a deploy row that failed: held. A need
  riding it (filed across the wall, never built) goes live with it (`riders`), at its live or the next tick.
- Side by side ([needs] at_once above 1; 1, the default, is every road above exactly): up to that many needs on the road at
  once (needs.ROAD, `road`), each built, checked, fixed and read cold as soon as it can be, a need stuck or held shutting
  nothing (`fill`, `late` without the others' flight, `release` letting nothing go); a cold read's merge makes it `ready` at
  the head it read, and the land line takes the ready ones one at a time in the order (`key`, [needs] first), each only once
  the need merged before it is live (`land`): behind main, a fold worker folds main in (never a counted fix) and the read's
  verdict carries when the need's own change outside the papers is the one it read (`carry`), else a cold read again. A
  deploy that failed pauses the merges until a person releases them (`failed`, `yerk needs resume`). Each need worker's
  account is picked by its week and the need workers on it (`pick`); the line's heads are in needs-line.json for the box's CI
  (`line`); [needs] test_slots gives the landing need's workers a test slot of their own (hold.py, `slots`).
- The hold ([needs] hold, hold.py; empty, as shipped, is none): while the machine's own file says it is in use, the pipeline
  starts nothing of its own, no builder (a new need is queued, the queue waits, a failed builder's second start is queued), no
  fix worker (a cold read's fix first is owed), no cold read, no rehearsal and no deploy; what runs already goes on, and each waiting
  step starts on the first tick after the hold ends. The hand road (`yerk needs build`, `yerk deploy`) is never held. A hold's
  beginning and end are one line each (`turn`), kept in KEPT so a daemon restart says neither twice. What the hold's folder
  holds decides only whether a need worker is shown it and waits on it (hold.alone), never whether the pipeline holds, and
  a tick lists that folder once (hold.once).
Every change is one line in the machine room, never a relay turn. With no GitHub token every GitHub step is skipped and one
line says so; a person merges, runs `yerk needs done` and deploys, and live still follows the proven deploy."""
from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import logging
import math
import os
import re
import shlex
import subprocess
import sys
import textwrap
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from . import github, hold, jobs, needs, rehearse, words, workers
from .accounts import Account
from .config import REPO, flag, write_private

log = logging.getLogger("yerk.needs")
EVERY, NO_PR, READ_CAP = 120.0, 20 * 60.0, 30.0       # the watch's tick; no PR this long after the build; a reader's and a fixer's minutes
REACH = 240.0                                         # [needs] reach_minutes: a head with no status this long is stuck
REHEARSE, REHEARSAL = 15.0, "yerk-rehearse-"          # [needs] rehearse_minutes; a rehearsal's unit
LIVE_POLL, LIVE_CAP = 5.0, 20 * 60.0                  # a need's line to a room in a turn: looked at every 5 s, posted at 20 min at the latest
UNIT, KEPT = "yerk-deploy-", "needs-hold.json"            # the deploy unit; the pipeline's own record of a hold (Pipeline.turn)
RED = ("failure", "error")
# [needs] sensitive's default, each beside what going wrong there means: a path, a folder/ (every file below it) or
# plugin:NAME (a branch in that plug-in); this file holds it, so it is on it. A change touching one waits for a deeper check.
SENSITIVE = (
    "yerk_ai/texting/",                                               # a text goes out in the owner's name, never approved
    "yerk_ai/emails.py",                                              # the same for an email
    "yerk_ai/gates.py", "yerk_ai/hooks.py", "yerk_ai/deletes.py",     # an action outside the box (money, a message, a post, a delete for good) runs with no hold
    "yerk_ai/accounts.py", "yerk_ai/git_askpass.py", "yerk_ai/github.py",   # a login or a token used where it should not be, or every room on a dead account
    "yerk_ai/deploy.py", "yerk_ai/pipeline.py", "yerk_ai/needs.py", "yerk_ai/workers.py",   # Yerk changes or ships itself wrongly, or a worker leaves its sandbox
    ".github/", "pyproject.toml", "uv.lock", "units/",                # what checks a change, what code is pulled in, what runs on the box
    "plugin:hands")                                                   # it drives the owner's own browser
BASE, SHA = "origin/main", re.compile(r"[0-9a-f]{7,64}")   # what a change is read against; a head git may be handed
ON = ("checks", "reach")                                    # a need stuck so waits on its checks (`waiting`)
# a rehearsal's output as Python prints a traceback (Pipeline.frames): its first line, a frame in yerk_ai, its exception's line
TRACE = re.compile(r"\s*(?:Exception Group )?Traceback \(most recent call last\):")
FRAME = re.compile(r'\s+File "(?:[^"]*/)?(yerk_ai/(?:\w+/)*\w+\.py)", line (\d+)(?:, in (\S+))?')
RAISED = re.compile(r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(?::.*)?")
INNER = ("<module>", "<lambda>", "<listcomp>", "<dictcomp>", "<setcomp>", "<genexpr>")       # a frame's name that no `def` gives
LINE = "needs-line.json"                                    # the land line's heads for the box's CI (`line`)
# a changes/ file's Upgrading paragraph (changes/README.md): to the next blank line, bullet or heading; and one that opens with there being nothing to do
UPGRADING = re.compile(r"^(?:- )?\*\*Upgrading:\*\*[ \t]*(.*(?:\n(?![ \t]*(?:\n|$)|- |#).*)*)", re.M)
NOTHING = re.compile(r"(?:nothing to\b|none\b)", re.I)
SETUP_MOST = 300                                            # characters of it in the machine room's line; the need's record keeps it whole
PAPERS = ("CHANGELOG.md", "changes", "abilities.toml", "docs/GUIDE.md", "budgets.toml", "tests/test_budget.py",   # what a fold settles, and
          *(f"docs/{n}" for n in ("commands.md", "tools.md", "settings.md", "budgets.md", "hooks.md", "units.md")))   # owndocs.pages


def waiting(r: dict[str, Any]) -> bool:
    """Stuck because its head's checks never came or never reached it (`on`, set by Pipeline.checked; a row stuck so before
    the field, by its why): it keeps the queue shut, since a need built meanwhile would be built off a main without it."""
    if r.get("state") != "stuck":
        return False
    return r["on"] in ON if "on" in r else str(r.get("why") or "").startswith(words.NEED_CHECKS_NEVER.partition("{")[0])


class Units:
    """systemd-run --user for the deploy's unit and a rehearsal's, and the units of one name running (unreadable is None: busy)."""

    def start(self, argv: list[str]) -> str:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        return f"systemd-run exited {p.returncode}: {p.stderr.strip()[:200]}" if p.returncode else ""

    def stop(self, unit: str) -> bool:
        """`unit` told to stop, not waited for: a rehearsal clears its layer first."""
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            return workers.systemctl("stop", "--no-block", f"{unit}.service").returncode == 0
        return False

    def running(self, name: str = UNIT) -> set[str] | None:
        try:
            p = workers.systemctl("list-units", f"{name}*", "--all", "--plain", "--no-legend", "--no-pager", check="list-units")
        except (OSError, subprocess.SubprocessError):
            return None
        rows = [x.split() for x in p.stdout.splitlines() if x.strip()]
        return {r[0].removesuffix(".service") for r in rows if len(r) > 2 and r[2] not in ("inactive", "failed")}


def drop_local(repo: str | Path, branch: str) -> str:
    """`branch` deleted in `repo`: "" when it is gone or never was, else why it stays. Only once HEAD holds it (-d alone would
    go by an upstream the branch has), and git's own -d does it. -d also refuses a branch a worktree is on, and a worker's
    worktree stays on its branch when the worker ends, so each linked one on it is detached first, its files untouched;
    the main checkout, first in git's list, never."""
    ref = f"refs/heads/{branch}"
    if needs.git(repo, "show-ref", "--verify", "--quiet", ref).returncode == 1:
        return ""
    if (held := needs.git(repo, "merge-base", "--is-ancestor", ref, "HEAD")).returncode:
        return words.line(held.stderr or "its HEAD does not hold it", 200)
    for block in needs.git(repo, "worktree", "list", "--porcelain").stdout.split("\n\n")[1:]:
        if f"branch {ref}" in (lines := block.splitlines()):
            needs.git(lines[0].removeprefix("worktree "), "checkout", "--quiet", "--detach")
    p = needs.git(repo, "branch", "-d", branch)
    return words.line(p.stderr or "git refused", 200) if p.returncode else ""


def deeper_why(w: dict[str, Any]) -> str:
    """The why of a need that waits for the deeper check (Pipeline.waits) in lines of phone width (STYLE.md): its rehearsal first
    (`run`: the command, its exit, its seconds and the line on files, and that main's own code ends so too where it does; or why
    there was none), then the fixed words, then the first three things it touches and how many more, or what git said when it could
    not read the change."""
    text = words.NEED_DEEPER_UNREAD.format(why=w["unread"]) if "unread" in w else words.NEED_DEEPER.format(what=words.few(
        [words.line(p) for p in w["paths"]] + [words.NEED_DEEPER_PLUGIN.format(name=k) for k in w["plugins"]]))
    if run := w.get("run"):
        text = (words.NEED_UNREHEARSED.format(why=run["not"]) if "not" in run else
                (words.NEED_REHEARSED_SO if "main" in run else words.NEED_REHEARSED).format(**{**run, "command": words.line(run["command"], 80)})) + text
    return wrapped(text)


def wrapped(text: str) -> str:
    return "\n".join(textwrap.wrap(text, words.PHONE, break_long_words=False, break_on_hyphens=False))


def how_ended(end: dict[str, Any], cap: float) -> str:
    """How a rehearsal's run ended (`rehearse.outcome`; `cap`, its seconds), in words with none of its output's: a fix worker reads them too."""
    if end["how"] in ("cut", "not run"):
        return words.NEED_REHEARSAL_CUT if end["how"] == "cut" else words.NEED_REHEARSAL_NOT_RUN
    note = end.get("note") or (words.NEED_REHEARSAL_KILLED if end.get("exit") == 137 else "")
    return (words.NEED_REHEARSAL_CAP.format(span=words.span(cap)) if end["how"] == "cap" else
            words.NEED_REHEARSAL_EXIT.format(exit=end["exit"]) + f" ({note})" * bool(note))


def bare(trace: str) -> str:
    """A traceback (Pipeline.traces) as two runs are compared by it: its files, functions and class, never a line number, since the lines move."""
    return re.sub(r":\d+", "", trace)


def refusal(raw: str, why: str, form: str = words.NEED_HOLD_REFUSED) -> str:
    """The line that says [needs] hold `raw` is refused, with why (or, `form` NEED_HOLD_UNSHOWN, that its folder is not
    shown to a worker): the path cut as words.line cuts, so the whole line fits a room's line (jobs.ALERT_MAX) with its why
    whole whatever the paths' length (hold.usable and hold.alone cut each path the why names)."""
    room = max(jobs.ALERT_MAX - len(form.format(path="", why=why)), 8)
    path = words.line(raw, room)
    return form.format(path=path if len(path) <= room else path[:room - 3] + "...", why=why)


def resume(state: Path, need: str = "") -> bool:
    """The land line's pause released (`yerk needs resume`; `yerk needs done` for the need whose deploy failed, `need` its
    "DAY N"): `pause` gone from KEPT, the rest of the record as it is. True when a pause was there and is gone."""
    try:
        k = json.loads((state / KEPT).read_text())
    except (OSError, ValueError):
        return False
    if not isinstance(k, dict) or not k.get("pause") or need and k.get("pause") != need:
        return False
    k.pop("pause")
    write_private(state / KEPT, json.dumps(k))
    return True


def found(pr: Any, since: float, rev: str) -> tuple[str, float] | None:
    """PR N's merge in rev's history: the newest commit whose message holds its merge line ("Merge pull request #N from") or
    its squash line ("(#N)") and whose committer time is not before `since`, the need's filing (`needs.filed_at`), as (its
    full sha, that time); None when there is none. This repository's history holds older pull requests of the same numbers,
    and one of them made a need live on a deploy that lacked its merge: a commit older than the need is never its merge."""
    p = subprocess.run(["git", "-C", str(REPO), "log", "--format=%H %ct", "-E", f"--grep=^Merge pull request #{pr} from |\\(#{pr}\\)$",
                        rev, "--"], capture_output=True, text=True)
    hits = [(sha, float(t)) for sha, _, t in (x.partition(" ") for x in p.stdout.splitlines()) if t.isdigit() and float(t) >= since]
    return max(hits, key=lambda h: h[1], default=None)


def by_hand(private: Path, named: str, pr: int, since: float) -> dict[str, Any]:
    """`yerk needs done DAY N PR`'s merge, never a guess: GitHub's merge commit of PR N (`github.pull`, the token and the
    repository as the tick reads them, `named` its [needs] repo), else the newest of origin/main's made since the need was
    filed (`found`); with that commit's own committer time, so `ship` sees a deploy of it made before the command.
    {"ok": True, "sha", "at"}; else {"ok": False}, with "sha" when GitHub's merge is not in this checkout yet."""
    tok = github.token(private)
    repo = github.slug(REPO, named) if tok else ""
    p = github.pull(repo, pr, tok) if tok and repo else {}
    if p.get("ok") and p.get("merged") and p.get("sha"):
        t = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%ct", f"{p['sha']}^{{commit}}", "--"], capture_output=True, text=True)
        if t.returncode or not t.stdout.strip().isdigit():
            return {"ok": False, "sha": str(p["sha"])}
        return {"ok": True, "sha": str(p["sha"]), "at": float(t.stdout)}
    m = found(pr, since, "refs/remotes/origin/main")
    return {"ok": True, "sha": m[0], "at": m[1]} if m else {"ok": False}


class Pipeline:
    def __init__(self, y: Any) -> None:
        self.y, self.units, self.now, self.tree = y, Units(), time.time, REPO
        self.lock = asyncio.Lock()
        self.unread = False                              # the store could not be read at the last tick: said once
        self.fixing: set[tuple[str, int]] = set()       # the needs whose fix worker is being started now (`fix`): one start each
        self.mem: dict[str, Any] | None = None           # the hold's record as last meant, while KEPT cannot be written (`keep`)
        self.told: set[str] = set()                      # the record's lines said this run: "read", "written" (once each)
        self.was: bool | None = None                     # the land line paused when `land` last looked (None: not yet this run)

    def conf(self) -> dict[str, Any]:
        return dict(self.y.conf.get("needs", {}))

    def auto(self) -> bool:
        """[needs] auto as set; unset, whether the private folder holds a GitHub login (github.token): with none, a filed need
        starts no builder whose branch could never become a pull request, and waits for `yerk needs build`."""
        return flag(self.conf().get("auto"), bool(github.token(self.y.private)))

    def flight(self, starting: bool = False, but: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """The needs on the road; a merged one only when it has a merge time (one merged before the pipeline is done); for
        starting a new need, one stuck waiting on its checks too (`waiting`); never `but`, the need that asks."""
        return [r for r in needs.load(self.y.state) if (r.get("state") in needs.ROAD and (r.get("state") != "merged" or r.get("merged_at"))
                or starting and waiting(r)) and (but is None or (r["day"], r["n"]) != (but["day"], but["n"]))]

    def at_once(self) -> int:
        """[needs] at_once: how many needs may be on the road at once, built, checked, fixed and read cold side by side and
        each landed one at a time (`land`); 1, the default, is the one need at a time of `flight` exactly."""
        try:
            return max(1, int(self.conf().get("at_once") or 1))
        except (TypeError, ValueError):
            return 1

    def wide(self) -> bool:
        return self.at_once() > 1

    def road(self, but: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """The needs on the road (needs.ROAD; a merged one only with its merge time), never `but`: each takes one of [needs]
        at_once's slots. A need queued, held, stuck (waiting on its checks too), live or filed takes none."""
        return [r for r in needs.load(self.y.state) if r.get("state") in needs.ROAD and (r.get("state") != "merged" or r.get("merged_at"))
                and (but is None or (r["day"], r["n"]) != (but["day"], but["n"]))]

    def full(self, but: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """What keeps a start back, [] when none does: at at_once 1 every need in flight and one waiting on its checks
        (`flight`); above it the road, once it holds at_once needs."""
        if not self.wide():
            return self.flight(starting=True, but=but)
        return on if len(on := self.road(but)) >= self.at_once() else []

    def key(self, r: dict[str, Any]) -> tuple[bool, str, int]:
        """The order of the queue and the land line: a need of a room in [needs] first before any other, then by day and number."""
        first = f if isinstance(f := self.conf().get("first") or [], (list, tuple)) else []
        return (str((r.get("asks") or [{}])[0].get("room") or "") not in [str(x) for x in first], str(r["day"]), int(r["n"]))

    def landed(self, but: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """The needs merged by the pipeline and not live yet (merged or deploying, with a merge time), never `but`."""
        return [r for r in needs.load(self.y.state) if r.get("state") in ("merged", "deploying") and r.get("merged_at")
                and (but is None or (r["day"], r["n"]) != (but["day"], but["n"]))]

    def paused(self) -> bool:
        """The land line is paused (`pause` in KEPT): a deploy failed and no person has released it yet (`failed`)."""
        return bool((self.kept() or {}).get("pause"))

    def room(self) -> str:
        """Where a need's worker cards and lines go: the machine room while it is an owner's room, else the owner's first room."""
        return next((r for r, c in self.y.room_confs.items() if c.get("role") == "machine" and r in self.y.channels and self.y.owner(r)),
                    next((r for r in self.y.rooms if self.y.owner(r)), ""))

    def held(self) -> bool:
        """[needs] hold: the machine is in use (hold.held, [needs] hold_minutes), so the pipeline starts nothing of its own."""
        return hold.held(self.hold(), hold.minutes(self.conf().get("hold_minutes"), hold.MINUTES), self.now())

    def refused(self) -> str:
        """Why [needs] hold's path is not used (hold.usable against the daemon's home, state and private folders and its
        hidden paths), else ""."""
        return hold.usable(str(self.conf().get("hold") or ""), (self.y.state, getattr(self.y, "private", "")),
                           getattr(self.y, "hidden", ()))

    def hold(self) -> str:
        """[needs] hold's path, "" when none is set or it is refused (`refused`): a refused path holds nothing, no unit is
        shown its folder (Systemd.shown) and no brief carries the waiter (`waiter`); `turn` says why once. A folder that
        holds more than the hold file still holds: only its showing and its waiter turn on that (hold.alone)."""
        f = str(self.conf().get("hold") or "")
        return f if f.strip() and not self.refused() else ""

    def waiter(self, r: dict[str, Any] | None = None) -> str:
        """The waiter's command for a need worker's brief (needs.waiter), for a usable hold, or [needs] test_slots set (its
        folder made in the state folder, `slots`); a worker of the need holding the land line takes slot 0 (`landing`)."""
        return needs.waiter({**self.conf(), "hold": self.hold()}, REPO, self.slots(), bool((r or {}).get("landing")))

    def slots(self) -> str:
        """[needs] test_slots' folder in the state folder, made with its slot files when it is set; "" when it is not or the
        folder cannot be made (no slot is taken then)."""
        if not (k := hold.slots(self.conf().get("test_slots"))):
            return ""
        d = self.y.state / hold.SLOTS
        try:
            d.mkdir(mode=0o700, exist_ok=True)
            for i in range(k):
                (d / hold.SLOT.format(i)).touch(mode=0o600, exist_ok=True)
        except OSError as e:
            log.info("needs: the test slots' folder %s cannot be made: %s", d, e)
            return ""
        return str(d)

    def kept(self) -> dict[str, Any] | None:
        """What the pipeline keeps of the hold in the state folder (KEPT): held at the last tick, since when, the seconds
        every hold before it lasted, the record's `epoch` (each clock on a row keeps the one it started under) and a refused
        path's why; {} when there is no such file, None when one is there and cannot be read as it (garbled, of the wrong
        shape, a folder): nothing then counts on it (`count`). While the file cannot be written (`keep`), the record as last
        meant, kept in memory, is read instead, so a hold the file could not take still stops the clocks."""
        if self.mem is not None:
            return dict(self.mem)
        try:
            k = json.loads((self.y.state / KEPT).read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return None
        if not isinstance(k, dict) or not isinstance(k.get("held", False), bool) or not all(isinstance(k.get(x, ""), str) for x in ("epoch", "refused", "unshown", "pause")):
            return None
        nums = [k.get(x, 0) for x in ("since", "total")]
        return k if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 for v in nums) else None

    async def keep(self, k: dict[str, Any]) -> bool:
        """KEPT written (a temp file and a rename); False when it cannot be, as with a folder at its path or a full disk:
        never a raise. Then the record is kept in memory (`kept` reads it) and tried again each tick, and the machine room
        told once a daemon run. A hold that begins while it cannot be written takes a new epoch in memory, so each clock
        starts again under it, and a daemon restart that reads the old file (a full disk leaves it there, without the hold)
        meets an epoch none of its rows started under and starts them again too: late, never early."""
        try:
            await asyncio.to_thread(write_private, self.y.state / KEPT, json.dumps(k))
        except OSError as e:
            log.info("needs: the hold's record could not be written: %s", e)
            began, self.mem = k.get("held") and not (self.mem or {}).get("held"), dict(k)
            if began:                                    # the file holds no hold the memory does: never one epoch for both
                self.mem["epoch"] = uuid.uuid4().hex[:12]
            if "written" not in self.told:
                self.told.add("written")
                await self.say(words.NEED_HOLD_UNKEPT.format(name=KEPT, why=words.line(e.strerror or str(e), 80)))
            return False
        self.mem = None
        return True

    def run(self, now: float, k: dict[str, Any] | None) -> float | None:
        """`now` less every second the machine was held as the ticks saw it (KEPT, as `kept` read it): the checks clocks'
        own time, which stands still while held; None when the record cannot be read."""
        if k is None:
            return None
        return now - float(k.get("total") or 0) - (max(0.0, now - float(k.get("since") or now)) if k.get("held") else 0.0)

    def start(self, now: float, head: str) -> dict[str, Any]:
        """A head's two clocks started on its row: the clocks' time now, the epoch of the record it counts on and the head
        they belong to (`clocked`); nothing when the record cannot be read (the first tick that can read it starts them, `count`)."""
        k = self.kept()
        return {} if (run := self.run(now, k)) is None else {"seen": run, "reached": 0, "epoch": str((k or {}).get("epoch") or ""), "clocked": head}

    def count(self, r: dict[str, Any], now: float) -> tuple[float | None, dict[str, Any]]:
        """The clocks' time now for the need `r` and what its row needs to count on it: (None, {}) while the record cannot
        be read; (None, its clocks started again) when the record was written anew since they started (lost and found
        missing, or unreadable and rewritten: its `epoch` is not theirs) or the row's head is not the one they started on
        (`clocked`: one moved by a daemon that keeps no clocks, as after a rollback), so they run late, never early; else the
        time, and for a row from before the two clocks (or one a daemon that keeps none moved on) its `seen`, the epoch and
        its head: its since only when that is not past the clocks' time now (a record that has held nothing yet, as at the
        first deploy), else that time, since a wall-clock since runs ahead of the clocks by every hold the record holds and
        would start them early by its whole total; the true start lies at or before both, so either is late, never early."""
        k = self.kept()
        if (run := self.run(now, k)) is None or k is None:
            return None, {}
        epoch, head = str(k.get("epoch") or ""), str(r.get("head") or "")
        if "seen" not in r:
            return run, {"seen": min(float(r.get("since") or now), run), "epoch": epoch, "clocked": head}
        if str(r.get("epoch") or "") != epoch or str(r.get("clocked") or "") != head:
            log.info("needs: need %s of %s: the hold's record was written anew or its head is not its clocks', so they start again", r.get("n"), r.get("day"))
            return None, {"seen": run, "reached": run if r.get("checks") else 0, "epoch": epoch, "clocked": head}
        return run, {}

    async def turn(self) -> bool:
        """Held now, and a hold that begins or ends said once in the machine room: the turn kept first (KEPT), then said, so
        a daemon restart, or a line that could not be posted, never says it twice; an ending adds its length to the time held.
        A [needs] hold path that is refused (`refused`) is said once the same way, with why, kept as `refused` until the
        setting or its why changes; so is a folder that holds more than the hold file (hold.alone, kept as `unshown`): the
        pipeline still holds on the file, and a need worker started meanwhile is not shown it and does not wait on it."""
        now, on, k = self.now(), self.held(), self.kept()
        raw, why, apart = str(self.conf().get("hold") or ""), self.refused(), hold.alone(self.hold())
        marks = {"refused": f"{raw}\n{why}" if why else "", "unshown": f"{raw}\n{apart}" if apart else ""}
        notes = {"refused": refusal(raw, why) if why else "", "unshown": refusal(raw, apart, words.NEED_HOLD_UNSHOWN) if apart else ""}
        if k is None or (not k and self.lost()):         # unreadable, or gone after it was written: written anew as it is now,
            fresh = {"held": on, "since": now if on else 0, "total": 0.0, "epoch": uuid.uuid4().hex[:12], **marks}
            if await self.keep(fresh) and k is None and "read" not in self.told:      # no hold line (whether one was said
                self.told.add("read")                    # is not known), no clock counted on it; an unreadable one told once
                await self.say(words.NEED_HOLD_UNREAD.format(name=KEPT))
            for note in notes.values():                  # a refusal said once more at worst, never not at all
                if note:
                    await self.say(note)
            return on
        k = k or {"held": False, "since": 0, "total": 0.0, "epoch": uuid.uuid4().hex[:12], "refused": "", "unshown": ""}    # a first record
        new, lines = dict(k), []
        if on != bool(k.get("held")):
            total = float(k.get("total") or 0) + (0.0 if on else max(0.0, now - float(k.get("since") or now)))
            new.update({"held": on, "since": now if on else 0, "total": total})
            lines.append(words.NEED_HOLD_BEGIN if on else words.NEED_HOLD_END)
        told = [notes[x] for x in marks if marks[x] != str(k.get(x) or "") and notes[x]]
        new.update({x: m for x, m in marks.items() if m != str(k.get(x) or "")})
        if (new != k or self.mem is not None or not (self.y.state / KEPT).exists()) and not await self.keep(new):
            for note in told:                            # a refusal said even so: once more at worst, never not at all
                await self.say(note)
            return on
        for line in lines + told:
            await self.say(line)
        return on

    def lost(self) -> bool:
        """A need's clock started on a record of the hold (`epoch` on its row): one was written, so none there now is lost."""
        with contextlib.suppress(needs.Unreadable):
            return any("epoch" in r for r in needs.load(self.y.state))
        return True

    def account(self) -> str:
        return str(self.conf().get("account") or dict(self.y.conf.get("curate", {})).get("account") or "")

    def pool(self) -> list[Account]:
        """The accounts a need's worker may start on, in accounts.toml's order: [needs] account alone while it is set (at
        at_once 1 `account`, [curate] account too), else [needs] accounts, else every account."""
        c, wide = self.conf(), self.wide()
        pin = str(c.get("account") or "") if wide else self.account()
        names = [pin] if pin else [str(x) for x in got] if isinstance(got := c.get("accounts"), (list, tuple)) else None
        return [a for a in self.y.workers.accounts if names is None or a.name in names]

    def pick(self, role: str) -> str | None:
        """The account a need's worker (`role`: build, read, fix, fold) starts on, from its `pool`: each one not resting and
        under [needs] week_stop by its week as the status card reads it (Jobs.week; none read in the last half hour ranks last),
        ranked by its week and accounts.toml's order. Above [needs] at_once 1 the need workers on it now rank first, one an
        account, a second only under [needs] second_under, never a third; at 1 [workers] per_account's line holds a second, and
        `account` naming none of accounts.toml's is given as before, so its start says so. None when none fits, never one that
        rests (it would only die on its limit again): the start waits (`spare`)."""
        c, w, wide = self.conf(), self.y.workers, self.wide()
        order = [a.name for a in w.accounts]
        if not wide and (pin := self.account()) and pin not in order:
            return pin
        stop, second, now = float(c.get("week_stop") or 90), float(c.get("second_under") or 50), self.now()
        fits = []
        for a in self.pool():
            if w.cooldowns.until(a.name, now) is not None:
                continue
            pct = float(wk["pct"]) if (wk := self.y.jobs.week(a, now)) else None
            on = w.needs_on(a.name)
            if pct is not None and pct >= stop or wide and (on >= workers.NEED_MOST or on and (pct is None or pct >= second)):
                continue
            fits.append((on * wide, math.inf if pct is None else pct, order.index(a.name), a.name))
        return min(fits)[-1] if fits else None

    def opens(self) -> float | None:
        """When the soonest account of the `pool` opens for a need's worker: its rest's end, or its week's reset while it stands
        at [needs] week_stop; None when none says."""
        now, stop, ends = self.now(), float(self.conf().get("week_stop") or 90), []
        for a in self.pool():
            wk = self.y.jobs.week(a, now) or {}
            ends.append(self.y.workers.cooldowns.until(a.name, now) or (float(wk.get("resets") or 0) if float(wk.get("pct") or 0) >= stop else 0))
        return min((e for e in ends if e), default=None)

    async def rested(self, row: dict[str, Any], end: dict[str, Any]) -> dict[str, Any] | None:
        """A need worker that died on its account's limit (workers.limit): the account rests until the limit's reset, else
        by failures.toml's [cooldown], keyed as a room's quota failure keys it (a rate limit to the model it ran on), never
        to an end before the rest it has there already for that model (a room's or health's, to a weekly reset: kept), and
        the end is no verdict on the need (Yerkd.need_built, `ended`). {account, until} (workers.rested, the one rest of every
        worker's limit death); None for any other end."""
        now = self.now()
        try:
            if (hit := await asyncio.to_thread(workers.rested, row, end, self.y.workers.cooldowns, self.y.failures, now)) is None:
                return None
        except (OSError, ValueError):                    # its rest cannot be read or kept: the death counts, as before
            log.exception("needs: worker %s: its account's rest could not be kept", row["id"])
            return None
        log.info("needs: worker %s died on account %s's limit, resting it until %s", row["id"], hit["account"], words.day_clock(hit["until"], now))
        return hit

    async def launched(self, row: dict[str, Any]) -> str:
        """Workers' launch hook (Workers.launches, as jobs.py's launch_line), on every road to a unit: a need's worker launches
        on no account that rests (every rest counted, as `pick` reads it), whatever the order of ticks: a rest written while
        its start waited (the claim, the plug-ins, the hold, its account's line) by a room, health, another need worker or by
        hand. Resting: its words, so the worker is held back (no unit, Workers.held_back), and its need put back as a limit
        death puts it: a builder's queued with its tries as they were, a read's, a fix's or a fold's back to `pr` with a fix's
        count as it was (a start held at its own launch has not moved it yet: its caller takes it as `waits`); the next tick
        picks again. "" for every other worker and for one started by hand (`yerk needs build`: it goes where it goes)."""
        spec, wid = self.y.workers.launcher._spec(Path(str(row["staging"]))), str(row["id"])   # its launcher's read, as Workers.needy
        if not isinstance(job := spec.get("need"), dict) or spec.get("hand"):
            return ""
        try:
            if (until := self.y.workers.cooldowns.until(str(row["account"]), self.now())) is None:
                return ""
        except (OSError, ValueError):                    # its rest cannot be read: it launches, as before
            return ""
        day, n, role = str(job.get("day")), int(job.get("n") or 0), str(job.get("role") or "")
        if role:                                         # a read's, a fix's or a fold's: back to PR only once it is on the need
            back = await asyncio.to_thread(needs.update, self.y.memory, self.y.state, day, n, lambda r, rows: {
                "state": "pr", "worker": "", **({"fixes": max(0, int(r.get("fixes") or 0) - 1)} if role == "fix" else {})},
                lambda r: r.get("state") in ("reading", "fixing", "folding") and r.get("worker") == wid)
        else:                                            # a builder's: claimed (no worker yet) or on it
            back = await asyncio.to_thread(needs.update, self.y.memory, self.y.state, day, n, {"state": "queued", "worker": ""},
                                           lambda r: r.get("state") == "building" and str(r.get("worker") or "") in ("", wid))
        log.info("needs: worker %s not launched: account %s rests until %s; need %s %s %s", wid, row["account"],
                 words.day_clock(until, self.now()), day, n, "put back" if back and not needs.refused(back) else "left as it is")
        return words.NEED_RESTS.format(account=row["account"], at=words.short_when(until, self.now()))

    def hit(self, hit: dict[str, Any], role: str, **at: Any) -> str:
        """The machine room's line for a need whose worker hit its account's limit: the account, when it resets, and where the
        need goes, another account that has room now, else waiting until the soonest one opens (`opens`)."""
        now = self.now()
        goes = words.NEED_LIMIT_ON if self.pick(role) else words.NEED_LIMIT_WAITS.format(until=words.short_when(self.opens() or hit["until"], now))
        return (words.NEED_LIMIT_BUILD if role == "build" else words.NEED_LIMIT).format(
            account=hit["account"], at=words.short_when(hit["until"], now), goes=goes, **at)

    def most(self) -> int:
        """A need's workers at once on one account in the workers' own line (Workers.limit): above [needs] at_once 1 the pick's
        bound (workers.NEED_MOST), else 0, [workers] per_account as before."""
        return workers.NEED_MOST if self.wide() else 0

    async def spare(self, role: str) -> str | None:
        """`pick`, and when no account fits, one line in the machine room (said again only after an account fitted)."""
        if (a := self.pick(role)) is not None:
            self.told.discard("account")
            return a
        if "account" not in self.told:
            self.told.add("account")
            await self.say(words.NEED_NO_ACCOUNT)
        return None

    async def set(self, r: dict[str, Any], changes: dict[str, Any], *was: str) -> dict[str, Any] | None:
        """The need changed, only while it is still in one of the states `was` (when given); None when it did not change, as
        when the store could not be read (needs.refused)."""
        got = await asyncio.to_thread(needs.update, self.y.memory, self.y.state, str(r["day"]), int(r["n"]), changes,
                                      (lambda x: x.get("state") in was) if was else None)
        return None if needs.refused(got) else got

    async def say(self, line: str, more: str = "") -> None:
        """`line` in the machine room, the owner's alone (a machine room with people has it in the log); `more`, a second line of its
        own, whole beside it: an alert is cut at jobs.ALERT_MAX characters, unsaid."""
        await self.y.jobs.alert(None, line + more, 0, owners=True, **({"most": len(line + more)} if more else {}))
        log.info("%s", line + more)

    # the start, and the queue
    async def filed(self, r: dict[str, Any], room: str) -> None:
        """A new need (not folded, not again): its builder starts when none is in flight, else it is queued."""
        ab = words.line(str(r["ability"]), 80)
        if (busy := self.full(but=r)) or self.held():
            await self.set(r, {"state": "queued"}, "filed")
            return await self.say((words.NEED_QUEUED_FULL.format(n=needs.called(self.y.state, r), room=room, ability=ab, on=len(busy))
                                   if self.wide() else words.NEED_QUEUED.format(n=needs.called(self.y.state, r), room=room, ability=ab,
                                                                                 behind=needs.called(self.y.state, busy[0]))) if busy else
                                  words.NEED_QUEUED_HELD.format(n=needs.called(self.y.state, r), room=room, ability=ab))
        if self.pick("build") is None:                  # no account has room for its builder: queued, one line
            await self.set(r, {"state": "queued"}, "filed")
            await self.spare("build")
            return
        await self.say(words.NEED_STARTS.format(n=needs.called(self.y.state, r), room=room, ability=ab))
        await self.y.need_build({"day": r["day"], "n": r["n"]})

    async def next(self) -> None:
        """The oldest queued need starts when none is in flight and none waits on its checks, after a stuck need whose checks
        are all in and final is taken up first (`revive`): a queued one only when none was. The pick has no await in it, so
        two at once pick the same need and need_build's claim lets one start it; never under the tick's lock, since a worker
        that fails to launch runs the hooks (and so this) inside its start. Above [needs] at_once 1 it fills the road (`fill`)."""
        if self.wide():
            return await self.fill()
        if self.held() or self.flight():
            return
        if await self.revive() or not self.auto() or self.flight(starting=True):
            return
        q = sorted((r for r in needs.load(self.y.state) if r.get("state") == "queued"), key=lambda r: (str(r["day"]), int(r["n"])))
        if q and (await self.y.need_build({"day": q[0]["day"], "n": q[0]["n"]})).get("ok"):
            await self.say(words.NEED_STARTS.format(n=needs.called(self.y.state, q[0]), room=q[0]["asks"][0]["room"],
                                                    ability=words.line(str(q[0]["ability"]), 80)))

    async def fill(self) -> None:
        """[needs] at_once above 1: stuck needs whose checks came in taken up first (`revive`), then queued ones in the order
        (`key`) while the road has a slot, each through need_build's claim, so two callers never start one need twice; a need
        stuck or held shuts nothing. A need whose start did not answer ok is not tried again this round."""
        if self.held():
            return
        await self.revive()
        if not self.auto():
            return
        tried: set[tuple[str, int]] = set()
        while not self.held() and len(self.road()) < self.at_once():
            q = sorted((r for r in needs.load(self.y.state) if r.get("state") == "queued" and (str(r["day"]), int(r["n"])) not in tried), key=self.key)
            if not q:
                return
            tried.add((str(q[0]["day"]), int(q[0]["n"])))
            out = await self.y.need_build({"day": q[0]["day"], "n": q[0]["n"]})
            if out.get("ok"):
                await self.say(words.NEED_STARTS.format(n=needs.called(self.y.state, q[0]), room=q[0]["asks"][0]["room"],
                                                        ability=words.line(str(q[0]["ability"]), 80)))
            elif out.get("waits"):                       # no account has room for its builder: none would
                return

    async def pickup(self) -> None:
        """A need still filed with no `last` (no build came back) and no `worker` (need_build writes one on its claim, so no
        build ever started) is queued, oldest first, each said once; a filed one with `last` stays, a person's call, as held."""
        if not self.auto():
            return
        for r in sorted(needs.load(self.y.state), key=lambda r: (str(r["day"]), int(r["n"]))):
            if r.get("state") == "filed" and not r.get("last") and "worker" not in r and await self.set(r, {"state": "queued"}, "filed"):
                await self.say(words.NEED_PICKED_UP.format(n=r["n"], day=r["day"], room=r["asks"][0]["room"], ability=words.line(str(r["ability"]), 80)))

    async def again(self, day: str, n: int) -> None:
        """A failed builder's second start (Yerkd.need_built), queued instead while the machine is held: the queue starts it
        on the first tick after the hold ends. Above [needs] at_once 1 queued too while the road is full or no account has room."""
        full = self.wide() and bool(self.full({"day": day, "n": n}))      # above at_once 1 it goes through the road's count
        if not self.held() and not full and not (await self.y.need_build({"day": day, "n": n})).get("waits"):
            return
        await asyncio.to_thread(needs.update, self.y.memory, self.y.state, day, n, {"state": "queued", "worker": ""},
                                lambda x: x.get("state") == "filed")

    def begin(self) -> None:
        """The daemon's start, before any of its tasks: a need left building with no worker (need_build's claim, the daemon
        gone before the start answered) is queued again, so the queue starts it; building is in flight, so it held the queue
        for good. One building with a worker is left alone: its end comes through workers.reattach. A store that cannot be
        read is left as it is: the first tick says so."""
        try:
            rows = needs.load(self.y.state)
        except needs.Unreadable:
            return
        for r in rows:
            if r.get("state") == "building" and not r.get("worker") and needs.update(
                    self.y.memory, self.y.state, str(r["day"]), int(r["n"]), {"state": "queued"},
                    lambda x: x.get("state") == "building" and not x.get("worker")):
                log.info("needs: need %s of %s was claimed and its builder never started, so it is queued again", r["n"], r["day"])

    async def stop(self, r: dict[str, Any], state: str, why: str, deeper: dict[str, Any] | None = None, on: str = "") -> None:
        """Held (a person decides) or stuck, with why; the next queued need starts. `deeper` is the row's own field of a need
        that waits for the deeper check (`waits`), so a program finds those; any other stop clears one an earlier hold left. With a
        rehearsal in it the why is said whole, past an alert's cut (`say`).
        `on` is a stuck need's wait on its checks (ON, `waiting`), cleared the same way."""
        k = self.kept() if on else None                  # a wait on its checks: when, in the clocks' time, for its bound (`release`)
        at = {} if (run := self.run(self.now(), k)) is None else {"stuck_at": run, "epoch": str((k or {}).get("epoch") or "")}
        await self.set(r, {"state": state, "why": why, "worker": "", **({"deeper": deeper or {}} if deeper or r.get("deeper") else {}),
                           **({"on": on} if on or r.get("on") else {}), **({"owed": []} if r.get("owed") else {}), **at,
                           **({"landing": 0} if self.wide() or r.get("landing") else {})})
        more = why if (deeper or {}).get("run") else ""
        await self.say((words.NEED_HELD if state == "held" else words.NEED_STUCK).format(
            n=needs.called(self.y.state, r), ability=words.line(str(r["ability"]), 80), why="" if more else why), more)
        await self.next()

    # the watch
    async def watch(self, every: float = EVERY) -> None:
        while True:
            await asyncio.sleep(every)
            await self.tick()

    async def tick(self) -> None:
        async with self.lock:
            try:
                with hold.once():                        # the hold's folder listed once a tick: every use in it agrees
                    await self._tick()
            except Exception:
                log.exception("needs: the pipeline's tick failed")

    async def _tick(self) -> None:
        try:                                             # unknown, never empty: no step runs, and it is said once
            rows = needs.load(self.y.state)
        except needs.Unreadable as e:
            if not self.unread:
                await self.say(str(e))
            self.unread = True
            return
        self.unread = False
        held = await self.turn()
        tok = await asyncio.to_thread(github.token, self.y.private)
        repo = await asyncio.to_thread(github.slug, REPO, str(self.conf().get("repo") or "")) if tok else ""
        for r in rows:
            if r.get("state") == "pr" and r.get("owed"):  # a fix the hold kept, or one whose start failed: its first tick not held
                if not held and (str(r["day"]), int(r["n"])) not in self.fixing:
                    await self.fix(r, *(str(x) for x in list(r["owed"])[:2]))
            elif r.get("state") in ("built", "pr"):
                await self.checked(r, tok, repo)
            elif r.get("state") == "rehearsing":
                await self.rehearsal(r, held)
            elif r.get("state") == "ready" and r.get("pr") and tok and repo:   # waiting its turn: read only for a person's merge
                await self.waited(r, tok, repo)
            elif r.get("state") in ("merged", "deploying") and r.get("merged_at"):
                await self.ship(r, tok)
        await self.riders()                              # a stop between a need's live and its riders' loses neither
        await self.release(tok, repo)
        await self.land()
        await self.pickup()
        await self.next()
        await self.line()

    async def release(self, tok: str = "", repo: str = "") -> None:
        """A need waiting on its checks (`waiting`) keeps the queue shut for at most [needs] reach_minutes of the clocks' time
        (not held) after it was stuck: past that it lets the queue go, said once with why, and `late` still takes it up once
        its checks come. Its own checks are read first (as `late` reads them), so one whose checks are all in is never let
        go, whether or not another need is in flight: `late` takes it up now, or once that need leaves flight (`revive`),
        and says so then. Its pull request is read too: one a person merged meanwhile takes `checked`'s merged road, never
        a let-go saying its checks will come. The let-go line says the queue opens only when no other need still keeps it
        shut, else it names that one, whose own end opens it. One stuck so before the bound, or whose record of the hold was
        written anew since, counts from now; nothing counts while the record cannot be read. Above [needs] at_once 1 a need
        waiting on its checks shuts nothing, so nothing is let go (`fill`, `late`)."""
        if self.wide():
            return
        k, now = self.kept(), self.now()
        if (run := self.run(now, k)) is None or k is None:
            return
        epoch, bound = str(k.get("epoch") or ""), hold.minutes(self.conf().get("reach_minutes"), REACH) * 60
        for r in needs.load(self.y.state):
            if not waiting(r):
                continue
            if "stuck_at" not in r or str(r.get("epoch") or "") != epoch:
                await self.set(r, {"stuck_at": run, "epoch": epoch}, "stuck")
            elif run - float(r["stuck_at"]) > bound:
                if tok and repo and r.get("pr") and r.get("head") and self.final(c := await asyncio.to_thread(github.checks, repo, str(r["head"]), tok)):
                    await self.late(r, tok, repo, c)     # its checks are all in: it goes on, now or once the need in
                    continue                             # flight leaves, and is never let go
                if tok and repo and r.get("pr") and (p := await asyncio.to_thread(github.pull, repo, int(r["pr"]), tok))["ok"] and p["merged"]:
                    if (why := await self.lands(r)):     # merged by a person meanwhile: checked's road, the deploy and live
                        await self.stop(r, "held", f"PR {r['pr']} was merged by a person; {why}")
                    elif await self.set(r, {"state": "merged", "merged_at": now, "merge": p.get("sha") or "", "on": ""}, "stuck"):
                        await self.say(self.merged(r))
                    continue
                if not await self.set(r, {"on": ""}, "stuck"):
                    continue
                shut = sorted(self.flight(starting=True, but=r), key=lambda x: (str(x["day"]), int(x["n"])))
                said = dict(n=needs.called(self.y.state, r), span=words.span(run - float(r["stuck_at"])),
                            why=words.line(str(r.get("why") or "").splitlines()[0] if r.get("why") else "", 160))
                await self.say(words.NEED_LET_GO_BEHIND.format(**said, other=needs.called(self.y.state, shut[0])) if shut
                               else words.NEED_LET_GO.format(**said))

    async def checked(self, r: dict[str, Any], tok: str, repo: str) -> None:
        if not (tok and repo):
            if not r.get("told"):                        # said once a need: the merge is a person's, as before
                await self.set(r, {"told": 1})
                await self.say(words.NEED_NO_TOKEN.format(n=needs.called(self.y.state, r)))
            return
        now, since = self.now(), float(r.get("since") or self.now())
        if r["state"] == "built":
            p = await asyncio.to_thread(github.pr_for, repo, str(r.get("branch")), tok)
            if p["ok"] and p["number"]:
                await self.set(r, {"state": "pr", "pr": p["number"], "head": p["head"], "since": now, **self.start(now, str(p["head"])), "checks": {}}, "built")
                await self.say(words.NEED_SEEN.format(n=needs.called(self.y.state, r), pr=p["number"]))
            elif now - since > NO_PR:
                await self.stop(r, "stuck", f"no pull request seen from {r.get('branch')} in {words.span(NO_PR)}")
            return
        p = await asyncio.to_thread(github.pull, repo, int(r["pr"]), tok)
        if not p["ok"]:
            return log.info("needs: PR %s: %s", r["pr"], p["error"])
        if p["merged"]:                                  # merged by a person meanwhile: its plug-ins land, the deploy and live follow
            return await self.hand(r, p, now, "pr")
        if p["head"] != r.get("head"):                   # a new head (a fix commit): both its clocks start again
            r = await self.set(r, {"head": p["head"], "since": now, **self.start(now, str(p["head"])), "checks": {}}, "pr") or r
            since = now
        c = await asyncio.to_thread(github.checks, repo, str(r["head"]), tok)
        if not c["ok"]:
            return log.info("needs: PR %s checks: %s", r["pr"], c["error"])
        ctx: dict[str, list[str]] = c["contexts"]
        run, fresh = self.count(r, now)                  # None: not counted this tick (the hold's record lost or unreadable)
        r = {**r, **fresh}
        seen = float(r.get("seen") or since)             # a row from before the two clocks: its since
        reached = float(r.get("reached") or 0) or (seen if r.get("checks") else 0.0) or ((run or 0.0) if ctx else 0.0)
        if ctx != r.get("checks") or reached != float(r.get("reached") or 0) or fresh:   # the first status seen: the checks clock starts
            r = await self.set(r, {**fresh, "checks": ctx, "reached": reached}, "pr") or r
        if (red := {k: v for k, v in ctx.items() if v[0] in RED}):
            k = int(r.get("fixes") or 0)
            await self.fix(r, "\n".join(f"- {k}: {s} ({d})" for k, (s, d) in sorted(red.items())),
                           f"checks red after {k} fix{'es' * (k != 1)}: {', '.join(sorted(red))}")
        elif len(ctx) >= int(self.conf().get("contexts") or 7) and all(v[0] == "success" for v in ctx.values()):
            if self.wide() and r.get("landing") and r.get("read_head") and await asyncio.to_thread(self.carry, r):
                return await self.merge(r)               # its fold left the need's own lines as read: the read's verdict stands
            await self.read(r)
        elif run is None:                                # nothing counted this tick: no need stuck on a clock
            return
        elif not reached and run - seen > self.reach(r, seen) * 60:   # the box never reached it
            await self.stop(r, "stuck", words.NEED_REACH_NEVER.format(head=str(r["head"])[:7], span=words.span(run - seen)), on="reach")
        elif reached and run - reached > float(self.conf().get("checks_minutes") or 40) * 60:     # the final ones counted, the pending named
            wait = ", ".join(sorted(k for k, v in ctx.items() if v[0] not in ("success", *RED)))
            await self.stop(r, "stuck", words.NEED_CHECKS_NEVER.format(
                final=sum(v[0] in ("success", *RED) for v in ctx.values()), of=int(self.conf().get("contexts") or 7),
                span=words.span(run - reached), head=str(r["head"])[:7]) + words.NEED_CHECKS_PENDING.format(names=wait) * bool(wait), on="checks")

    def reach(self, r: dict[str, Any], seen: float) -> float:
        """[needs] reach_minutes for the head of `r`, first seen at `seen`; above at_once 1, times one more than this pipeline's
        heads seen before it that have no status yet (on a PR, or stuck waiting on them), since the box's CI reaches one head at a time."""
        m = hold.minutes(self.conf().get("reach_minutes"), REACH)
        if not self.wide():
            return m
        return m * (1 + sum(1 for x in needs.load(self.y.state) if (x.get("state") == "pr" or waiting(x)) and (x["day"], x["n"]) != (r["day"], r["n"])
                            and not x.get("checks") and not float(x.get("reached") or 0) and float(x.get("seen") or x.get("since") or 0) < seen))

    async def revive(self) -> bool:
        """Each stuck need with a PR, oldest first, taken up when its head's checks are all in and final (`late`): True when
        one was, so no queued need starts before it (next). Above [needs] at_once 1, each such one while the road has a slot."""
        tok = await asyncio.to_thread(github.token, self.y.private)
        repo = await asyncio.to_thread(github.slug, REPO, str(self.conf().get("repo") or "")) if tok else ""
        took = False
        for r in sorted(needs.load(self.y.state), key=lambda r: (str(r["day"]), int(r["n"]))) if tok and repo else ():
            if self.wide() and len(self.road()) >= self.at_once():
                break
            if r.get("state") == "stuck" and r.get("pr") and r.get("head") and await self.late(r, tok, repo):
                if not self.wide():
                    return True
                took = True
        return took

    def final(self, c: dict[str, Any]) -> bool:
        """A head's checks as github.checks gave them are all in ([needs] contexts) and each final (success or red)."""
        ctx: dict[str, list[str]] = c.get("contexts") or {}
        return bool(c.get("ok")) and len(ctx) >= int(self.conf().get("contexts") or 7) and all(v[0] in ("success", *RED) for v in ctx.values())

    async def late(self, r: dict[str, Any], tok: str, repo: str, c: dict[str, Any] | None = None) -> bool:
        """A stuck need with a PR whose head's checks have all come in since, each final: PR again (True), and the next tick
        reads it as any other, green the cold read and red a fix (2026-11-09: need 81 sat stuck with all seven green). Only
        when no other need is in flight, the queue's own test (two in flight edit the same lines of the same bookkeeping
        files) and never counting this need, read before the checks and again after them, since a need can start while they
        are read; until then it stays stuck and says nothing more. `c`: its checks as the caller just read them (`release`).
        Above [needs] at_once 1 it goes on whatever else is in flight, and a head behind main is folded at its turn to land (`land`)."""
        wide = self.wide()
        if not wide and self.flight(but=r):
            return False
        c = c if c is not None else await asyncio.to_thread(github.checks, repo, str(r["head"]), tok)
        ctx: dict[str, list[str]] = c.get("contexts") or {}
        if self.final(c) and (wide or not self.flight(but=r)):
            owed = [words.NEED_FOLD, words.NEED_FOLD_HELD] if not wide and await asyncio.to_thread(self.behind, r) else []
            r = await self.set(r, {"state": "pr", "checks": ctx, **({"owed": owed} if owed else {})}, "stuck") or {**r, "state": "pr", "owed": owed}
            if not owed or int(r.get("fixes") or 0) < int(self.conf().get("fix_cap") or 2):     # spent: only the held line
                await self.say(words.NEED_LATE.format(n=needs.called(self.y.state, r), pr=r["pr"]))
            if owed:                                     # main moved while it waited: folded in before its cold read, owed
                await self.fix(r, *owed)                 # on the row with its PR, so a hold or a raise leaves it for a tick
            return True
        return False

    def behind(self, r: dict[str, Any]) -> bool:
        """The need's head does not hold origin/main, read by git in the daemon's own tree with no fetch, as `waits` reads; a
        head git cannot read is not taken as behind, so its cold read reads it against main as any other."""
        head = str(r.get("head") or "")
        return bool(SHA.fullmatch(head)) and needs.git(self.tree, "merge-base", "--is-ancestor", BASE, head).returncode == 1

    async def heads(self, r: dict[str, Any]) -> dict[str, dict[str, str]]:
        """The need's plug-in branches as they stand: need-DAY-N, the name its briefs give, in each plug-in repository the
        rooms run or the need names, ahead of its base."""
        known = {**await asyncio.to_thread(needs.plugins, self.y.room_confs, REPO), **dict(r.get("plugins") or {})}
        return await asyncio.to_thread(needs.ahead, known, f"need-{r['day']}-{r['n']}")

    async def lands(self, r: dict[str, Any], dry: bool = False) -> str:
        """Each plug-in branch the need carries landed (needs.land), or only checked; each why, else ""."""
        return "; ".join([w for k, p in dict(r.get("plugins") or {}).items() if (w := await asyncio.to_thread(needs.land, k, p, dry))])

    def waits(self, r: dict[str, Any]) -> dict[str, Any]:
        """What of the list in force the need's change touches, {} when nothing: [needs] sensitive, else SENSITIVE, the running
        daemon's and never the PR's tree, so a change cannot loosen the list that judges it ([] is none, and nothing is read).
        Every need is judged alike, whoever built it, on the head its cold read read and the merge's sha guard holds: the paths
        it changes against its merge base with origin/main, read by git in the daemon's own tree with no fetch (a rename is
        both its paths), and each branch it carries in a listed plug-in. A change git cannot read waits, never taken as safe."""
        listed = s if isinstance(s := self.conf().get("sensitive", SENSITIVE), (list, tuple)) else SENSITIVE
        if not (entries := [str(e).strip().removeprefix("./").strip("/") for e in listed]):
            return {}
        head, plugs = str(r.get("head") or ""), [k for k in dict(r.get("plugins") or {}) if f"plugin:{k}" in entries]
        p = needs.git(self.tree, "diff", "--name-only", "--no-renames", "-z", f"{BASE}...{head}", "--") if SHA.fullmatch(head) else None
        if p is None or p.returncode:                    # git's own words, each sha as its short form, so they wrap at phone width
            why = re.sub(r"[0-9a-f]{40,64}", lambda m: m[0][:7], words.no_paths(p.stderr)) if p is not None else "its PR's head is no commit"
            return {"head": head, "paths": [], "plugins": plugs, "unread": words.line(why.removeprefix("fatal: "), 120) or "git gave no reason"}
        paths = [x for x in p.stdout.split("\0") if x and any(x == e or x.startswith(f"{e}/") for e in entries if e)]
        return {"head": head, "paths": paths, "plugins": plugs} if paths or plugs else {}

    async def worker(self, r: dict[str, Any], role: str, brief: str, tasks: list[str]) -> dict[str, Any]:
        """A cold read's, a fix's or a fold's worker on its account (`spare`); none fits: {"ok": False, "waits": True}, nothing started."""
        if (acct := await self.spare(role)) is None:
            return {"ok": False, "waits": True}
        out = dict(await self.y.workers.start(self.room(), brief, account=acct, cap_minutes=READ_CAP, tasks=tasks,
                                              more={"need": {"day": r["day"], "n": r["n"], "role": role}}))
        return {"ok": False, "waits": True, "error": out["held"]} if out.get("held") else out   # its account rests now (`launched`)

    async def fix(self, r: dict[str, Any], what: str, held: str) -> None:
        """A fix worker for `what` while the need's fixes are under [needs] fix_cap, else held with `held`."""
        k, cap = int(r.get("fixes") or 0), int(self.conf().get("fix_cap") or 2)
        if k >= cap:
            return await self.stop(r, "held", held)
        owes = r.get("state") in ("reading", "rehearsing")
        if self.held():                                  # red checks wait for the next tick; a cold read's fix first is owed, as a rehearsal's:
            if owes:                                     # PR again with `owed`, one write, so main's own code reads a PR to check
                await self.set(r, {"state": "pr", "worker": "", "owed": [what, held]}, "reading", "rehearsing")
            return
        key = (str(r["day"]), int(r["n"]))
        if key in self.fixing:                           # its start is under way (late's, or the tick's): one worker
            return
        self.fixing.add(key)
        try:
            found, plugs = await asyncio.to_thread(needs.plugins, self.y.room_confs, REPO), await self.heads(r)
            with hold.once():                            # the brief's waiter and its unit's bind from one listing
                out = await self.worker(r, "fix", needs.fix_brief({**r, "plugins": plugs}, REPO, str(self.conf().get("pr_check") or ""), what,
                                                                  found, self.waiter(r)),
                                        ["reproduce it", "fix it in a new commit", "the checks green", "REPORT.md"])
            if out.get("waits"):                         # no account has room: a cold read's fix first is owed, red checks wait
                if owes:
                    await self.set(r, {"state": "pr", "worker": "", "owed": [what, held]}, "reading", "rehearsing")
                return
            if not out.get("ok"):
                return await self.stop(r, "held", f"the fix worker did not start: {out.get('error')}")
            await self.set(r, {"state": "fixing", "fixes": k + 1, "fix_cap": cap, "worker": out["id"], "owed": []})
        finally:
            self.fixing.discard(key)
        await self.say(words.NEED_FIXING.format(n=needs.called(self.y.state, r), pr=r["pr"], k=k + 1, cap=cap, why=words.line(what.splitlines()[0], 120)))

    async def read(self, r: dict[str, Any]) -> None:
        if self.held():                                  # the machine is held: the first tick after it reads the checks again
            return
        r = await self.set(r, {"plugins": await self.heads(r)}) or r          # what the read reads is what the merge lands
        names = self.minutes() > 0 and bool(await asyncio.to_thread(self.waits, r))      # it names the command of a change on the list
        with hold.once():                                # the brief's waiter and its unit's bind from one listing
            out = await self.worker(r, "read", needs.read_brief(r, REPO, str(self.conf().get("pr_check") or ""), wait=self.waiter(r), rehearse=names),
                                    ["worktree at the head", "the diff read against main", "the checks run", "REPORT.md: the verdict"])
        if out.get("waits"):                             # no account has room: the next tick reads its checks again
            return
        if not out.get("ok"):
            return await self.stop(r, "held", f"the cold read did not start: {out.get('error')}")
        await self.set(r, {"state": "reading", "worker": out["id"]})
        await self.say(words.NEED_READING.format(n=needs.called(self.y.state, r), pr=r["pr"]))

    async def ended(self, row: dict[str, Any], end: dict[str, Any], role: str, day: str, n: int, hit: dict[str, Any] | None = None) -> bool:
        """A cold read's, a fix worker's or a fold worker's end (Yerkd.need_built hands it here): the need's next step from its first line. Its
        note first: no line is made when the need is gone or another worker's, and every road past that says one. One that died
        on its account's limit (`hit`, `rested`) is no verdict, as one cut off is not."""
        r = needs.find(needs.load(self.y.state), day, n)
        mine = r is not None and r.get("worker") == row["id"]
        self.y.ledger.worker_set(str(row["id"]), relay="skipped",
                                 relay_note=(words.LINE_POSTED if mine else words.LINE_NONE).format(what=f"need {role}"))
        if r is None or not mine:
            return True
        if workers.cut_off(end) or hit:                  # no verdict: PR again, a fix's count as it was, the next tick again
            back = {"fixes": max(0, int(r.get("fixes") or 0) - 1)} if role == "fix" else {}
            await self.set(r, {"state": "pr", "worker": "", **back}, "reading", "fixing", "folding")
            at = {"n": needs.called(self.y.state, r), "pr": r["pr"], "what": words.NEED_CUT_WHAT[role]}
            await self.say(self.hit(hit, role, **at) if hit else words.NEED_CUT.format(**at))
            return True
        first, how = workers.first_line(Path(row["report"])), workers.settled_state(row, workers.tasks_of(Path(row["tasks"])), end)[1]
        verdict, _, why = first.partition(":")
        verdict, why = verdict.strip().strip("`*").lower(), why.strip() or how
        if role == "read" and verdict == "merge":
            await self.merge(r, workers.second_line(Path(row["report"])))
        elif role == "read" and verdict == "fix first":
            k = int(r.get("fixes") or 0)
            await self.fix(r, why, f"the cold read said fix first after {k} fix{'es' * (k != 1)}: {why}")
        elif role == "read":
            await self.stop(r, "held", f"the cold read was unsure: {why}" if verdict == "unsure" else f"the cold read gave no verdict: {how}")
        elif role == "fold" and verdict == "fixed":      # PR again on the land line with its new head: its checks, then the carry
            await self.set(r, {"state": "pr", "worker": ""}, "folding")
            await self.say(words.NEED_FOLDED.format(n=needs.called(self.y.state, r), pr=r["pr"]))
        elif role == "fold":
            await self.stop(r, "held", f"the fold worker could not: {why}" if verdict == "cannot" else f"the fold worker {how}")
        elif verdict == "fixed":
            await self.set(r, {"state": "pr", "worker": ""}, "fixing")
            await self.say(words.NEED_FIXED.format(n=needs.called(self.y.state, r), pr=r["pr"]))
        else:
            await self.stop(r, "held", f"the fix worker could not: {why}" if verdict == "cannot" else f"the fix worker {how}")
        return True

    async def merge(self, r: dict[str, Any], second: str = "") -> None:
        """`second`: the cold read's second line, for a change that is rehearsed (`rehearse`)."""
        tok = await asyncio.to_thread(github.token, self.y.private)
        repo = await asyncio.to_thread(github.slug, REPO, str(self.conf().get("repo") or "")) if tok else ""
        if not (tok and repo):
            return await self.stop(r, "held", "the cold read said merge; no GitHub token, so a person merges")
        if (wait := await asyncio.to_thread(self.waits, r)):   # it touches the [needs] sensitive list: nothing merged or landed
            return await self.rehearse(r, wait, second)
        if (why := await self.lands(r, dry=True)):          # a plug-in that cannot land: nothing merged, a person decides
            return await self.stop(r, "held", f"the cold read said merge; {why}")
        if self.wide() and (not r.get("landing") or self.paused() or self.landed(but=r)):
            return await self.ready(r)                   # its turn to land merges it (`land`), one at a time, the one ahead live
        if self.wide() and await asyncio.to_thread(self.behind, r):
            return await self.fold(r)                    # main moved since: folded in first, never a refused merge
        m = await asyncio.to_thread(github.merge, repo, int(r["pr"]), str(r["head"]), tok)
        if m["ok"] and (why := await self.lands(r)):
            return await self.stop(r, "held", f"PR {r['pr']} merged; {why}")
        if m["ok"]:
            await self.set(r, {"state": "merged", "merged_at": self.now(), "merge": m["sha"], "worker": "", **({"landing": 0} if r.get("landing") else {})})
            return await self.say(self.merged(r))
        if m.get("code") == 409:                         # the head moved under the read: its checks and a read again
            await self.set(r, {"state": "pr", "worker": ""})
            return await self.say(words.NEED_FIXED.format(n=needs.called(self.y.state, r), pr=r["pr"]))
        if r.get("landing") and (p := await asyncio.to_thread(github.pull, repo, int(r["pr"]), tok))["ok"] and p["merged"]:
            return await self.hand(r, p, self.now())     # at its turn, a person merged it first: the merged road, never held
        await self.stop(r, "held", f"the merge was refused: {m['error']}")

    # the rehearsal (rehearse.py): a change on the list run for real over this install, every write thrown away, before a person reads it
    def minutes(self) -> float:
        """[needs] rehearse_minutes, a day at most; at 0 nothing is rehearsed, the road as it was."""
        return min(hold.minutes(self.conf().get("rehearse_minutes"), REHEARSE), 1440.0)

    def rehearses(self) -> bool:
        """A change on the list is rehearsed on this install, so a builder's brief asks for the command it would pick."""
        return self.auto() and self.minutes() > 0 and self.conf().get("sensitive") != []

    async def rehearse(self, r: dict[str, Any], wait: dict[str, Any], second: str) -> None:
        """The cold read said merge of a change on the list (`wait`, `waits`): `rehearsing` with the command its second line names, which
        the next tick starts (`rehearsal`); with none to run, held for the deeper check at once and said `not rehearsed`."""
        if not self.minutes():
            return await self.stop(r, "held", deeper_why(wait), wait)
        command, why = needs.rehearsal(second)
        if "unread" in wait or why:                      # what git cannot read here a rehearsal cannot run either
            return await self.unrehearsed(r, {"wait": wait}, why or words.NEED_REHEARSAL_GIT)
        await self.set(r, {"state": "rehearsing", "worker": "", "rehearsal": {"command": command, "wait": wait},
                           **({"landing": 0} if r.get("landing") else {})})

    async def unrehearsed(self, r: dict[str, Any], run: dict[str, Any], why: str) -> None:
        """Held for the deeper check with why nothing was rehearsed, a path in it by its last name: no word on the change."""
        w = {**run["wait"], "run": {"not": words.line(words.no_paths(why), 200), **({"command": shlex.join(run["command"]), "file": run.get("file", "")} if "command" in run else {})}}
        await self.stop(r, "held", deeper_why(w), w)

    async def rehearsal(self, r: dict[str, Any], held: bool) -> None:
        """A tick on a need in `rehearsing`. Its unit gone: its end read off its file (`rehearsed`), one cut off by a stop nobody asked
        for started once more, and one that failed followed by the same command by main's own code: the row keeps the change's run as
        `own` and the sha origin/main has then as `main`, and its unit, file and tries are main's run's from there (`compared`). None
        started yet: started, unless the machine is held, a deploy runs (the installed code changes under it; one begun by hand has its
        ledger row, as `ship` reads it) or another rehearsal goes. The unit and its file are on the row before systemd is asked, so a
        daemon that stops between the two finds a unit that is gone, and never starts two."""
        run, up = dict(r.get("rehearsal") or {}), await asyncio.to_thread(self.units.running, REHEARSAL)
        if up is None or run.get("unit") in up:          # nobody can say, or it goes on
            return
        if run.get("unit"):
            end = await asyncio.to_thread(rehearse.outcome, Path(run["file"]), float(run["at"]), float(run["cap"]))
            if not (cut := end["how"] == "cut" and int(run["tries"]) < 2):
                if "own" in run:
                    return await self.compared(r, run, end)
                if end["how"] in ("cut", "not run") or end.get("exit") == 0:
                    return await self.rehearsed(r, run, end)
                sha = await asyncio.to_thread(needs.git, self.tree, "rev-parse", "--verify", "-q", f"{BASE}^{{commit}}")      # unread: its name, refused there
                run |= {"own": {k: run[k] for k in ("file", "at", "cap")}, "main": sha.stdout.strip() or BASE, "tries": 0}
            run["unit"] = ""
            if await self.set(r, {"rehearsal": run}, "rehearsing") is None:
                return
            if cut:
                await self.say(words.NEED_CUT.format(n=needs.called(self.y.state, r), pr=r["pr"], what=words.NEED_CUT_WHAT["rehearsal"]))
        if not (minutes := self.minutes()):              # turned off since: the hold as it was, or no run of main's to tell a failed one by
            return await (self.compared(r, run, {"how": "not run"}) if "own" in run else self.stop(r, "held", deeper_why(run["wait"]), run["wait"]))
        if (held or up or await asyncio.to_thread(self.units.running) != set()
                or any(d.get("outcome") == "begun" for d in self.y.ledger.deploys(self.now() - 7200))):
            return
        uid = uuid.uuid4().hex[:6]
        file = self.y.state / rehearse.FOLDER / f"need-{r['day']}-{r['n']}-{uid}.txt"
        run |= {"unit": f"{REHEARSAL}{uid}", "file": str(file), "at": self.now(), "tries": int(run.get("tries") or 0) + 1,
                "cap": run["own"]["cap"] if "own" in run else max(1, int(minutes * 60))}      # main's run gets the time the change's had
        if await self.set(r, {"rehearsal": run}, "rehearsing") is None:
            return
        try:
            file.parent.mkdir(mode=0o700, exist_ok=True)
            write_private(file, "")                      # 0600 before systemd appends to it
            why = await asyncio.to_thread(self.units.start, self.rehearsal_argv(r, run))
        except (OSError, subprocess.SubprocessError) as e:
            why = str(e)
        if why:
            return await (self.compared(r, run, {"how": "not run"}) if "own" in run else
                          self.unrehearsed(r, run, words.NEED_REHEARSAL_START.format(why=words.line(why, 160))))
        await self.say((words.NEED_REHEARSING_MAIN if "own" in run else words.NEED_REHEARSING).format(
            n=needs.called(self.y.state, r), pr=r["pr"], command=words.line(shlex.join(run["command"]), 120)))

    def rehearsal_argv(self, r: dict[str, Any], run: dict[str, Any]) -> list[str]:
        """The rehearsal's unit: `yerk rehearse HEAD -- COMMAND` on the daemon's layer (main's sha for HEAD in main's run, and nothing else
        of it differs), the command an argument list no shell reads, at a low priority under the workers' memory ceiling, all it prints
        appended to its file. systemd ends it at the cap: a TERM to `yerk rehearse` alone, which ends its sandbox and clears its layer;
        and writes how it ended as the file's last line."""
        props = [f"RuntimeMaxSec={run['cap']}", "KillMode=mixed", "TimeoutStopSec=90", "Nice=10", "IOSchedulingClass=idle", f"MemoryMax={workers.MEMORY_MAX}",
                 "MemorySwapMax=0", "OOMPolicy=continue", f"StandardOutput=append:{run['file']}", f"StandardError=append:{run['file']}",
                 # ":" and nothing doubled: systemd writes a $$ down as $$$$ in its own copy, which it reads back at any daemon-reload
                 f"ExecStopPost=:{shlex.join(['/bin/sh', '-c', rehearse.ENDS, run['file']])}"]
        return ["systemd-run", "--user", "--unit", run["unit"], "--collect", "--quiet", "--working-directory", str(REPO), "--description",
                f"Yerk AI rehearsal, need {r['n']} of {r['day']}" + ", main's own code" * ("own" in run),
                *(x for p in props for x in ("-p", p)), f"--setenv=PATH={os.environ.get('PATH', '/usr/bin:/bin')}",
                "--", str(Path(sys.executable).parent / "yerk"), "rehearse", str(run["main"] if "own" in run else r["head"]), "--private", str(self.y.private), "--state", str(self.y.state),
                "--", *run["command"]]

    async def rehearsed(self, r: dict[str, Any], run: dict[str, Any], end: dict[str, Any]) -> None:
        """What the end of the change's own run does (`rehearse.outcome`) where main's run does not follow it: exit 0 is held for the
        deeper check with the run ahead of its why; nothing ran, or cut off twice, is held with that and no word on the change."""
        if end["how"] in ("cut", "not run"):
            return await self.unrehearsed(r, run, words.NEED_REHEARSAL_CUT if end["how"] == "cut" else end["why"])
        w = {**run["wait"], "run": {"command": shlex.join(run["command"]), **{k: end[k] for k in ("exit", "seconds", "files")}, "file": run["file"]}}
        await self.stop(r, "held", deeper_why(w), w)

    async def compared(self, r: dict[str, Any], run: dict[str, Any], end: dict[str, Any]) -> None:
        """What the end of main's run does (`end`; "not run" when none started) after the change's own (`own`) failed. Main ends so too, with
        the same exit or at the cap as well, and has each traceback of the change's (`bare`): held for the deeper check as after exit 0, since
        what an install does to any code is no word on the change. Main ends otherwise, or its run did not end: a fix worker, told both. What
        the change's run printed is gone meanwhile, as an erase takes it: held, with nothing to compare."""
        own, k = run["own"], int(r.get("fixes") or 0)
        first = await asyncio.to_thread(rehearse.outcome, Path(own["file"]), float(own["at"]), float(own["cap"]))
        if first["how"] == "cut":
            return await self.unrehearsed(r, run, words.NEED_REHEARSAL_LOST)
        ours = await asyncio.to_thread(self.traces, Path(own["file"]), str(r["head"]))
        mains = await asyncio.to_thread(self.traces, Path(run["file"]), run["main"]) if end["how"] in ("ran", "cap") else {}
        how, so, theirs = how_ended(first, own["cap"]), how_ended(end, run["cap"]), frozenset(map(bare, mains))
        if how == so and {*map(bare, ours)} <= theirs:
            did = {x: first[x] for x in ("exit", "seconds", "files") if x in first}
            w = {**run["wait"], "run": {"command": shlex.join(run["command"]), **did, "how": how + (words.NEED_REHEARSAL_DID.format(**did) if did else ""),
                                        "file": own["file"], "main": {"head": run["main"], "file": run["file"]}}}
            return await self.stop(r, "held", deeper_why(w), w)
        frames = await asyncio.to_thread(self.frames, Path(own["file"]), str(r["head"]), theirs)
        await self.fix(r, needs.rehearsal_failed(run["command"], how, frames, run["main"], so), wrapped(words.NEED_REHEARSAL_SPENT.format(
            k=k, es="es" * (k != 1), command=words.line(shlex.join(run["command"]), 80), how=how)))

    def frames(self, file: Path, head: str, mains: frozenset[str] = frozenset()) -> list[str]:
        """All that a fix worker is told of a rehearsal's output, which is the owner's own data where a fix worker's commits are public: a
        line for each traceback, its frames in yerk_ai (file, line, function) and its exception's class. Any line of the output may
        look like one, so no word told is the output's own: the file is one of the commit's, with that many lines and that function in
        it, the class one the commit or a module loaded here has, else its module's name alone. Alike ones once, ten at most, and those
        main's run has too (`mains`, each `bare`) last, said so."""
        found = self.traces(file, head)
        told = [x + f" ({n} times)" * (n > 1) + too for too in ("", needs.MAINS_TOO) for x, n in found.items() if (bare(x) in mains) == bool(too)]
        return told[:10] + [f"and {len(told) - 10} more"] * (len(told) > 10)

    def traces(self, file: Path, head: str) -> Counter[str]:
        """Each traceback of a rehearsal's output in the words `frames` tells, by its last twelve frames, and how often it came."""
        there = set(needs.git(self.tree, "ls-tree", "-r", "--name-only", "-z", head, "--", "yerk_ai").stdout.split("\0"))
        source, found, at, reading = dict[str, str](), Counter[str](), list[str](), False

        def real(path: str, line: int, name: str) -> bool:
            if path in there and path not in source:
                source[path] = needs.git(self.tree, "show", f"{head}:{path}").stdout
            text = source.get(path, "")
            return 0 < line <= len(text.splitlines()) and (name in ("", *INNER) or bool(re.search(rf"\b(?:def|class) {re.escape(name)}\b", text)))

        def raised(name: str) -> str:                    # an exception's class as it may be told, "" for what is none
            mod, _, cls = name.rpartition(".")
            if isinstance(c := getattr(sys.modules.get(mod or "builtins"), cls, None), type) and issubclass(c, BaseException) or real(f"{mod.replace('.', '/')}.py", 1, cls):
                return name
            with contextlib.suppress(ImportError, ValueError):       # ValueError: a module with no spec of its own
                if (top := mod.partition(".")[0]) and importlib.util.find_spec(top):
                    return f"an exception of {top}"
            return ""

        def close(name: str) -> None:                    # a traceback read whole, or one the output broke off (no name)
            if reading and (name or at):
                found[f"{name or 'an exception'}: " + (", ".join(at[-12:]) or "no frame in yerk_ai")] += 1
        with open(file, errors="replace") as f:
            while got := f.readline(1 << 12):
                line = re.sub(r"^ *[|+] ", "", got.rstrip("\n"))       # an exception group's lines stand behind a bar
                if TRACE.fullmatch(line):
                    close("")
                    reading, at = True, []
                elif reading and (m := FRAME.fullmatch(line)):
                    path, n, name = m[1], int(m[2]), (m[3] or "").rsplit(".", 1)[-1]
                    at += [f"{path}:{n}" + f" in {name}" * bool(name)] if real(path, n, name) else []
                elif reading and (m := RAISED.fullmatch(line)) and (name := raised(m[1])):
                    close(name)
                    reading = False
        close("")
        return found

    async def hand(self, r: dict[str, Any], p: dict[str, Any], now: float, *was: str) -> None:
        """Merged by a person (`checked`, a ready need's read in `waited`, a land turn's refused merge): its plug-ins land, then
        `merged` with its time and the merge's sha (`landing` cleared, as `merge` clears it) and the merged line; its deploy
        and live follow one at a time (`ship`)."""
        if (why := await self.lands(r)):
            return await self.stop(r, "held", f"PR {r['pr']} was merged by a person; {why}")
        await self.set(r, {"state": "merged", "merged_at": now, "merge": p.get("sha") or "", **({"landing": 0} if r.get("landing") else {})}, *was)
        await self.say(self.merged(r))

    async def waited(self, r: dict[str, Any], tok: str, repo: str) -> None:
        """A ready need, read against its pull request each tick only for a person's merge, never for its checks: merged, it
        takes `checked`'s merged road (`hand`). A pull request closed unmerged reads as `checked` reads one (github.pull reads
        no closed state): the need waits its turn, where the refused merge holds it with why."""
        p = await asyncio.to_thread(github.pull, repo, int(r["pr"]), tok)
        if p["ok"] and p["merged"]:
            await self.hand(r, p, self.now(), "ready")

    def merged(self, r: dict[str, Any]) -> str:
        plugs = ", ".join(dict(r.get("plugins") or {}))
        return words.NEED_MERGED.format(n=needs.called(self.y.state, r), pr=r["pr"]) + (words.NEED_LANDED.format(names=plugs) if plugs else "")

    async def ready(self, r: dict[str, Any]) -> None:
        """[needs] at_once above 1: the cold read said merge, and the need waits its turn to land: `ready` at the head it read
        (`read_head`), nothing merged; said once, with how many are ahead of it."""
        if r.get("state") == "ready":
            return
        if (got := await self.set(r, {"state": "ready", "read_head": (head := str(r.get("head") or "")), "worker": ""})) is None:
            return
        rows, landed = needs.load(self.y.state), self.landed()
        ahead = sum(1 for x in rows if (x["day"], x["n"]) != (r["day"], r["n"]) and (x.get("landing") and x.get("state") in needs.ROAD
                    or x.get("state") == "ready" and self.key(x) < self.key(got) or x in landed))
        await self.say(words.NEED_READY.format(n=needs.called(self.y.state, r), pr=r["pr"], sha=head[:7], ahead=ahead))

    async def land(self) -> None:
        """The land line, one need at a time ([needs] at_once above 1; at 1 only a need left ready when it was lowered): with
        none holding it and none merged and not live, the first ready need in the order (`key`) takes it (`landing` on its
        row, said once); the one holding it while ready goes on to `merge` (behind main: a fold first; paused or another
        merged and not live: it waits). A need that stops leaves the line (`stop`). A pause that a person released is said; at
        at_once 1, where no merge reads it, a pause is cleared as `resume` clears it and said once; above it, a need that takes
        the line while it is paused is told so with its own number."""
        rows = needs.load(self.y.state)
        if not self.wide() and self.paused():
            with contextlib.suppress(OSError):
                if await asyncio.to_thread(resume, self.y.state):
                    self.was = False                     # said here once, never again by the test below
                    await self.say(words.NEED_LINE_RESUMED)
        if not self.wide() and not any(r.get("state") == "ready" or r.get("landing") for r in rows):
            return
        if (on := self.paused()) != self.was and self.was is not None and not on:
            await self.say(words.NEED_LINE_RESUMED)
        self.was = on
        holder = next((r for r in rows if r.get("landing") and r.get("state") in needs.ROAD), None)
        if holder is None:
            if self.landed() or not (ready := sorted((r for r in rows if r.get("state") == "ready"), key=self.key)):
                return
            if (holder := await self.set(ready[0], {"landing": self.now()}, "ready")) is None:
                return
            await self.say(words.NEED_LANDING.format(n=needs.called(self.y.state, holder), pr=holder["pr"]))
            if self.paused():                            # it cannot merge until a person resumes the line: said, once, with its number
                await self.say(words.NEED_LINE_PAUSED.format(n=needs.called(self.y.state, holder)))
        if holder.get("state") == "ready":               # merge's own tests: paused, or the one ahead not live yet, it waits
            await self.merge(holder)

    async def fold(self, r: dict[str, Any]) -> None:
        """At its turn to land, a need whose head does not hold origin/main: a fold worker (role fold, needs.fold_brief) folds
        main in and settles the shared papers; never counted toward [needs] fix_cap (the price of building side by side, not
        a defect of the need), a red after it goes the fix road and counts. A held machine starts none: it waits, ready."""
        if self.held() or (key := (str(r["day"]), int(r["n"]))) in self.fixing:
            return
        self.fixing.add(key)
        try:
            found, plugs = await asyncio.to_thread(needs.plugins, self.y.room_confs, REPO), await self.heads(r)
            with hold.once():                            # the brief's waiter and its unit's bind from one listing
                out = await self.worker(r, "fold", needs.fold_brief({**r, "plugins": plugs}, REPO, str(self.conf().get("pr_check") or ""),
                                                                    found, self.waiter(r)),
                                        ["origin/main folded in", "the papers settled on the merged tree", "the checks green", "REPORT.md"])
            if out.get("waits"):                         # no account has room: it waits, ready, for its next turn
                return
            if not out.get("ok"):
                return await self.stop(r, "held", f"the fold worker did not start: {out.get('error')}")
            await self.set(r, {"state": "folding", "worker": out["id"]})
        finally:
            self.fixing.discard(key)
        await self.say(words.NEED_FOLDING.format(n=needs.called(self.y.state, r), pr=r["pr"]))

    def patch(self, head: str) -> str | None:
        """The need's own change at `head` as git's stable patch id: `git diff origin/main...head`, the papers left out (PAPERS),
        so against the head's own merge base with main; None when git cannot read it."""
        if not SHA.fullmatch(head):
            return None
        d = needs.git(self.tree, "diff", f"{BASE}...{head}", "--", ".", *(f":!{x}" for x in PAPERS))
        if d.returncode:
            return None
        p = subprocess.run(["git", "-C", str(self.tree), "patch-id", "--stable"], input=d.stdout, capture_output=True, text=True)
        return p.stdout.split(" ")[0] if p.returncode == 0 else None

    def carry(self, r: dict[str, Any]) -> bool:
        """The cold read's verdict stands for the need's folded head: its own change outside the papers is the one the read read
        at `read_head`, as git's stable patch id says; else a cold read first. Read in the daemon's own tree with no fetch, as
        `waits` reads it; a change git cannot read does not carry."""
        read, head = str(r.get("read_head") or ""), str(r.get("head") or "")
        return (a := self.patch(read)) is not None and a == self.patch(head)

    async def line(self) -> None:
        """<state>/needs-line.json ([needs] at_once above 1, for the box's CI): the head of the need holding the land line first,
        then each ready one's in the order (`key`), each {pr, head} and nothing else; written on every tick while the line is
        not empty, the same bytes when nothing changed, so its time says the daemon read the line within a tick; removed at
        at_once 1 and while the line is empty, never left with heads or none."""
        f = self.y.state / LINE
        rows = needs.load(self.y.state) if self.wide() else []
        first = [r for r in rows if r.get("landing") and r.get("state") in needs.ROAD]
        heads = [{"pr": int(r["pr"]), "head": str(r.get("head") or "")} for r in first + sorted(
            (r for r in rows if r.get("state") == "ready" and r not in first), key=self.key) if r.get("pr")]
        with contextlib.suppress(OSError):
            if not heads:
                return f.unlink(missing_ok=True)
            await asyncio.to_thread(write_private, f, json.dumps(heads, indent=1))

    async def failed(self, r: dict[str, Any], why: str) -> None:
        """A deploy that failed: held with why; above [needs] at_once 1 the land line paused first (`pause` in KEPT, written as
        `keep` writes it, said once), since every later merge would deploy the same main: no need merges until a person runs
        `yerk needs resume`, or `yerk needs done` for this need (resume)."""
        if self.wide() and (k := self.kept()) is not None and not k.get("pause") and await self.keep({**k, "pause": f"{r['day']} {r['n']}"}):
            await self.say(words.NEED_LINE_PAUSED.format(n=needs.called(self.y.state, r)))
        await self.stop(r, "held", why)

    # the deploy, and live
    def holds(self, after: str, r: dict[str, Any]) -> bool:
        """The deployed commit `after` holds the need's merge: its merge commit an ancestor (ancestry alone, whatever after's
        history says of its number), else (merged by a person on a row with no sha) a merge or squash of its PR in after's
        history made since the need was filed (`found`), never an older pull request's of the same number."""
        if r.get("merge"):
            return subprocess.run(["git", "-C", str(REPO), "merge-base", "--is-ancestor", str(r["merge"]), after],
                                  capture_output=True).returncode == 0
        return found(r["pr"], needs.filed_at(r, self.y.memory.tz), after) is not None

    async def ship(self, r: dict[str, Any], tok: str) -> None:
        rows = [d for d in self.y.ledger.deploys(float(r["merged_at"]) - 1) if d.get("kind") == "deploy"]
        for d in reversed([d for d in rows if d.get("outcome") == "proven"]):
            if await asyncio.to_thread(self.holds, str(d.get("after") or ""), r):
                return await self.live(r)
        running = await asyncio.to_thread(self.units.running)
        if r["state"] == "deploying":
            mine = [d for d in rows if float(d["at"]) >= float(r.get("deploy_at") or 0)]
            if (bad := [d for d in mine if d.get("outcome") not in ("begun", "proven")]) and bad[-1].get("outcome") == "gave up":
                await self.set(r, {"state": "merged", "unit": ""}, "deploying")      # nothing failed, nothing deployed: again
                await self.say(words.NEED_DEPLOY_AGAIN.format(n=needs.called(self.y.state, r), pr=r["pr"],
                                                                why=words.line(str(bad[-1].get("note") or ""), 160)))
            elif bad:
                await self.failed(r, f"deploy failed: {words.line(str(bad[-1].get('note') or bad[-1]['outcome']), 160)}")
            elif not mine and running is not None and r.get("unit") not in running and self.now() - float(r.get("deploy_at") or 0) > 60:
                await self.failed(r, "deploy failed: its unit ended with no deploy row (the fetch, or the unit itself)")
            return
        if not tok or running is None or running or any(d.get("outcome") == "begun" and self.now() - float(d["at"]) < 7200 for d in rows):
            return                                       # no token: a person deploys; one deploy at a time, never two
        if self.held():                                  # the machine is held: the first tick after it deploys
            return
        uid = uuid.uuid4().hex[:6]
        if (why := await asyncio.to_thread(self.units.start, self.argv(uid, r))):
            return await self.failed(r, f"deploy failed: the unit did not start: {why}")
        await self.set(r, {"state": "deploying", "unit": f"{UNIT}{uid}", "deploy_at": self.now()}, "merged")
        await self.say(words.NEED_DEPLOYING.format(n=needs.called(self.y.state, r), pr=r["pr"]))

    def argv(self, uid: str, r: dict[str, Any]) -> list[str]:
        """The deploy unit: in the daemon's tree, on its PATH, `git fetch origin` through the askpass (the token file's path in
        the environment, its value never), then `yerk deploy origin/main` on the daemon's layer. The askpass is a two-line
        wrapper in the state folder, since git runs GIT_ASKPASS as one path, never through a shell."""
        ask = write_private(self.y.state / "askpass", f"#!/bin/sh\nPYTHONPATH={REPO} exec {sys.executable} -P -m yerk_ai.git_askpass \"$@\"\n")
        ask.chmod(0o700)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "GIT_ASKPASS": str(ask), "GIT_TERMINAL_PROMPT": "0",
               "YERK_GITHUB_TOKEN_FILE": str(self.y.private / github.TOKEN)}
        return ["systemd-run", "--user", "--unit", f"{UNIT}{uid}", "--collect", "--quiet", "--working-directory", str(REPO),
                "--description", f"Yerk AI deploy, need {r['n']} of {r['day']}", *[f"--setenv={k}={v}" for k, v in env.items()],
                "--", "/bin/sh", "-c", 'git fetch --quiet origin && exec "$@"', "yerk-deploy", str(Path(sys.executable).parent / "yerk"),
                "deploy", "--private", str(self.y.private), "--state", str(self.y.state), "origin/main"]

    async def live(self, r: dict[str, Any]) -> None:
        """Live: one line in the machine room, one in each room that filed it (`hear`), never a relay turn; then the needs
        that ride it go live with it (`riders`). What its change says an install must set up (`upgrading`) is the machine room's
        second line and stays on the need's record, for a program to read; one that cannot be read is a log line, never the need's `live`."""
        try:
            what = await asyncio.to_thread(self.upgrading, r)
        except Exception as e:
            log.warning("needs: need %s of %s goes live, and what its change says to set up was not read: %s", r.get("n"), r.get("day"), e)
            what = ""
        await self.set(r, {"state": "live", "live_at": self.now(), "worker": "", **({"upgrading": what} if what else {})})
        await self.drop(r)
        await self.say(words.NEED_LIVE.format(n=needs.called(self.y.state, r), ability=words.line(str(r["ability"]), 80)),
                       words.NEED_LIVE_SETUP.format(what=words.line(what, SETUP_MOST)) if what else "")
        await self.hear(r)
        await self.riders()
        await self.next()
        await self.land()

    def upgrading(self, r: dict[str, Any]) -> str:
        """The Upgrading paragraph of the changes/ file the need's merge brought, on one line, whole: read at that commit in the
        daemon's own tree, with no fetch, as `waits` reads it. "" with none, and for one that opens with there being nothing to do;
        a merge git cannot read raises."""
        def read(*args: str) -> str:
            if (p := needs.git(self.tree, *args)).returncode:
                raise OSError(words.line(words.no_paths(p.stderr).removeprefix("fatal: ") or "git gave no reason", 160))
            return p.stdout
        if not SHA.fullmatch(sha := str(r.get("merge") or "")):
            raise ValueError("its record names no merge commit")
        new = [x for x in read("diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", f"{sha}^1", sha, "--", "changes/").split("\0") if x.endswith(".md")]
        said = [" ".join(m[1].split()) for x in new if not x.endswith("/README.md") for m in UPGRADING.finditer(read("show", f"{sha}:{x}"))]
        return " ".join(x for x in said if x and not NOTHING.match(x))

    async def hear(self, r: dict[str, Any]) -> None:
        """Each room that filed `r` told it is live, once, in its own words (needs.own), or by its number alone when it has
        none it may hear; a room in a turn has its line after that turn (`tell`, in the background, so neither the machine
        room's line nor next() waits)."""
        for room in dict.fromkeys(str(a["room"]) for a in r["asks"]):
            if (ch := self.y.channels.get(room)) is not None and room != self.room():
                n, ab = needs.called(self.y.state, r), needs.own(r, room, self.y.owner)
                said = self.tell(ch, room, words.NEED_LIVE_ROOM.format(n=n, ability=words.line(ab, 80)) if ab else
                                 words.NEED_LIVE_ROOM_BARE.format(n=n))
                if not self.busy(room):
                    await said
                    continue
                self.y.later.add(t := asyncio.get_running_loop().create_task(said))
                t.add_done_callback(self.y.later.discard)

    async def riders(self) -> None:
        """Each need riding another (needs.file, across the wall): live with it once it is live, with its PR, and its rooms
        told (`hear`); held for a person when the one it rides is not on file; waited on in any other state. The guard on
        `riding` makes one settle win, so a room is told once, from `live` or from the tick after a stop between the two."""
        try:
            rows = needs.load(self.y.state)
        except needs.Unreadable:
            return
        for r in (x for x in rows if x.get("state") == "riding"):
            if (m := needs.find(rows, str(r["rides"]["day"]), int(r["rides"]["n"]))) is None:
                if await self.set(r, {"state": "held", "why": words.NEED_RIDE_GONE_WHY}, "riding"):
                    await self.say(words.NEED_RIDE_GONE.format(n=r["n"], m=needs.called(self.y.state, r["rides"]), day=r["day"]))
            elif m.get("state") == "live" and (got := await self.set(r, {"state": "live", "live_at": self.now(), "pr": m.get("pr")},
                                                                     "riding")):
                await self.say(words.NEED_LIVE_RIDER.format(n=needs.called(self.y.state, r), m=needs.called(self.y.state, m),
                                                            ability=words.line(str(r["ability"]), 80)))
                await self.hear(got)

    def busy(self, room: str) -> bool:
        return bool(getattr(self.y.rooms.get(room), "busy", False))

    async def tell(self, ch: Any, room: str, line: str) -> None:
        """`line` in `room` once its turn ends, looked at every LIVE_POLL s, at LIVE_CAP s all the same (seen live:
        need 74's line came five seconds into a turn in a busy room and read as that turn's answer)."""
        end = time.monotonic() + LIVE_CAP
        while self.busy(room) and time.monotonic() < end:
            await asyncio.sleep(LIVE_POLL)
        with contextlib.suppress(Exception):
            await ch.notify(room, line)

    async def drop(self, r: dict[str, Any]) -> None:
        """A live need's branches dropped, never in its way: one that stays, or an error, is one log line. Yerk's own goes here
        first and from GitHub only once it is gone here, since the box's sync pushes a local branch GitHub lacks and a branch
        that stays here keeps its pair (no token: GitHub's stays). A plug-in's goes in its own repository only."""
        try:
            name = f"need-{r['day']}-{r['n']}"
            for k, p in dict(r.get("plugins") or {}).items():
                if (why := await asyncio.to_thread(drop_local, p["repo"], p["branch"])):
                    log.info("needs: the %s plug-in's branch %s stays: %s", k, p["branch"], why)
            if (why := await asyncio.to_thread(drop_local, self.tree, name)):
                return log.info("needs: branch %s stays: %s", name, why)
            tok = await asyncio.to_thread(github.token, self.y.private)
            repo = await asyncio.to_thread(github.slug, REPO, str(self.conf().get("repo") or "")) if tok else ""
            if tok and repo:
                code, out = await asyncio.to_thread(github.api, "DELETE", f"/repos/{repo}/git/refs/heads/{name}", tok)
                if code != 204:
                    log.info("needs: branch %s on GitHub: %s", name, github.said(code, out))
        except Exception as e:
            log.info("needs: need %s's branches: %r", r.get("n"), e)

