"""Missing abilities: a room that cannot do what it was asked files what it needed, and one worker builds that ability once
for every room, so every room shares the same one best way of doing each thing.

- The filing: a room that cannot do what it was asked (no tool, a refused tool, a wall) files ONE line with the `need` tool:
  what was asked, what it tried, what it needed; what it did anyway (`shadow`) rides on the line behind a `[shadow]` mark, so
  the builder sees what the room improvised. A room never builds a way of its own (mechanics.md).
- Where it lives: <state>/needs.json is the record; each need is a proposal of kind `need` in <memory>/rules-proposals/<day>.md,
  `## N. need: ABILITY`, numbered past every number on its day's page and every number a need has held, so a new need never
  takes an earlier one's (until 2026-11-11 the count restarted each day; curate.rules gives its own proposals the numbers the
  day's needs leave and keeps their blocks when it rewrites the page), and one line in the machine room.
- Folded: a filing naming the ability of an open need (`same`) is a line under it, its count + 1, never a second builder.
  A need is of one side of the wall (`side`: the owner's rooms, or one room with people): a filing folds into its own side's
  need alone and rides one across the wall as a need of its own (`riding`, live with it, never built), and each room hears
  its own words (`own`, `told`), never another side's.
- `yerk needs build DAY N`: the need as a worker brief (`brief`: the asks, the tries, the repo, the shape of done) on [needs]
  account (default: [curate] account), its card in the machine room. A worker never pushes or opens a PR (gates.EXTERNAL), so
  it commits a branch; the push and the PR come from outside it and the owner's cold read merges, so one deploy gives every
  room the same way. Its end sets the state from its report's first line (`ended`).
- `yerk needs list`: each need and its state (`said`); `yerk needs done DAY N PR`: merged by a person.
- The pipeline (pipeline.py, [needs] auto): one need at a time from filed to live, the rest queued, or up to [needs] at_once
  built, checked and read cold side by side, each landed one at a time; its states are below (FLIGHT, ROAD, CLOSED) and each
  one's words are `said`'s.
- A new need a test sender's message filed is held in its filing's own write (HELD): only `yerk needs build` starts its builder.
- Plug-ins (need 36 of 2026-11-02): an add-on whose code is a git repository of its own (`plugins`, from the rooms' mcp
  tables) is named in the brief, and a fix living there is built there on a branch of the need's name; the build's end
  records it (`ahead`), the cold read and a fix worker are handed it, the merge fast-forwards the checkout the rooms run (`land`).
- Turned down (DOWN, need 201: an owner's stop of a builder was read as a failed build, so it started again): on
  the owner's word a need is declined, its worker stopped by the daemon; `update` changes such a need only where its `when`
  says so, so no step of the pipeline builds it again, and a filing of the same ability is counted on it, never built.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from typing import Any, Callable, TypeGuard

from . import hold, memindex, words
from .config import write_private
from .memory import Settings, daily_lock, one_line

STORE, FOLDER = "needs.json", "rules-proposals"     # FOLDER is curate.PROPOSALS: the one page a day both write
CAP = 60.0                                         # a builder's minutes unless [needs] cap_minutes says otherwise
NEAR = 0.6                                         # the share of content words two abilities hold in common to be one
STOP = {"a", "an", "the", "to", "of", "in", "on", "for", "and", "or", "it", "its", "be", "can", "could", "that", "this", "with",
        "from", "is", "my", "me", "i", "you", "your", "able", "way"}
HEAD = re.compile(r"^## (\d+)\. ", re.M)                       # any proposal's number on the page, curate's or a need's
BLOCK = re.compile(r"\n## \d+\. need: .*?(?=\n## |\Z)", re.S)    # a need's block, to its next heading
PR = re.compile(r"\bPR\s*#?(\d+)\b")
NO_BRANCH = re.compile(r"\W*no branch\b", re.I)                   # the brief's third first line: it built nothing
BRANCH = re.compile(r"\bbranch\s+`?([\w./-]+?)`?(?=[\s,:;]|$)")
FLIGHT = ("building", "built", "pr", "fixing", "reading", "rehearsing", "folding", "merged", "deploying")   # one need at a time is in one of these
ROAD = (*FLIGHT, "ready")                          # [needs] at_once above 1: a need in one takes a slot (Pipeline.road)
CLOSED = ("merged", "deploying", "live")           # a filing of the same ability after these is a new need
DOWN = "declined"                                  # turned down on the owner's word (`turn_down`): never built, never closed
ANSWER = ("ok", "day", "n", "ability", "count", "folded", "again", "state", "down")   # `file`'s keys a room reads, no other
TEST = "test-webhook"                              # the role of a turn only a test sender's message began (room.turn_role)
HELD = {"state": "held", "held_by": TEST, "why": words.NEED_TEST_WHY}   # a new need such a turn files: a person builds it or not
TOKEN = re.compile(r"[^\s'\"`;,()<>]+")
SHELL = re.compile(r"[();<>|&]+|#.*|.*[`$].*", re.S)       # a word only a shell reads (`rehearsal`); systemd reads a $ too
NAMED = re.compile(r"(?:need )?#?(\d+)(?: of (\d{4}-\d\d-\d\d))?|(\d{4}-\d\d-\d\d) #?(\d+)", re.I)   # `named`: 12, 12 of DAY, DAY 12
TASKS = ["worktree on its own branch", "the ability, with its tests", "the full suite green", "GUIDE, changes, abilities",
         "committed, REPORT.md"]


class Unreadable(Exception):
    """<state>/needs.json is there and cannot be read as the store: no need of it is known, so nothing writes it."""


def load(state: Path) -> list[dict[str, Any]]:
    """The needs; [] when there is no store yet. One there that cannot be read is Unreadable, never an empty store."""
    try:
        rows = json.loads((state / STORE).read_text())
        if not isinstance(rows, list):
            raise ValueError("not a list")
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        raise Unreadable(words.NEEDS_UNREADABLE.format(path=state / STORE, why=type(e).__name__)) from e
    return [r for r in rows if isinstance(r, dict)]


def refused(r: dict[str, Any] | None) -> TypeGuard[dict[str, Any]]:
    """`file`'s or `update`'s answer when the store could not be read: nothing was written."""
    return isinstance(r, dict) and r.get("ok") is False


def find(rows: list[dict[str, Any]], day: str, n: int) -> dict[str, Any] | None:
    return next((r for r in rows if r.get("day") == day and int(r.get("n", 0)) == n), None)


def named(rows: list[dict[str, Any]], given: str) -> dict[str, Any] | None:
    """The need `given` names as a line says it: N, "N of DAY" (`called`) or "DAY N" (`listing`); None when it names none,
    or a number more than one need holds (filed before 2026-11-11) with no day."""
    if (m := NAMED.fullmatch(" ".join(given.split()))) is None:
        return None
    n, day = (int(m[1]), m[2] or "") if m[1] else (int(m[4]), m[3])
    hits = [r for r in rows if int(r.get("n", 0)) == n and (not day or r.get("day") == day)]
    return hits[0] if len(hits) == 1 else None


def called(state: Path, r: dict[str, Any]) -> str:
    """A need's number as a line says it: N, or "N of DAY" (words.NEED_OF) when a need of another day holds N too, as needs
    filed before 2026-11-11 can, when the count restarted each day."""
    n, day = int(r["n"]), str(r["day"])
    return words.NEED_OF.format(n=n, day=day) if any(int(x.get("n", 0)) == n and x.get("day") != day for x in load(state)) else str(n)


def stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def content(x: str) -> set[str]:
    return {stem(w) for w in memindex.WORD.findall(memindex.norm(x)) if len(w) > 1} - STOP


def same(a: str, b: str) -> bool:
    """One ability said twice: the same content words, one's words all in the other's, or NEAR of them shared."""
    x, y = content(a), content(b)
    if not x or not y:
        return False
    return x == y or min(len(x), len(y)) >= 2 and (x <= y or y <= x) or len(x & y) / len(x | y) >= NEAR


def filed(a: dict[str, Any]) -> str:
    """One filing as its one line: the room, when, what was asked, tried and needed, what it did anyway behind [shadow]."""
    did = f"; did anyway: {a['shadow']} [shadow]" if a.get("shadow") else ""
    return f"- {a['room']}, {a['at']}: asked: {a['asked']}; tried: {a['tried']}; needed: {a['needed']}{did} [m:{a['mid']}]"


def side(a: dict[str, Any]) -> str:
    """A filing's side of the wall: "" for an owner's room's (one filed before the stamp reads as one), else its room."""
    return "" if a.get("owner", True) else str(a["room"])


def own(r: dict[str, Any], room: str, mine: Callable[[str], bool]) -> str:
    """What `room` asked for in need `r`, its first filing's words; "" when it has none there, or when that filing reads as
    an owner's room's and `room` is not the owner's now (`mine`)."""
    a = next((x for x in r.get("asks") or () if x.get("room") == room), None)
    return "" if a is None or not side(a) and not mine(room) else str(a["needed"])


def told(r: dict[str, Any], mine: bool, rides: dict[str, Any] | None = None) -> str:
    """Its state as a filing room hears it: a need riding another "live" or "filed", nothing of the need it rides, or
    NEED_DOWN_TOLD while that one (`rides`, as `find` reads it now) is turned down; a need turned down NEED_DOWN_TOLD, its
    why to an owner's room alone (`mine`); one in its rehearsal or held after it NEED_TOLD_HELD but to an owner's room; any
    other `said`."""
    if r.get("state") == DOWN:
        return said(r) if mine else words.NEED_DOWN_TOLD
    if r.get("rides"):
        return words.NEED_DOWN_TOLD if (rides or {}).get("state") == DOWN else "live" if r.get("state") == "live" else "filed"
    if r.get("state") == "held" and r.get("held_by"):   # held as a test sender's message filed it: told as any new need
        return "filed"
    if not mine and (r.get("state") == "rehearsing" or r.get("state") == "held" and (r.get("rehearsal") or (r.get("deeper") or {}).get("run"))):
        return words.NEED_TOLD_HELD
    return said(r)


def said(r: dict[str, Any]) -> str:
    """Its state in words: filed, queued (and what it waits behind), building WORKER, built on branch B (no PR seen yet), PR N
    and its checks (and a fix owed), fixing PR N (k of the cap its fix started with), cold read of PR N, rehearsing PR N (its
    command, whether by main's own code now, and the unit it runs in), read cold and waiting its turn to land or landing (ready),
    main folded in at its turn (folding), held: why, stuck: why, merged, deploying, live,
    riding need N of DAY (`file`: the same ability filed across the wall, live with it)."""
    st, last, pr = str(r.get("state", "filed")), f", last build {r['last']}" if r.get("last") else "", r.get("pr")
    ran, plug, rides = [v[0] for v in dict(r.get("checks") or {}).values()], with_plugins(r), dict(r.get("rides") or {})
    run = dict(r.get("rehearsal") or {})
    return {"queued": "queued behind a need in flight, a need waiting on its checks or the machine's hold; it starts by itself",
            "building": f"building {r.get('worker')}", "built": f"built on branch {r.get('branch')}{plug}",
            "pr": f"PR {pr}" + (f", checks {ran.count('success')} of {len(ran)} passed" if ran else "") + plug
                  + (", a fix owed: it starts on the first tick the machine is not held" if r.get("owed") else ""),
            "fixing": f"fixing PR {pr}, fix {r.get('fixes')}" + (f" of {r['fix_cap']}" if r.get("fix_cap") else "") + f", {r.get('worker')}",
            "reading": f"cold read of PR {pr}{plug}, {r.get('worker')}", "held": f"held: {' '.join(str(r.get('why')).splitlines())}",
            "rehearsing": f"rehearsing PR {pr}{plug}, {shlex.join(run.get('command') or [])}, " + "now by main's own code, " * ("own" in run)
                          + (str(run["unit"]) if run.get("unit") else "from the first tick with no hold, no deploy and no other rehearsal"),
            "ready": f"PR {pr} read cold at {str(r.get('read_head'))[:7]}{plug}, " + ("landing" if r.get("landing") else "waiting its turn to land"),
            "folding": f"PR {pr}, origin/main folded in at its turn to land (no fix counted), {r.get('worker')}",
            "stuck": f"stuck: {r.get('why')}", DOWN: words.NEED_DOWN_TOLD + f": {r.get('why')}" * bool(r.get("why")),
            "riding": f"riding need {rides.get('n')} of {rides.get('day')}",
            "merged": f"merged, PR {pr}", "deploying": f"merged, PR {pr}, deploying", "live": f"live, PR {pr}"}.get(st, "filed" + last)


def with_plugins(r: dict[str, Any]) -> str:
    """The plug-in branches a need carries, as a clause: ", and the example plug-in's branch at abc1234"."""
    return "".join(f", and the {k} plug-in's branch at {str(v.get('head'))[:7]}" for k, v in dict(r.get("plugins") or {}).items())


def block(r: dict[str, Any]) -> str:
    k = len(r["asks"])
    return (f"\n## {r['n']}. need: {r['ability']}\n\nSTATE: {said(r)}, asked {k} time{'s' * (k != 1)}\n\n"
            + "".join(filed(a) + "\n" for a in r["asks"]) + f"\nBUILD: `yerk needs build {r['day']} {r['n']}`\n")


def part(state: Path, day: str) -> str:
    """The day's needs as the page shows them, after curate's own proposals (curate.rules)."""
    return "".join(block(r) for r in load(state) if r.get("day") == day)


def numbers(state: Path, day: str) -> set[int]:
    return {int(r["n"]) for r in load(state) if r.get("day") == day}


def around(props: list[dict[str, Any]], taken: set[int]) -> None:
    """curate's proposals numbered in their order past the numbers the day's needs hold, a promotion's `needs` with them: in
    its list and in its WHY's "once N, M are applied", the words curate.propose writes the numbers into."""
    free = (n for n in range(1, len(props) + len(taken) + 2) if n not in taken)
    new = {int(q["n"]): next(free) for q in props}
    for q in props:
        q["n"] = new[int(q["n"])]
        if isinstance(q.get("needs"), list):
            was, q["needs"] = q["needs"], [new.get(int(x), x) for x in q["needs"]]
            q["why"] = str(q.get("why", "")).replace(f" once {', '.join(map(str, was))} are applied",
                                                     f" once {', '.join(map(str, q['needs']))} are applied")


def page(s: Settings, rows: list[dict[str, Any]], day: str) -> Path:
    """The day's page with its needs' blocks as they stand now, curate's part kept (the caller holds daily_lock)."""
    p = s.root / FOLDER / f"{day}.md"
    text = p.read_text() if p.is_file() else (f"---\nclass: private\n---\n# Rule proposals, {day}\n\nNeeds the rooms filed: "
                                              "`yerk needs build DAY N` starts its builder, `yerk needs list` says each one's state.\n")
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return write_private(p, BLOCK.sub("", text).rstrip("\n") + "\n" + "".join(block(r) for r in rows if r.get("day") == day))


def file(s: Settings, state: Path, room: str, mid: str, asked: str, tried: str, needed: str, shadow: str = "",
         now: float | None = None, *, mine: Callable[[str], bool], sender: str = "") -> dict[str, Any]:
    """One filing, stamped with its side (`mine`: whether `room` is the owner's): folded into the open need of the same
    ability whose every filing is of its side (its count + 1), else a new need riding the first open one across the wall
    that rides none (`riding`: built once, live with it), else a new need; a new one numbered past every proposal of the
    day and every need of any day, the page's block written. A retried call files once. The answer names the room's own
    words alone (`own`, `told`); `rides` and `test_held` are for the daemon, never the room (ANSWER). `sender` is the turn's
    role (room.turn_role), stamped on the filing: a new need a test sender's turn files is held in this one write (HELD), told
    as any new need is, and any other turn's filing leaves such a need out, a need of its own built as if it were not there."""
    a: dict[str, Any] = {k: one_line(v).strip() for k, v in (("asked", asked), ("tried", tried), ("needed", needed), ("shadow", shadow))}
    if not (a["asked"] and a["tried"] and a["needed"]):
        return {"ok": False, "error": "a need is three things, each as text: what was asked, what you tried, what you needed"}
    at = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).astimezone(s.tz)
    a |= {"room": room, "at": f"{at:%Y-%m-%d %H:%M}", "mid": mid, "owner": bool(mine(room)), "sender": sender}
    with daily_lock(s.daily):                          # the memory writers' lock: curate's rewrite of the page waits on it too
        try:
            rows = load(state)
        except Unreadable as e:
            return {"ok": False, "error": str(e)}
        like = [x for x in rows if x.get("state") not in CLOSED and same(str(x["ability"]), a["needed"])   # a test sender's
                and (sender == TEST or not (x.get("state") == "held" and x.get("held_by")))]   # held need: only its own kind's
        r = next((x for x in like if {side(y) for y in x["asks"]} == {side(a)}), None)
        again = r is not None and any((x["room"], x["mid"], x["needed"]) == (room, mid, a["needed"]) for x in r["asks"])
        if r is None:
            day, p = at.date().isoformat(), s.root / FOLDER / f"{at.date().isoformat()}.md"
            used = {int(x) for x in HEAD.findall(p.read_text())} if p.is_file() else set()
            m = next((x for x in like if x.get("state") != "riding"), None)      # a rider is never ridden: no chain
            r = {"day": day, "n": max(used | {int(x["n"]) for x in rows}, default=0) + 1, "ability": a["needed"],
                 **({"state": "riding", "rides": {"day": m["day"], "n": m["n"]}} if m else HELD if sender == TEST else {"state": "filed"}),
                 "asks": []}                       # a test sender's held in this one write: a tick's pickup never meets it filed
            rows.append(r)
        if not again:
            r["asks"].append(a)
            write_private(state / STORE, json.dumps(rows, indent=1, ensure_ascii=False))
            page(s, rows, str(r["day"]))
        m = find(rows, str(r["rides"]["day"]), int(r["rides"]["n"])) if r.get("rides") else None
    return {"ok": True, "day": r["day"], "n": r["n"], "ability": own(r, room, mine), "count": len(r["asks"]),
            "folded": len(r["asks"]) > 1, "again": again, "state": told(r, bool(mine(room)), m),
            "down": r.get("state") == DOWN or (m or {}).get("state") == DOWN, "rides": r.get("rides"), "test_held": bool(r.get("held_by"))}


def update(s: Settings, state: Path, day: str, n: int, changes: dict[str, Any] | Callable[[dict[str, Any], list[dict[str, Any]]], dict[str, Any]],
           when: Callable[[dict[str, Any]], bool] | None = None) -> dict[str, Any] | None:
    """The need's record changed and its block written again, under the lock, so a check (`when`) and its change are one
    step; None when there is no such need or `when` does not hold; {"ok": False, "error"} when the store cannot be read.
    A need turned down (DOWN) changes only where a `when` holds for it, so a step that raced the turn-down builds nothing.
    `changes` read off the need and the store (a function of both) is read under the same lock (Yerkd.need_back's rider).
    A change of state that sets no `held_by` of its own ends a test sender's mark (`file`'s HELD) in the same write, so the
    mark lives as long as the hold its filing gave it and a later hold is never read as a test sender's."""
    with daily_lock(s.daily):
        try:
            rows = load(state)
        except Unreadable as e:
            return {"ok": False, "error": str(e)}
        if (r := find(rows, day, n)) is None or not (when(r) if when is not None else r.get("state") != DOWN):
            return None
        r.update(c := changes(r, rows) if callable(changes) else changes)
        if "state" in c and "held_by" not in c and r.get("held_by"):   # the mark lives as long as the hold its filing gave it
            r["held_by"] = ""
        if (w := c.get("worker")) and w not in (r.get("workers") or []):   # every worker it has had: a hidden one's kin
            r["workers"] = [*(r.get("workers") or []), w]
        write_private(state / STORE, json.dumps(rows, indent=1, ensure_ascii=False))
        page(s, rows, day)
    return r


def ended(s: Settings, state: Path, day: str, n: int, wid: str, how: str, first: str, clean: bool,
          plugs: dict[str, dict[str, str]] | None = None) -> dict[str, Any] | None:
    """A builder's end: PR N when its report's first line names one, else the branch it names, else filed again with how it
    ended, so it can be built again; a need marked merged meanwhile, or built by another worker, stays as it is. A line that
    starts "no branch" names neither, whatever PR or branch its why mentions. `plugs` are the plug-in branches it left
    (`ahead`), kept with a PR or a branch."""
    pr, branch = (None, None) if NO_BRANCH.match(first) else (PR.search(first), BRANCH.search(first))
    on = {"branch": branch[1] if branch else f"need-{day}-{n}", "since": round(time.time(), 3), "plugins": dict(plugs or {})}   # since: the watcher's clock
    changes: dict[str, Any] = ({"state": "pr", "pr": int(pr[1]), **on} if pr else {"state": "built", **on} if branch and clean
                               else {"state": "filed", "last": f"{wid}: {how}"})
    return update(s, state, day, n, changes, lambda r: r.get("state") == "building" and r.get("worker") == wid)


def turn_down(s: Settings, state: Path, day: str, n: int, changes: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """A need declined on the owner's word, any state but CLOSED and DOWN, its worker field cleared so no worker's end acts
    for it: (the need as it is now or None, the need as it stood under the lock, {} when there is none); a refused store's
    answer as `update` gives it."""
    was: dict[str, Any] = {}

    def open_(r: dict[str, Any]) -> bool:
        was.update(r)                                  # read under the lock, before the change: the worker to stop
        return r.get("state") not in (*CLOSED, DOWN)
    return update(s, state, day, n, {**changes, "state": DOWN, "worker": "", "landing": 0, "owed": []}, open_), was


def back(r: dict[str, Any], rows: list[dict[str, Any]], by: str = "") -> dict[str, Any] | None:
    """A turn-down taken back, read off the need and the store under the store's lock (update), on either road (Yerkd.need_back,
    `yerk needs build` by hand): a rider (`rides`) whose need is on file, which can still go live in any state, rides it again,
    never built by itself, live with it (Pipeline.riders); None for any other, a need of its own."""
    on = bool(r.get("rides")) and find(rows, str(r["rides"]["day"]), int(r["rides"]["n"])) is not None
    return {"state": "riding", "why": "", "back": by, "fails": 0} if on else None


def filed_at(r: dict[str, Any], tz: tzinfo) -> float:
    """When the need was filed, as its row has it: its first ask's minute (`file` writes each in the memory's zone, `tz`), else
    its day's start; inf when the row says neither. No commit older than this is its merge (`pipeline.found`): this
    repository's history holds older pull requests of the same numbers."""
    def at(x: str) -> float | None:
        try:
            return datetime.strptime(x, "%Y-%m-%d %H:%M").replace(tzinfo=tz).timestamp()
        except ValueError:
            return None
    t = min((x for a in r.get("asks") or [] if isinstance(a, dict) and (x := at(str(a.get("at")))) is not None), default=None)
    t = at(f"{r.get('day')} 00:00") if t is None else t
    return math.inf if t is None else t


def listing(state: Path) -> list[str]:
    """`yerk needs list`: a line a need, the open ones first and the oldest first: its day and number, state, count, ability."""
    rows = sorted(load(state), key=lambda r: (r.get("state") in ("merged", "live", DOWN), str(r.get("day")), int(r.get("n", 0))))
    return [f"{r['day']} {r['n']} {said(r)}: {r['ability']} (asked {len(r['asks'])} time{'s' * (len(r['asks']) != 1)})"
            for r in rows]


def foreign(texts: list[str], own: Path, others: list[str]) -> str:
    """The first path in `texts` a person's room may not name: outside its own folder `own`, or naming another room's folder."""
    for tok in (t.rstrip(":.!?") for x in texts for t in TOKEN.findall(x)):
        if any(f"rooms/{o}" in tok for o in others):
            return tok
        if tok.startswith(("/", "~", "./", "../")) and re.search(r"\w", tok):
            p = Path(tok).expanduser()
            if not (p if p.is_absolute() else own / "work" / p).resolve().is_relative_to(own.resolve()):
                return tok
    return ""


def git(repo: str | Path, *args: str) -> subprocess.CompletedProcess[str]:
    """git in `repo`; one that could not run (no git, its 30 s gone) answers 127 with why."""
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess([], 127, "", str(e))


def tidy(folder: Path) -> list[str]:
    """A need's worker ended: each git worktree it left under its folder (a linked one's .git is a file) removed when clean,
    by `git worktree remove`, never forced, its branch kept (2026-11-10: 207 left, none ever removed); one line for each
    that stays, for the worker's note. One its repository has no record of is not git's to remove, and git is never run on it
    (workers.linked). In a hidden worker's folder git is never run at all (workers.hid): each worktree's .git is renamed
    (workers.UNIT_GIT) and its files go with the worker's folder, its commits being in the repository. `folder` is its record,
    which alone says whether it was hidden; its worktrees are in its ground (workers.ground), or in the record it writes too."""
    from . import workers                              # late: workers' own import of needs is
    tops = dict.fromkeys((folder, workers.ground(folder)))
    if workers.hid(folder):         # its unit's list of worktrees began empty, so a .git in here names a record that is another
        for p in (p for top in tops for p in top.glob("*/.git")):     # worktree's out here, or a repository of its own making: each renamed, a file,
            if not p.parent.is_symlink():              # a link or a folder, so git in it fails; through a linked folder it is another's own
                to = p.with_name(workers.UNIT_GIT)     # a name the worker left there first does not keep its .git in place
                with contextlib.suppress(OSError):
                    p.rename(to.with_name(f"{to.name}.{time.time_ns()}") if os.path.lexists(to) else to)
        return []                                      # one that would not move (a folder it left read-only) is still never git's
    kept = []
    for wt in sorted(p.parent for top in tops for p in top.glob("*/.git") if p.is_file() and workers.linked(p.parent, folder)):
        st = git(wt, "status", "--porcelain")
        if st.returncode == 0 and not st.stdout.strip() and git(wt, "worktree", "remove", str(wt)).returncode == 0:
            continue
        kept.append(words.WORKTREE_KEPT.format(name=wt.name, why=words.WORKTREE_CHANGES if st.stdout.strip() else words.WORKTREE_REFUSED))
    return kept


def plugins(confs: dict[str, dict[str, Any]], own: Path) -> dict[str, dict[str, str]]:
    """The add-ons whose code is a local git repository of their own, where a need's fix may live: each room's mcp server
    whose command or an argument is a file in a checkout that is not Yerk's own, the home folder or the root, as {server:
    {"repo": its top, "base": the branch that checkout is on, the code the rooms run}}; a repository once, under the first
    server naming it, and a checkout on no branch never, since nothing could land there."""
    out: dict[str, dict[str, str]] = {}
    for name, srv in ((k, v) for c in confs.values() for k, v in dict(c.get("mcp") or {}).items() if isinstance(v, dict) and k not in out):
        for f in (Path(x).expanduser() for x in [srv.get("command"), *list(srv.get("args") or [])] if isinstance(x, str) and x.startswith(("/", "~"))):
            top = git(f.parent, "rev-parse", "--show-toplevel").stdout.strip() if f.is_file() else ""
            base = git(f.parent, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip() if top else ""
            if base and (t := str(Path(top).resolve())) not in {str(own.resolve()), str(Path.home().resolve()), "/", *(v["repo"] for v in out.values())}:
                out[str(name)] = {"repo": t, "base": base}
                break
    return out


def ahead(found: dict[str, dict[str, str]], branch: str) -> dict[str, dict[str, str]]:
    """The plug-ins in `found` whose repository has `branch` with commits its base lacks: each with the branch and its head."""
    heads = {k: git(p["repo"], "rev-parse", "-q", "--verify", f"refs/heads/{branch}^{{commit}}").stdout.strip() for k, p in found.items()}
    return {k: {"repo": p["repo"], "base": p["base"], "branch": branch, "head": heads[k]} for k, p in found.items()
            if heads[k] and git(p["repo"], "rev-list", "--count", f"{p['base']}..{heads[k]}").stdout.strip() not in ("", "0")}


def land(name: str, p: dict[str, str], dry: bool = False) -> str:
    """A plug-in's branch onto its base in the checkout the rooms run, a fast-forward to the head the cold read saw (the sha
    guard, as on GitHub): "" when it landed or its base holds it already, else why, in words; `dry` only checks."""
    repo, base, sha, b = p["repo"], p["base"], p["head"], p["branch"]
    if (a := git(repo, "merge-base", "--is-ancestor", sha, base)).returncode in (0, 127):
        return "" if a.returncode == 0 else f"the {name} plug-in did not land: git did not run: {a.stderr}"
    why = (f"its branch {b} moved off {sha[:7]}" if git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{b}").stdout.strip() != sha
           else f"its {base} moved since {b} was made, so it is no fast-forward" if git(repo, "merge-base", "--is-ancestor", base, sha).returncode
           else f"its checkout is not on {base}" if git(repo, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip() != base
           else "its checkout has changes not committed" if git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip()
           else "" if dry else one_line((m := git(repo, "merge", "--ff-only", "--quiet", sha)).stderr or "git refused")[:160] * bool(m.returncode))
    return why and f"the {name} plug-in did not land: {why}"


def plugged(offered: dict[str, dict[str, str]], there: dict[str, dict[str, str]], branch: str) -> str:
    """The brief's plug-ins part for a builder or a fix worker: each repository a fix may live in, its branch when one is there."""
    if not (offered := {**offered, **there}):
        return ""
    each = "; ".join(f"`{k}` at {v['repo']} (its rooms run its {v['base']}" + (f"; its branch `{branch}` is at {there[k]['head'][:7]}, so "
                     "build on it" if k in there else "") + ")" for k, v in offered.items())
    return ("## Plug-ins\nAn add-on whose code is a local git repository of its own is Yerk's too: a fix that lives in its code is built "
            f"there, never described in abilities.toml as out of reach. Here: {each}. Make its worktree beside yours, `git -C <repo> "
            f"worktree add <your folder>/<plug-in>-wt -b {branch} <its base>` (no `-b` when the branch is there), run its tests as "
            f"its README says, and commit on `{branch}`, never on its base: the pipeline finds the branch when you end, the cold read "
            "reads it and the merge fast-forwards the plug-in's base, the checkout its rooms run. Yerk's branch still carries the "
            "abilities entry, its file under changes/ and a budgets.toml line when the plug-in's tool entries grow; name the plug-in's branch "
            "and its short sha in the report.\n\n")


def carried(r: dict[str, Any]) -> str:
    """The cold read's part: each plug-in branch the need carries, read with the PR and landed by its merge."""
    return "".join(f"The fix lives in the {k} plug-in's own repository too: its branch `{v['branch']}` at {v['head'][:7]} in {v['repo']}, "
                   f"its rooms on its {v['base']}. Read `git -C {v['repo']} diff {v['base']}...{v['head']}` and run its tests in a "
                   f"worktree of that sha under your folder (`git -C {v['repo']} worktree add --detach <your folder>/{k}-wt "
                   f"{v['head']}`); a `merge` merges the PR and fast-forwards its {v['base']} to that sha.\n\n"
                   for k, v in dict(r.get("plugins") or {}).items())


def brief(r: dict[str, Any], repo: Path, check: str = "", offered: dict[str, dict[str, str]] | None = None,
          there: dict[str, dict[str, str]] | None = None, wait: str = "", rehearse: bool = False) -> str:
    """The builder's brief from a need: every ask as filed, the repo and where to read, the plug-in repositories a fix may
    live in (`offered`, `plugins`; `there`, a branch an earlier build left in one), and the shape of done (a branch with
    tests, never a merge, a push or a deploy; a report, with the command it would rehearse where the pipeline rehearses
    (`rehearse`); the last message the deliverable)."""
    branch, k, check = f"need-{r['day']}-{r['n']}", len(r["asks"]), checked(check)
    return (
        f"# Yerk: build \"{r['ability']}\" for every room (need {r['n']} of {r['day']})\n\n"
        f"A room could not do what it was asked and filed what it needed instead of improvising a way of its own, {k} "
        f"time{'s' * (k != 1)}:\n\n" + "".join(filed(a) + "\n" for a in r["asks"]) +
        "\nA line marked [shadow] is what a room did anyway: what it improvised, never the way to build.\n\n"
        "## Where\n"
        f"Repo {repo} (package yerk_ai, tests in tests/, `uv run python tests/suite.py` runs them all in parts). Work in a git worktree on a new "
        f"branch `{branch}` "
        f"from main, made under your own folder: `git -C {repo} worktree add <your folder>/wt -b {branch} main`. Read first: "
        "README.md, STYLE.md and yerk_ai/words.py (every line a room or a card prints), abilities.toml (the new ability gets its "
        "entry and its place in [menu]), yerk_ai/mechanics.md (one line, only when every room must know the new way), yerk_ai/mcp_server.py and "
        "yerk_ai/daemon.py (the tools a room calls), budgets.toml (changed only where one of its bound tests fails for the change, "
        "the code ceiling, Yerk's own tools or the recall census: that bound raised, with one dated line of why; a line measured "
        "outside the package, a plug-in's tools, raised with its dated reason as before).\n\n"
        + plugged(offered or {}, there or {}, branch) +
        "## What done looks like\n"
        "1. The ability built once, the one best way, in Yerk itself, so one deploy gives every room the same way: never a "
        "workaround for one room, a script in a room's folder, or a rule telling rooms to improvise.\n"
        "2. Tests in the existing style for what it does and for the wall the asks above hit; the full suite green (`uv run python tests/suite.py`, its "
        "exit status read, never through `| tail`; one run of it at a time, and the pr-check runs it itself; a part killed for memory, once more "
        "with `--parts 2`; a tree without tests/suite.py, cut before it, `uv run pytest -q`); ruff and mypy clean. Every person, place, handle and "
        "id in a test, a fixture, a doc or the change's record is a "
        "placeholder, never one from the asks above. The repository is public: a fixture is an invented sentence in a neutral setting, never a room's ask, "
        "reply or message with its names changed, and no test, comment, doc, commit message or branch name carries the owner's quoted words, a date or clock "
        "time of their messages, a room's own name, or a real figure, ticket number or address.\n3. A sentence on the ability in docs/GUIDE.md, no count, under the "
        f"section it belongs to (README.md is the front page and takes none), a new file changes/{branch}.md holding this change's block (never an edit "
        f"of CHANGELOG.md; changes/README.md has its shape) and the abilities.toml entry.\n4. Committed on `{branch}`. Never "
        "merge, push, open a PR or deploy: a worker's gate refuses a push and a PR, the branch reaches its pull request from outside this run, and the "
        f"owner's cold read decides the merge.\n5. REPORT.md's first line: `PR <number>: <what it adds>` when `gh pr list --head {branch}` shows one, else "
        f"`branch {branch} at <short sha>: <what it adds>`, or `no branch: <why>`; then the files changed, the test counts and every decision you made."
        + PICK * rehearse + "\n\n"
        "## Leave alone\n"
        "The owner's private folder and Yerk's state folder, every room's files, other branches, the running daemon. Surgical "
        "edits, never a whole file rewritten. Your last message is the deliverable: REPORT.md's first line and the test "
        "counts, with no tool call after it.\n" + RULES.format(check=check, wait=waits(wait)))


RULES = ("\n## Every commit\n- {check}\n{wait}- Never amend, squash or rebase a commit once it is made: every commit is pushed within seconds.\n- No Agent tool "
         "and no subagents: read with grep and sed yourself.\n- A commit message is public the second it is pushed: say what changed and why in the code's "
         "terms, never who asked, when, where or in which words; when a hook refuses a message, reword it, never --no-verify.\n")


def waiter(conf: dict[str, Any], repo: Path, slots: str = "", kept: bool = False) -> str:
    """The command a need worker runs each test command through while [needs] hold is set (hold.py, run by the daemon's own
    interpreter and checkout, as the deploy's askpass is), with the file and its two minutes, each part quoted for a shell;
    the caller's own PYTHONPATH rides along (hold.CALLER) and is handed back to the command. "" when no hold is set or its
    path is not one a shell may be handed (hold.usable; Pipeline.hold refuses the rest before it comes here) or its folder
    holds more than the hold file (hold.alone: the unit is not shown it then, so a waiter would wait on nothing), and no
    test slots are set. With [needs] test_slots K set and `slots` its folder (Pipeline.slots), the waiter takes one of the
    K slots first (hold.main --slots, --of), slot 0 only for `kept`, the workers of the need landing now."""
    f = str(conf.get("hold") or "")
    use = bool(f.strip()) and not hold.usable(f) and not hold.alone(f)
    k = hold.slots(conf.get("test_slots")) if slots else 0
    if not use and not k:
        return ""
    within, wait = hold.minutes(conf.get("hold_minutes"), hold.MINUTES), hold.minutes(conf.get("hold_wait_minutes"), hold.WAIT_MINUTES)
    q = shlex.quote
    return (f'{hold.CALLER}="${{PYTHONPATH-}}" PYTHONPATH={q(str(repo))} {q(sys.executable)} -P -m yerk_ai.hold '
            + (f"--file {q(f)} --minutes {q(f'{within:g}')} " if use else "") + f"--wait {q(f'{wait:g}')}"
            + (f" --slots {q(slots)} --of {k}" + " --kept" * kept if k else ""))


def waits(cmd: str) -> str:
    """A brief's line on the hold (`waiter`): every test run through it, and what its exit 75 asks; "" with no hold set."""
    return (f"- The machine this runs on gives way while its owner uses it: run every test command (the suite, one test, the "
            f"pr-check) through `{cmd} -- <command>`, as `{cmd} -- uv run python tests/suite.py`. Its exit {hold.WAITED} means the machine "
            "is held and nothing was started: wait five minutes and run it again, up to three times; if it still holds, go on "
            "with everything that needs no test run and say in REPORT.md's first line that the tests could not run because the "
            "machine was held.\n") if cmd else ""


def checked(tool: str) -> str:
    """The pr-check line every brief carries: [needs] pr_check names the install's checker, else the checks by hand."""
    return (f"Before your last commit run `{tool} <your worktree>` and fix until it prints ALL PASS; answer each line it prints that "
            "begins `NOTE weaker:` in one sentence in REPORT.md." if tool else
            "Before your last commit run the full suite (`uv run python tests/suite.py`), ruff and mypy in your worktree and fix until all "
            "three are clean.")


def where(r: dict[str, Any], repo: Path) -> str:
    return (f"Repo {repo}, pull request {r.get('pr')} from branch `{r.get('branch') or ''}` at {str(r.get('head') or '')[:7]}. "
            f"Make your own worktree at that head under your folder: `git -C {repo} fetch origin` then `git -C {repo} worktree "
            f"add <your folder>/wt {r.get('branch') or r.get('head')}`.\n\n")


COMMAND = ("`rehearse: <command>`, the one command that does on a real install the work this change changes (`yerk retention`, `yerk room erase NAME`, "
           "`yerk jobs sync`), or `rehearse: none, <why>` when nothing a command starts reaches it (a turn's own path, a channel)")
PICK = (" Its last line is the command you would pick to run this change for real over a throwaway copy of an install, as one to a part where a mistake costs "
        f"the most is run before a person reads it: {COMMAND}.")
REHEARSE = ("\n## The second line\nThis change touches a part where a mistake costs the most, so once you say `merge` it is rehearsed before a person reads it: one "
            "command is run for real by this change's own code over the owner's own install, with its real sizes and leftovers. Every write is thrown away, and "
            "there is no network, no model and no running daemon in there, so a real form is as safe as a dry one and tells more. You name that command, from "
            f"what you read and never because the builder says so: REPORT.md's SECOND line is exactly {COMMAND}. One plain command with its arguments: no shell "
            "reads it, so no `&&`, pipe or variable, and nothing after it on the line. Give a real name where NAME stands, or say `none` when you cannot learn one.\n")


def read_brief(r: dict[str, Any], repo: Path, check: str, wait: str = "", rehearse: bool = False) -> str:
    """The cold read: a fresh worker, never the builder, reads the PR against main and says merge, fix first or unsure on line one (pipeline.py acts on it),
    and for a change that is rehearsed (`rehearse`) names its command on line two (`rehearsal` reads it).
    Its test runs go through the hold's waiter as a builder's and a fix worker's do (`waits`): none with no hold set."""
    return (f"# Yerk: the cold read of PR {r.get('pr')}, need {r['n']} of {r['day']}: \"{r['ability']}\"\n\n"
            "The rooms filed it so:\n\n" + "".join(filed(a) + "\n" for a in r["asks"]) + "\n" + where(r, repo) + carried(r) +
            "Read the diff against main (`git diff origin/main...HEAD` in the worktree) as a reviewer who did not write it: does it build the ability once "
            "for every room, with tests, in the repo's style (README.md, STYLE.md), and break nothing? The repository is public: a fixture taken from a "
            "real conversation (its names changed or not), the owner's quoted words, a room's own name, or a real figure or number in a test, comment, doc "
            f"or commit message is `fix first`. {checked(check)}\n" + waits(wait) + "\nYour REPORT.md's first line is exactly one of `merge`, `fix first: <why>`, `unsure: "
            "<why>`, and the rest is what you read. Never merge, push, open a PR or deploy, and change no file in the repo.\n" + REHEARSE * rehearse)


def rehearsal(line: str) -> tuple[list[str], str]:
    """(the command a cold read's second line names, as an argument list, "") or ([], why it is not rehearsed): the line is not there, says
    `none`, or is no one plain command (it does not split, or holds what only a shell reads)."""
    m = re.fullmatch(r"[`*]*rehearse[`*]*:[`*]*(.*)", line.strip(), re.I | re.S)
    if not (what := m[1].strip().strip("`").strip() if m else ""):     # the line or its command as code, as a report writes one
        return [], words.NEED_NO_COMMAND
    if (none := re.fullmatch(r"none\b[\s,.:;]*(.*)", what, re.I | re.S)):
        return [], words.NEED_NONE_REACHES + f" ({words.line(none[1], 160)})" * bool(none[1])
    try:
        lex = shlex.shlex(what, posix=True, punctuation_chars=True)      # an operator outside quotes is a word of its own here
        lex.whitespace_split, lex.commenters = True, ""
        command = [] if any(SHELL.fullmatch(w) for w in lex) else shlex.split(what)
    except ValueError:                                     # a quote nothing closes
        command = []
    return (command, "") if command and "=" not in command[0] else ([], words.NEED_BAD_COMMAND.format(line=words.line(what, 80)))


MAINS_TOO = " (main's run has it too, so it is not this branch's to mend)"           # beside a traceback of both runs (Pipeline.frames)


def rehearsal_failed(command: list[str], how: str, frames: list[str], main: str, so: str) -> str:
    """What a fix worker is told of a rehearsal that failed: the command, its exit or its cap (`how`), `frames` (Pipeline.frames), and how the
    run of it by main's own code, the commit `main`, ended (`so`)."""
    return (words.NEED_REHEARSAL_FAILED.format(command=f"`{shlex.join(command)}`", how=how) + "\n\nA rehearsal runs that command once with this branch's own code over "
            "a real install: its real sizes and leftovers (hundreds of thousands of files or rows where a test has three), every write thrown away, no network, "
            "no model and no running daemon. What it printed is the owner's own data and your commits are public, so this is all you are told of it, each "
            "traceback's frames in yerk_ai and its exception's class:\n" + "".join(f"- {x}\n" for x in frames or ["it printed no traceback"]) +
            f"\nMain's own code ({main[:11]}) then ran the same command over the same install, to tell this branch's fault from the install's: {so}.\n"
            "\nMake it happen on a made-up install of such sizes, mend it, and keep that as a test. Never look in the real install for it.")


def fix_brief(r: dict[str, Any], repo: Path, check: str, what: str, offered: dict[str, dict[str, str]] | None = None,
              wait: str = "") -> str:
    """A fix worker: the failing checks as GitHub gives them, or the cold read's why, fixed with a new commit on the branch,
    or on the plug-in's branch when the fix lives in a plug-in (`plugged`)."""
    return (f"# Yerk: fix PR {r.get('pr')}, need {r['n']} of {r['day']}: \"{r['ability']}\"\n\n" + where(r, repo) +
            plugged(offered or {}, dict(r.get("plugins") or {}), f"need-{r['day']}-{r['n']}") +
            f"What to fix:\n{what}\n\nReproduce it first (the suite in parts, on that Python through `uv run --python X python tests/suite.py` "
            "when uv has it). Fold origin/main in first when the branch is behind it. Fix it with a NEW commit on the branch, never an amend, "
            "a squash or a rebase: every commit on the branch is pushed within seconds. Never push, open a PR, merge or deploy.\n"
            + RULES.format(check=checked(check), wait=waits(wait)) + "\nYour REPORT.md's first line is `fixed: <short sha>` or `cannot: <why>`.\n")


def fold_brief(r: dict[str, Any], repo: Path, check: str, offered: dict[str, dict[str, str]] | None = None, wait: str = "") -> str:
    """A fold worker ([needs] at_once above 1, Pipeline.fold): at the need's turn to land its head does not hold origin/main,
    so main is folded in with a new commit and the shared papers settled on the merged tree. What a fix worker is handed
    (where, plug-ins), never the asks; no fix is counted for it."""
    own = r.get("branch") or f"need-{r['day']}-{r['n']}"
    return (f"# Yerk: fold origin/main into PR {r.get('pr')}, need {r['n']} of {r['day']}: \"{r['ability']}\"\n\n" + where(r, repo) +
            plugged(offered or {}, dict(r.get("plugins") or {}), f"need-{r['day']}-{r['n']}") +
            f"Other needs are built at the same time as this one, and main moved since its branch was cut. {words.NEED_FOLD}. Then "
            "settle the shared papers on the merged tree: every dated note in budgets.toml kept, both sides; a figure both sides "
            "wrote there main's, a bound raised only where the merged tree's own test fails for it (one dated line of why), and a "
            "line measured outside the package measured again only where both sides moved it; CHANGELOG.md and changes/ are "
            f"main's, and the branch's own record is its one file, changes/{own}.md (a block it still has in CHANGELOG.md moves "
            "there); then `uv run yerk docs own` writes the pages it owns again, never merged by hand. Change "
            "nothing in the need's own code but what a conflict asks. A new commit, never an amend, a squash or a rebase: every "
            "commit on the branch is pushed within seconds. Never push, open a PR, merge or deploy.\n"
            + RULES.format(check=checked(check), wait=waits(wait)) + "\nYour REPORT.md's first line is `fixed: <short sha>` or `cannot: <why>`.\n")
