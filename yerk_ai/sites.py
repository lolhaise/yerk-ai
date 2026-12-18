"""The keeper for outside sites: one keeper per outside site family on this connection (`yerk sites`).

The rule: a family is every host one wall stands in front of. Every batch asks the keeper once before it starts (`ask`);
a 429 or a challenge page met from this connection by any caller pauses that family for every caller until a time the
keeper names (`tell`); a person's application never asks, never reads a pause and never waits: the room's browser only
tells, on a side road nothing waits on (`inflight`, `tell`); the largest asks go to the room that owns the families, as the
lines `pending` prints. Every caller's own rule stays under the keeper and is never removed (the web add-on's 24-hour host
rest and its minute caps among them): the keeper only adds a pause, a budget and a wait.

FAMILIES, the one table the tree holds, names each family by its host suffixes, as data: no number, room or caller of an
install. The budgets, paces and the owning room are the install's [sites] settings; with no [sites] table the keeper is
off, as with <state>/sites/keeper.off, read first by every call: every ask goes, every tell is kept and pauses nothing.
The state is one SQLite file, <state>/sites/keeper.sqlite (made 0600 in a 0700 folder; WAL, every write one BEGIN IMMEDIATE
transaction with a 5 s busy wait), and now.json beside it, rewritten inside every write (a temp file and a rename, 0600): what every other reader
reads, never the database, so a restart loses nothing; it names families, suffixes and times, never a room, a caller, an
ask's words or a notice. A night's budget is spent by what is granted, never given back by a batch's report (`done`).
Standard library only; its folder, settings and clock passed in.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

FAMILIES: dict[str, tuple[str, ...]] = {
    "workday": ("myworkdayjobs.com", "myworkdaysite.com", "myworkday.com"), "greenhouse": ("greenhouse.io",),
    "lever": ("lever.co",), "ashby": ("ashbyhq.com",),
    "successfactors": ("successfactors.com", "successfactors.eu", "sapsf.com", "sapsf.eu"), "oracle": ("oraclecloud.com",),
    "smartrecruiters": ("smartrecruiters.com",), "bamboohr": ("bamboohr.com",), "taleo": ("taleo.net",), "icims": ("icims.com",),
    "ukg": ("ukg.net", "ultipro.com"), "rippling": ("rippling.com",), "workable": ("workable.com",), "breezy": ("breezy.hr",),
    "jazzhr": ("applytojob.com", "jazzhr.com"), "linkedin": ("linkedin.com",), "indeed": ("indeed.com",),
    "glassdoor": ("glassdoor.com",)}
OFF, DB, NOW = "keeper.off", "keeper.sqlite", "now.json"
GO, WAIT, NO, DOWN = 0, 75, 1, 69                       # the exit codes: go, wait (EX_TEMPFAIL), no, the keeper unreachable
NO_PRIVATE = "no private folder: pass --private or set $YERK_PRIVATE"   # the why of every call that has none (main)
LARGE = 3000                                            # a watched family's large ask, unless [sites.FAMILY] large says
HOUR, DAY = 3600.0, 86400.0
INFLIGHT, YIELD, HELD = 15 * 60.0, 10 * 60.0, 10 * 60.0  # an application kept, the batches' yield after it, a held ask's look
SCHEMA = """
CREATE TABLE IF NOT EXISTS pause (id INTEGER PRIMARY KEY, family TEXT, until REAL, why TEXT, caller TEXT, at REAL,
    lifted_by TEXT, lifted_at REAL, lift_why TEXT);
CREATE TABLE IF NOT EXISTS ask (id INTEGER PRIMARY KEY, caller TEXT, family TEXT, kind TEXT, n INTEGER, by_at REAL, why TEXT,
    at REAL, answer TEXT, granted INTEGER, go_at REAL, standing_id INTEGER, done_sent INTEGER, done_429 INTEGER,
    done_challenge INTEGER, done_at REAL, answered_by TEXT);
CREATE TABLE IF NOT EXISTS standing (id INTEGER PRIMARY KEY, caller TEXT, family TEXT, per_night INTEGER, window TEXT,
    given_by TEXT, why TEXT, at REAL, ask_id INTEGER);
CREATE TABLE IF NOT EXISTS inflight (room TEXT, family TEXT, until REAL, PRIMARY KEY (room, family));
CREATE TABLE IF NOT EXISTS tell (id INTEGER PRIMARY KEY, at REAL, caller TEXT, family TEXT, host TEXT, what TEXT, rung TEXT);
CREATE TABLE IF NOT EXISTS notice (id INTEGER PRIMARY KEY, at REAL, line TEXT, printed_at REAL);
"""


def host_of(url: str) -> str:
    try:
        return (urlsplit(url if "//" in url else f"//{url}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def family_of(host: str, families: dict[str, tuple[str, ...]] | None = None) -> str:
    """The family a host is in, by its suffixes; "" for a host in none."""
    h = host.lower().rstrip(".")
    return next((f for f, sufs in (families or FAMILIES).items() if any(h == s or h.endswith(f".{s}") for s in sufs)), "")


def inside(window: str, at: datetime) -> bool:
    """Whether `at`'s local time of day is in HH:MM-HH:MM, which may run past midnight."""
    a, b = ((int(x[:2]) * 60 + int(x[3:5])) for x in window.split("-"))
    m = at.hour * 60 + at.minute
    return a <= m < b if a < b else (m >= a or m < b)


class Keeper:
    """The keeper on one folder (<state>/sites), with the install's [sites] table (anything but a table: none, the keeper
    off), a clock that answers an aware local time, and the family table (FAMILIES unless a test names its own)."""

    def __init__(self, folder: Path, conf: Any, now: Callable[[], datetime], families: dict[str, tuple[str, ...]] | None = None):
        self.folder, self.now, self.families = Path(folder), now, families or FAMILIES
        self.conf: dict[str, Any] | None = conf if isinstance(conf, dict) else None

    def off(self) -> bool:
        return self.conf is None or (self.folder / OFF).exists()

    def fam(self, family: str) -> dict[str, Any]:
        t = (self.conf or {}).get(family)
        return t if isinstance(t, dict) else {}

    def kept(self, family: str) -> bool:
        return isinstance(self.fam(family).get("per_night"), int)

    def owner_or_room(self, who: str) -> bool:
        return who == "owner" or bool(who) and who == str((self.conf or {}).get("room") or "")

    def iso(self, t: float | None) -> str | None:
        return None if t is None else datetime.fromtimestamp(t, self.now().tzinfo).isoformat(timespec="seconds")

    def night(self, at: datetime) -> tuple[float, float]:
        """The night `at` is in, 04:00 to 04:00 local, as (start, end)."""
        s = at.replace(hour=4, minute=0, second=0, microsecond=0)
        s -= timedelta(days=1) if s > at else timedelta()
        return s.timestamp(), (s + timedelta(days=1)).timestamp()

    def when(self, by: str, at: datetime) -> float:
        """--by: a local ISO time, or HH:MM for its next coming."""
        if len(by) == 5 and by[2] == ":":
            t = at.replace(hour=int(by[:2]), minute=int(by[3:]), second=0, microsecond=0)
            return (t + timedelta(days=1) if t <= at else t).timestamp()
        t = datetime.fromisoformat(by)
        return (t if t.tzinfo else t.replace(tzinfo=at.tzinfo)).timestamp()

    def connect(self, **how: Any) -> sqlite3.Connection:
        """The database, in its folder made 0700; the file made 0600 before SQLite first opens it, never another's to read for a
        moment, and its -wal and -shm made with the file's mode."""
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(self.folder / DB, os.O_RDWR | os.O_CREAT, 0o600))
        return sqlite3.connect(self.folder / DB, timeout=5, **how)

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One BEGIN IMMEDIATE transaction; now.json rewritten inside it, so two writers never leave an older one last."""
        with closing(self.connect(isolation_level=None)) as c:
            c.execute("PRAGMA busy_timeout = 5000")
            c.execute("PRAGMA journal_mode = WAL")
            c.executescript(SCHEMA)
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                self.publish(c)
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise

    def snapshot(self, c: sqlite3.Connection) -> dict[str, Any]:
        t, off, out = self.now().timestamp(), self.off(), {}
        for f, sufs in self.families.items():
            p = None if off else c.execute("SELECT max(until) FROM pause WHERE family = ? AND lifted_at IS NULL AND until > ?", (f, t)).fetchone()[0]
            y = None if off else c.execute("SELECT max(until) FROM inflight WHERE family = ? AND until + ? > ?", (f, YIELD, t)).fetchone()[0]
            out[f] = {"suffixes": list(sufs), "kept": self.kept(f), "paused_until": self.iso(p), "yield_until": self.iso(y and y + YIELD),
                      "pace_s": self.fam(f).get("pace_s")}
        return {"at": self.iso(t), "off": off, "families": out}

    def publish(self, c: sqlite3.Connection) -> None:
        tmp = self.folder / f".{NOW}.{os.getpid()}"
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(json.dumps(self.snapshot(c)) + "\n")
        os.replace(tmp, self.folder / NOW)

    def paused(self, c: sqlite3.Connection, family: str, t: float) -> tuple[float, str] | None:
        return c.execute("SELECT until, caller FROM pause WHERE family = ? AND lifted_at IS NULL AND until > ? ORDER BY until DESC",
                         (family, t)).fetchone()

    def tell(self, what: str, caller: str, url: str = "", family: str = "", rung: str = "") -> dict[str, Any]:
        """A 429 or a challenge from this connection (no rung, or a local one) pauses the family: to the later of the next
        04:00 and twelve hours from now, or 72 hours when its last pause ended less than 7 days ago. Kept either way."""
        now, host = self.now(), host_of(url)
        t, fam = now.timestamp(), family or family_of(host, self.families)
        with self.write() as c:
            c.execute("INSERT INTO tell (at, caller, family, host, what, rung) VALUES (?, ?, ?, ?, ?, ?)", (t, caller, fam, host, what, rung))
            if self.off() or fam not in self.families or what not in ("429", "challenge") or rung.upper().startswith("L") or self.paused(c, fam, t):
                return {"answer": "kept", "family": fam, "paused_until": None}
            last = c.execute("SELECT max(coalesce(lifted_at, until)) FROM pause WHERE family = ?", (fam,)).fetchone()[0]
            nxt = now.replace(hour=4, minute=0, second=0, microsecond=0)
            nxt += timedelta(days=1) if nxt <= now else timedelta()
            until = t + 72 * HOUR if last is not None and t - last < 7 * DAY else max(nxt.timestamp(), t + 12 * HOUR)
            c.execute("INSERT INTO pause (family, until, why, caller, at) VALUES (?, ?, ?, ?, ?)", (fam, until, what, caller, t))
            self.notice(c, t, f"keeper: {fam} paused until {self.iso(until)}: {caller} met a {what}{f' on {host}' if host else ''}. "
                              f"Lift it: yerk sites lift --family {fam} --by owner|ROOM --why WORDS")
            return {"answer": "paused", "family": fam, "paused_until": self.iso(until)}

    def notice(self, c: sqlite3.Connection, t: float, line: str) -> None:
        c.execute("INSERT INTO notice (at, line) VALUES (?, ?)", (t, line))

    def inflight(self, room: str, url: str) -> dict[str, Any]:
        """An application on a family's host: (room, family) kept 15 minutes, renewed by the next; batches yield 10 after."""
        t, fam = self.now().timestamp(), family_of(host_of(url), self.families)
        if not fam:
            return {"answer": "kept", "family": ""}
        with self.write() as c:
            c.execute("INSERT OR REPLACE INTO inflight (room, family, until) VALUES (?, ?, ?)", (room, fam, t + INFLIGHT))
        return {"answer": "kept", "family": fam, "yield_until": None if self.off() else self.iso(t + INFLIGHT + YIELD)}

    def used(self, c: sqlite3.Connection, where: str, arg: Any, night: tuple[float, float]) -> int:
        """What the night has granted (a family's, or a standing grant's): never what a batch says it sent, so no report gives
        a grant back to the night."""
        return int(c.execute(f"SELECT coalesce(sum(granted), 0) FROM ask WHERE {where} = ? AND answer = 'go' AND go_at >= ? AND go_at < ?",
                             (arg, *night)).fetchone()[0])

    def ask(self, n: int, by: str, caller: str, family: str = "", url: str = "", kind: str = "batch", why: str = "") -> tuple[int, dict[str, Any]]:
        """One ask a batch: (exit code, its line)."""
        now = self.now()
        t, fam = now.timestamp(), family or family_of(host_of(url), self.families)
        if self.off() or fam not in self.families:                # off, or no family: go, kept when the folder takes it
            try:
                with self.write() as c:
                    ask = c.execute("INSERT INTO ask (caller, family, kind, n, why, at, answer, granted, go_at) VALUES "
                                    "(?, ?, ?, ?, ?, ?, 'go', ?, ?)", (caller, fam, kind, n, why, t, n, t)).lastrowid
            except (OSError, sqlite3.Error):
                ask = None
            return GO, {"answer": "go", "id": ask, "family": fam, "granted": n, "pace_s": None,
                        "why": "the keeper is off" if self.off() else "no family"}
        by_t = self.when(by, now)
        with self.write() as c:
            def answer(code: int, word: str, ask: int | None = None, **more: Any) -> tuple[int, dict[str, Any]]:
                if ask is None and word != "wait":
                    ask = c.execute("INSERT INTO ask (caller, family, kind, n, by_at, why, at, answer, granted, go_at) VALUES "
                                    "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (caller, fam, kind, n, by_t, why, t, word, more.get("granted"),
                                                                     t if word == "go" else None)).lastrowid
                return code, {"answer": word, "id": ask, "family": fam, **more}

            if by_t <= t:
                return answer(NO, "no", why="your by has passed")
            if (p := self.paused(c, fam, t)):
                return answer(NO, "no", why=f"paused past your by ({p[1]} met a wall)") if p[0] > by_t else \
                    answer(WAIT, "wait", at=self.iso(p[0]), why="paused")
            y = c.execute("SELECT max(until) FROM inflight WHERE family = ? AND until + ? > ?", (fam, YIELD, t)).fetchone()[0]
            if y is not None:
                return answer(WAIT, "wait", at=self.iso(y + YIELD), why="an application is in flight on this family")
            s = next((r for r in c.execute("SELECT id, per_night, window FROM standing WHERE caller = ? AND family = ? ORDER BY id DESC",
                                           (caller, fam)) if inside(r[2], now)), None)
            ask, night, conf = None, self.night(now), self.fam(fam)
            if s is None and n > int(conf.get("large") or LARGE):
                prior = c.execute("SELECT id, answer, by_at FROM ask WHERE caller = ? AND family = ? AND answer IN ('held', 'granted', "
                                  "'refused') ORDER BY id DESC", (caller, fam)).fetchone()
                if prior and prior[2] < t:
                    c.execute("UPDATE ask SET answer = 'no' WHERE id = ?", (prior[0],))
                    prior = None
                if prior and prior[1] == "refused":
                    c.execute("UPDATE ask SET answer = 'no' WHERE id = ?", (prior[0],))
                    return answer(NO, "no", prior[0], why="refused by the owning room")
                if prior and prior[1] == "held":
                    return answer(WAIT, "wait", prior[0], at=self.iso(min(prior[2], t + HELD)), why="waiting for the owning room")
                if not prior:
                    ask = c.execute("INSERT INTO ask (caller, family, kind, n, by_at, why, at, answer) VALUES (?, ?, ?, ?, ?, ?, ?, 'held')",
                                    (caller, fam, kind, n, by_t, why, t)).lastrowid
                    self.notice(c, t, f"keeper: {caller} asks for {n} requests on {fam} by {self.iso(by_t)} ({why or 'no why given'}). "
                                      f"Grant: yerk sites grant {ask} --by owner|ROOM [--standing-per-night N --window HH:MM-HH:MM]; "
                                      f"refuse: yerk sites refuse {ask} --by owner|ROOM")
                    return answer(WAIT, "wait", ask, at=self.iso(min(by_t, t + HELD)), why="a large ask: sent to the owning room")
                ask = prior[0]
            left = [n] + ([conf["per_night"] - self.used(c, "family", fam, night)] if self.kept(fam) else []) + \
                ([s[1] - self.used(c, "standing_id", s[0], night)] if s else [])
            if (granted := min(left)) <= 0:
                return answer(NO, "no", ask, why="the night's budget is spent")
            if ask is not None:
                c.execute("UPDATE ask SET answer = 'go', granted = ?, go_at = ? WHERE id = ?", (granted, t, ask))
            code, line = answer(GO, "go", ask, granted=granted, pace_s=conf.get("pace_s"), until=self.iso(night[1]))
            if s:
                c.execute("UPDATE ask SET standing_id = ? WHERE id = ?", (s[0], line["id"]))
            return code, line

    def answered(self, ask: int, word: str, by: str, per_night: int | None = None, window: str = "") -> tuple[int, dict[str, Any]]:
        """grant or refuse an ask still waiting for the owning room, by the owner or the owning room alone, recorded with who; a
        grant with a per-night and a window also stands for the caller's same family, given by that who. An ask answered
        already is left as it is, so a late refusal never turns down a later ask."""
        if not self.owner_or_room(by):
            return NO, {"answer": "no", "id": ask, "why": "only the owner or the owning room grants or refuses an ask"}
        with self.write() as c:
            row = c.execute("SELECT caller, family, answer FROM ask WHERE id = ?", (ask,)).fetchone()
            if not row or row[2] != "held":
                return NO, {"answer": "no", "id": ask, "why": f"ask {ask} waits for no answer ({row[2]})" if row else "no such ask"}
            c.execute("UPDATE ask SET answer = ?, answered_by = ? WHERE id = ?", (word, by, ask))
            if word == "granted" and per_night is not None and window:
                inside(window, self.now())
                c.execute("INSERT INTO standing (caller, family, per_night, window, given_by, why, at, ask_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (*row[:2], per_night, window, by, f"ask {ask}", self.now().timestamp(), ask))
            return GO, {"answer": word, "id": ask, "family": row[1], "by": by}

    def standing(self, caller: str, family: str, per_night: int, window: str, by: str, why: str) -> tuple[int, dict[str, Any]]:
        """A standing grant seeded with no ask, by the owner or the owning room alone."""
        if not self.owner_or_room(by) or family not in self.families:
            return NO, {"answer": "no", "why": "only the owner or the owning room seeds a standing grant, for a family the keeper knows"}
        inside(window, self.now())
        with self.write() as c:
            sid = c.execute("INSERT INTO standing (caller, family, per_night, window, given_by, why, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (caller, family, per_night, window, by, why, self.now().timestamp())).lastrowid
        return GO, {"answer": "granted", "standing": sid, "family": family}

    def lift(self, family: str, by: str, why: str) -> tuple[int, dict[str, Any]]:
        if not self.owner_or_room(by):
            return NO, {"answer": "no", "family": family, "why": "only the owner or the owning room lifts a pause"}
        t = self.now().timestamp()
        with self.write() as c:
            done = c.execute("UPDATE pause SET lifted_by = ?, lifted_at = ?, lift_why = ? WHERE family = ? AND lifted_at IS NULL AND until > ?",
                             (by, t, why, family, t)).rowcount
        return (GO, {"answer": "lifted", "family": family, "by": by}) if done else (NO, {"answer": "no", "family": family, "why": "not paused"})

    def done(self, ask: int, sent: int, r429: int, challenges: int) -> tuple[int, dict[str, Any]]:
        with self.write() as c:
            n = c.execute("UPDATE ask SET done_sent = ?, done_429 = ?, done_challenge = ?, done_at = ? WHERE id = ?",
                          (sent, r429, challenges, self.now().timestamp(), ask)).rowcount
        return (GO, {"answer": "done", "id": ask}) if n else (NO, {"answer": "no", "id": ask, "why": "no such ask"})

    def pending(self) -> list[str]:
        with self.write() as c:
            rows = c.execute("SELECT id, line FROM notice WHERE printed_at IS NULL ORDER BY id").fetchall()
            c.executemany("UPDATE notice SET printed_at = ? WHERE id = ?", [(self.now().timestamp(), i) for i, _ in rows])
        return [line for _, line in rows]

    def state(self, write: bool = False) -> dict[str, Any]:
        if write:
            with self.write() as c:
                return self.snapshot(c)
        with closing(self.connect()) as c:
            c.executescript(SCHEMA)
            return self.snapshot(c)


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:            # one line, no usage block: a tell's caller reads one line at most
        raise ValueError(message)


def parser() -> argparse.ArgumentParser:
    common = Parser(add_help=False)
    common.add_argument("--private", help="private folder (default: $YERK_PRIVATE; with neither, every action refuses)")
    common.add_argument("--state", help="state folder (default: $YERK_STATE, else ~/.local/state/yerk)")
    p = Parser(prog="yerk sites", description="the keeper for outside sites: one JSON line; exit 0 go, 75 wait, "
                                "1 no, 69 the keeper cannot be read or written")
    sub = p.add_subparsers(dest="do", required=True)
    a = sub.add_parser("ask", parents=[common], help="one ask a batch, before it starts")
    a.add_argument("--family", default="")
    a.add_argument("--url", default="")
    a.add_argument("--n", type=int, required=True)
    a.add_argument("--by", required=True, help="a local ISO time, or HH:MM for its next coming")
    a.add_argument("--caller", required=True)
    a.add_argument("--kind", default="batch")
    a.add_argument("--why", default="")
    d = sub.add_parser("done", parents=[common], help="a batch's end, with its counts")
    for k in ("--id", "--sent", "--r429", "--challenges"):
        d.add_argument(k, type=int, required=True)
    t = sub.add_parser("tell", parents=[common], help="a 429, a challenge or a 403 met: never fails its caller")
    t.add_argument("--url", default="")
    t.add_argument("--family", default="")
    t.add_argument("--what", choices=["429", "challenge", "403"], required=True)
    t.add_argument("--caller", required=True)
    t.add_argument("--rung", default="")
    i = sub.add_parser("inflight", parents=[common], help="an application on a family's host: never fails its caller")
    i.add_argument("--room", required=True)
    i.add_argument("--url", required=True)
    g = sub.add_parser("grant", parents=[common], help="grant ID --by owner|ROOM [--standing-per-night N --window HH:MM-HH:MM], or a "
                       "standing grant seeded: --standing --caller NAME --family F --per-night N --window HH:MM-HH:MM --by owner|ROOM --why WORDS")
    g.add_argument("id", type=int, nargs="?")
    g.add_argument("--standing-per-night", type=int)
    g.add_argument("--standing", action="store_true")
    for k in ("--caller", "--family", "--window", "--by", "--why"):
        g.add_argument(k, default="")
    g.add_argument("--per-night", type=int)
    r = sub.add_parser("refuse", parents=[common], help="refuse a held ask: refuse ID --by owner|ROOM")
    r.add_argument("id", type=int)
    r.add_argument("--by", default="")
    li = sub.add_parser("lift", parents=[common], help="lift a family's pause: the owner or the owning room alone")
    for k in ("--family", "--by", "--why"):
        li.add_argument(k, required=True)
    sub.add_parser("pending", parents=[common], help="each notice not printed yet, one plain line each, then marked printed")
    s = sub.add_parser("state", parents=[common], help="every family's line, as now.json holds it")
    s.add_argument("--write", action="store_true", help="also rewrite now.json from the tables")
    return p


def run(o: argparse.Namespace, k: Keeper) -> tuple[int, Any]:
    if o.do == "ask":
        return k.ask(o.n, o.by, o.caller, o.family, o.url, o.kind, o.why)
    if o.do == "tell":
        return GO, k.tell(o.what, o.caller, o.url, o.family, o.rung)
    if o.do == "inflight":
        return GO, k.inflight(o.room, o.url)
    if o.do == "grant" and o.standing:
        return k.standing(o.caller, o.family, o.per_night or 0, o.window, o.by, o.why)
    if o.do == "grant" and o.id is not None:
        return k.answered(o.id, "granted", o.by, o.standing_per_night, o.window)
    if o.do in ("grant", "refuse"):
        return k.answered(o.id, "refused", o.by) if o.id is not None else (NO, {"answer": "no", "why": "grant ID, or grant --standing"})
    if o.do == "lift":
        return k.lift(o.family, o.by, o.why)
    if o.do == "done":
        return k.done(o.id, o.sent, o.r429, o.challenges)
    if o.do == "pending":
        return GO, k.pending()
    return GO, k.state(o.write)


def main(argv: list[str], where: Callable[[str | None, str | None], tuple[Path, Any] | None], now: Callable[[], datetime],
         families: dict[str, tuple[str, ...]] | None = None) -> int:
    """`yerk sites ...`: `where(state, private)` names the keeper's folder and the install's [sites], or None for a call with
    no private folder of the install's: then every action refuses before anything is read or written, the NO_PRIVATE line
    and exit 69 (tell and inflight 0). One JSON line out (pending: its plain lines). tell and inflight never fail a caller:
    any error is one line on stderr and exit 0."""
    soft = bool(argv) and argv[0] in ("tell", "inflight")
    try:
        o = parser().parse_args(argv)
    except ValueError as e:
        print(f"yerk sites: {e}", file=sys.stderr) if soft else print(json.dumps({"answer": "no", "why": f"usage: {e}"}))
        return 0 if soft else 2
    try:
        if (w := where(o.state, o.private)) is None:           # settings not the install's: no answer on them, none in its state
            code, out = (0 if soft else DOWN), {"answer": "no", "why": NO_PRIVATE}
        else:
            code, out = run(o, Keeper(*w, now, families))
    except Exception as e:                                   # tell and inflight: never their caller's failure
        if soft:
            print(f"yerk sites {o.do}: not kept ({type(e).__name__}: {e})", file=sys.stderr)
            return 0
        code, out = (NO, {"answer": "no", "why": f"{type(e).__name__}: {e}"}) if isinstance(e, ValueError) else \
            (DOWN, {"answer": "down", "why": f"the keeper cannot be read or written ({type(e).__name__}: {e})"})
    if out or not isinstance(out, list):
        print("\n".join(out) if isinstance(out, list) else json.dumps(out))
    return code
