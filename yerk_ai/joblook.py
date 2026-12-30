"""`yerk jobs look`: a room's repeating jobs looked over for those that outlived what they were booked for, a script job's line (deliver "tell", weekly)
whose text its room's own session is told. Code picks the jobs by facts it can read and lays each out, with no model; the room, which knows them,
judges and asks the owner. Nothing here calls a job stale, since most watches say nothing until their one thing happens, and nothing is removed.

- Whose: a room's that answers the owner alone, and no job made for others. In any other room nothing is printed.
- Due: a repeating job booked BOOKED days ago or more that ran RAN times since its last look, was not looked over for AGAIN days nor kept for
  jobs.KEPT_DAYS. One that no fact brings here counts as looked over; one that finds no place among the SHOWN stays due.
- The facts (Look.facts), the strongest first: a date of its own is past, what it names is gone, most of its last runs failed, it says one thing again and
  again, it speaks and the owner writes nothing, it has said nothing for long, which alone is weak and is said to be.
- Read only: the jobs file, the ledger, the runs' folders. Written: each job's own record of its looks (jobs.LOOKED), which ends with its taking."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterator
from contextlib import closing, suppress
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cached_property
from pathlib import Path
from typing import Any

from . import context, hidden, jobs, words
from .config import OWNER_AUDIENCE, load_toml, rooms
from .engine import answers
from .gates import MONTHS
from .jobs import DAY, Job
from .ledger import LOUD, Ledger
from .workers import last_message

BOOKED, RAN, AGAIN = 14, 5, 28          # days since a job was booked, its runs since its last look, days since that look: what makes it due
LONG, SHORT, NEAR = 28, 14, 7200.0      # days its runs are counted over, and its silence is long from; days its talk is; seconds the owner writes within
LAST, SAME, OFTEN = 10, 3, 10           # its last runs of which most failed; the times it said one thing; the times it spoke in SHORT days
SHOWN, WHOLE, FLOOR, PATH = 6, jobs.OUTPUT_MAX, 24, 80      # entries in one look; characters of its text; what no part of an entry is cut under; of a file's place
CUT = {"what": 200, "why": 200, "ends": 200, "last": 120, "when": 60, "names": 400}       # characters of each part
MONTH = ("(?:(?i:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)|May|MAY)")
DATE = re.compile(rf"(?<![\w/-])(?<!\w\.)(20\d\d)[-/](\d\d)[-/](\d\d)(?![\d/_-]|[A-SU-Za-z]|\.\w)|\b({MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (20\d\d)\b)?|"
                  rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({MONTH})\b\.?(?:,? (20\d\d)\b)?")
# a file's place in a job's text, behind what says that the job waits for it or writes it, and none that goes on as a pattern of many; then a room's or a
# job's name, behind what says which
PLACE = re.compile(r"""(-[efsdrwxLo] |--(?:out(?:put)?|state|seen|cache|log|save|db)[ =]|>|exists\(|(?i:\b(?:when|once|until|unless|if|whether|touch|tee|writ\w+|sav\w+|append\w*|add\w*|put\w*)\b)"""
                   r"""[^.;\n]{0,60}?)?\s*["']?((?:~|\$\{?(?:HOME|YERK_PRIVATE|YERK_STATE)\}?|(?<![\w.*?~$}/]))/[^\s"'`;|&<>()$*?{}\[\],]++)(?![$*?{\[<(])""")
NAMED = re.compile(r"(--room[ =]|\bjobs stop |\bschedule remove |\byerk-job-|\brooms? |\bjobs? |#)?\b([a-z0-9]+(?:-[a-z0-9]+)*)\b")
SURE = {"--room ": "room", "--room=": "room", "jobs stop ": "job", "schedule remove ": "job", "yerk-job-": "job"}      # a name by its form alone, in a line of yerk's
PROGRAM = re.compile(r"(?:(?:\S*/)?(?:python[\d.]*|bash|sh|node) +(?:-\S+ +)*)?(\S+)")      # what a script's line runs
SPLITS = re.compile(r"[\w-]+(?:[.,]\d+)*|\S"), re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+|\S")     # a text's words, one with hyphens whole, then in its parts


@dataclass
class Seen:
    """A job that is due, and what is on file of it in its taking now."""
    job: Job
    since: float                  # booked, as far back as is on file
    first: int                    # an id its runs begin at
    ran: int                      # its runs of the last LONG days
    said: list[dict[str, Any]]    # ... those of them that had something for the room, the newest first
    last: dict[str, Any] | None   # the last of all its runs that had
    facts: list[tuple[int, str]] = field(default_factory=list)


class Look:
    """One look over the repeating jobs of room `room` at `now`."""

    def __init__(self, private: Path, state: Path, room: str, layer: Path, led: Ledger, table: dict[str, Job], known: dict[str, Any], now: float):
        self.private, self.state, self.room, self.led, self.db, self.table, self.rooms, self.now = private, state, room, led, led.db, table, known, now
        self.roots = {x for p in (private, layer, state / "rooms" / room) for x in (os.path.normpath(p), os.path.realpath(p))}
        self.typed = sorted(float(t) for t, in self.db.execute("SELECT COALESCE(created, received) FROM inbound WHERE room = ? AND sender = 'owner' AND "
                                                               "received >= ?", (room, now - SHORT * DAY - NEAR)))

    @cached_property
    def posts(self) -> dict[str, str]:
        """The words of each post in the room, by its id, and of no card."""
        return dict(self.db.execute("SELECT message_id, body FROM deliveries WHERE room = ? AND state = 'sent' AND message_id IS NOT NULL AND body != ''", (self.room,)))

    # which are due, and what is on file of each
    def due(self) -> Iterator[Seen]:
        for name, job in ((n, j) for n, j in self.table.items() if j.room == self.room and j.when != "at" and not jobs.looks(j)):
            gen, at = jobs.taken(self.state, name), jobs.looked(self.state, name)
            if not gen or jobs.held(self.state, name) not in ("", jobs.fingerprint(job)) or not answers(jobs.stamped(self.state, name, self.room), OWNER_AUDIENCE) \
                    or self.now - at["looked"] < AGAIN * DAY or self.now - at["kept"] < jobs.KEPT_DAYS * DAY:
                continue
            first = self.edge(name, "generation IS ?", gen)           # its first run in this taking; and where that is its name's first taking, the runs from
            if (was := self.rows(name, 0, 1, before=first)) and was[0]["generation"] is None:      # before takings were kept are its own too
                first = 0
            try:
                since = min([(self.state / "jobs" / name / jobs.TAKEN).stat().st_mtime, *self.fired(name, first)])
            except OSError:                                           # taken out of the file as this is read
                continue
            if self.now - since >= BOOKED * DAY and self.count(name, max(first, self.edge(name, "fired >= ?", at["looked"]))) >= RAN:
                begin = max(first, self.edge(name, "fired >= ?", self.now - LONG * DAY))
                said = self.spoke(name, begin)
                yield Seen(job, since, first, self.count(name, begin), said, next(iter(said or self.spoke(name, first, 1)), None))

    def edge(self, name: str, holds: str, value: Any) -> int:
        """An id with each run of job `name` that `holds` is true of from it on, and none before it. A job's runs come one after another, so a time or a taking
        begins at one of them and is found by halves, never by a walk: a watch of every minute has 130,000 rows here, each a page of the disk."""
        lo, hi = 0, int(self.db.execute("SELECT MAX(id) FROM job_runs WHERE job = ?", (name,)).fetchone()[0] or 0) + 1
        while lo < hi:
            at = self.db.execute(f"SELECT id, {holds} FROM job_runs WHERE job = ? AND id >= ? AND generation IS NOT '' ORDER BY id LIMIT 1",
                                 (value, name, mid := (lo + hi) // 2)).fetchone()
            lo, hi = (lo, mid) if at is None or at[1] else (int(at[0]) + 1, hi)
        return lo

    def fired(self, name: str, at: int = 0) -> list[float]:
        """When the first run of the job from id `at` on fired, if there is one."""
        return [float(t) for t, in self.db.execute("SELECT fired FROM job_runs WHERE job = ? AND id >= ? ORDER BY id LIMIT 1", (name, at))]

    def read(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        cur = self.db.execute(sql, args)
        return [dict(zip([d[0] for d in cur.description], r)) for r in cur]

    def rows(self, name: str, at: int, most: int, before: int = 2**62) -> list[dict[str, Any]]:
        """The job's runs from id `at` on and before `before`, the newest first, `most` of them; none of no taking."""
        return self.read("SELECT * FROM job_runs WHERE job = ? AND id >= ? AND id < ? AND generation IS NOT '' ORDER BY id DESC LIMIT ?", name, at, before, most)

    def count(self, name: str, at: int) -> int:
        return int(self.db.execute("SELECT COUNT(*) FROM job_runs WHERE job = ? AND id >= ?", (name, at)).fetchone()[0])

    def spoke(self, name: str, at: int, most: int = -1) -> list[dict[str, Any]]:
        """The job's runs from id `at` on that had something for the room, the newest first: none of a job set to say nothing (`silent`), nor one made for
        others. Off the index of the runs that were no check's silence (ledger.RUN_INDEXES): `+id` keeps it from walking them all."""
        return self.read("SELECT id, fired, kind, COALESCE(deliver, ?) AS deliver, message_ids, worker, folder FROM job_runs WHERE job = ? AND generation IS NOT '' AND "
                         f"+id >= ? AND COALESCE(made, '') IN ('', ?) AND {LOUD} AND result IN ('output', 'note', 'done') AND delivery NOT LIKE 'silent%' "
                         "ORDER BY +id DESC LIMIT ?", self.table[name].deliver, name, at, OWNER_AUDIENCE, most)

    def text(self, r: dict[str, Any]) -> str:
        """What run `r` said, on one line: off its folder while that stands (a script's output, a worker's last message), else its post's words, which are the
        room's own and not a watch's where its room was told of it ("tell")."""
        said = ""
        if r["kind"] == "script":
            with suppress(OSError), open(Path(str(r["folder"] or "/nonexistent")) / "stdout", errors="replace") as f:
                said = f.read(WHOLE)
        elif r["worker"] and (w := self.led.worker_get(str(r["worker"]))):
            said = last_message(Path(str(w["staging"] or "/nonexistent"))) or str(w["result"] or "")
        return line(said) or ("" if r["deliver"] == "tell" else line(self.post(r)))

    def post(self, r: dict[str, Any]) -> str:
        """What the room saw of run `r`: its posts' words, "" where the room was told of it and had nothing to add."""
        return " ".join(x for m in str(r["message_ids"] or "").split(",") if (x := self.posts.get(m)))

    # the facts that bring a job here
    def facts(self, s: Seen) -> list[tuple[int, str]]:
        """What brings the job here, each with its place in the order, the strongest 1."""
        job, silent = s.job, (self.now - (float(s.last["fired"]) if s.last else s.since)) / DAY
        bad = [jobs.failure(r) or r["result"] in jobs.GONE or jobs.refused(r) for r in jobs.ended(self.rows(job.name, s.first, 3 * LAST))][:LAST]
        talk = Counter(t.casefold() for r in s.said[:60] if job.kind != "note" and (t := self.text(r)))                                  # a note's text is its own
        same = max(talk.values(), default=0)
        lately = [float(r["fired"]) for r in s.said if r["fired"] >= self.now - SHORT * DAY and self.post(r)]
        found = [(n, what) for n, what in enumerate((
            self.past(s), self.gone(job),
            words.LOOK_FAILED.format(n=sum(bad), of=len(bad)) if 2 * sum(bad) > len(bad) else "",
            words.LOOK_SAME.format(n=same) if same >= SAME and 2 * same > talk.total() else "",
            words.LOOK_UNHEARD.format(n=len(lately), days=SHORT) if len(lately) >= OFTEN and not any(map(self.answered, lately)) else "",
            words.LOOK_SILENT.format(days=int(silent)) if silent >= LONG and job.deliver != "silent" and s.ran >= RAN else ""), 1) if what]
        return [(n, what + words.LOOK_WEAK) for n, what in found] if [n for n, _ in found] == [6] else found

    def answered(self, at: float) -> bool:
        """Whether the owner wrote in the room within NEAR of `at`."""
        i = bisect_left(self.typed, at - NEAR)
        return i < len(self.typed) and self.typed[i] <= at + NEAR

    def past(self, s: Seen) -> str:
        """The job's own date, gone by: the last one in its `ends`, else in its text or its `why`, and there only one still to come as it was booked, since a
        day before that is where its words are from. One with no year is the first of its name from the booking on. A folder's or a file's name holds none."""
        today, booked = (datetime.fromtimestamp(t, s.job.zone).date() for t in (self.now, s.since))
        ends = dates(s.job.ends, booked)
        its = ends or [d for d in dates(f"{s.job.payload}\n{s.job.why}", booked) if d > booked]
        return (words.LOOK_ENDED if ends else words.LOOK_PAST).format(day=day(max(its), today)) if its and max(its) < today else ""

    def gone(self, job: Job) -> str:
        """What the job's text names that is not there: a room, another job, or a file of the private folder or the room's own. A file that it waits for or
        writes is no fact: that it is not there is why the job is."""
        for how, name in NAMED.findall(job.payload):
            if name not in (job.name, *self.rooms, *self.table) and (how or "-" in name):
                for what in (SURE.get(how) or ("room" if how in ("room ", "rooms ", "#") else "job"),) if how else ("room", "job"):
                    if how in SURE and "yerk" in job.payload or self.was(what, name):
                        return words.LOOK_GONE.format(what=what, name=name[:60])
        places = [(how, re.sub(r":\d+(?:-\d+)?$", "", os.path.normpath(self.at_home(at.rstrip(".:!"))))) for how, at in PLACE.findall(job.payload)
                  if not re.search(r"YYYY|%[A-Za-z]", at)]                                    # a day's file, by the pattern of its name
        for _, at in places:
            if any(at.startswith(f"{r}/") for r in self.roots) and not any(how and at == x for how, x in places) and not os.path.lexists(at):
                return words.LOOK_NO_FILE.format(at=quoted(at if len(at) <= PATH else "\N{HORIZONTAL ELLIPSIS}" + at[1 - PATH:], PATH))     # its end names it
        return ""

    def was(self, what: str, name: str) -> bool:
        """Whether a room or a job of that name was here once, by the ledger's rows: a room somebody wrote in, or a job that ran twice or more, since one that
        ran once is most often a reminder, and its name a common word."""
        sql = "SELECT 1 FROM inbound WHERE room = ? LIMIT 1" if what == "room" else "SELECT 1 FROM job_runs WHERE job = ? LIMIT 1 OFFSET 1"
        return self.db.execute(sql, (name,)).fetchone() is not None

    def at_home(self, at: str) -> str:
        """A place as the job's own shell reads it."""
        for name, value in (("YERK_PRIVATE", self.private), ("YERK_STATE", self.state), ("HOME", Path.home())):
            at = at.replace(f"${{{name}}}", str(value)).replace(f"${name}", str(value))
        return f"{Path.home()}{at[1:]}" if at.startswith("~") else at

    # the text
    def entry(self, kin: list[Seen]) -> dict[str, str]:
        """The parts of one entry, each whole and on one line (laid): a job's, or a family's, by its first and with the counts of all."""
        job, spoken = kin[0].job, [(float(s.last["fired"]), s.last) for s in kin if s.last]
        today = datetime.fromtimestamp(self.now, job.zone).date()
        at, last = max(spoken, key=lambda x: x[0]) if spoken else (0.0, None)
        ran, said = sum(s.ran for s in kin), sum(len(s.said) for s in kin)
        return {"names": ", ".join(s.job.name for s in kin), "n": str(len(kin)), "what": line(job.payload), "why": line(job.why), "ends": line(job.ends),
                "kind": words.LOOK_KINDS.get(job.deliver, job.kind) if job.kind == "script" else job.kind, "when": line(f"{job.spec} {job.tz}"),
                "did": words.LOOK_DID.format(since=day(datetime.fromtimestamp(min(s.since for s in kin), job.zone).date(), today), days=LONG, ran=words.times(ran) + " together" * (len(kin) > 1),
                                             said=words.LOOK_SAID.format(times=words.times(said)) if said else words.LOOK_MUTE if last else words.LOOK_NEVER),
                "at": f"{day((t := datetime.fromtimestamp(at, job.zone)).date(), today)} {t:%H:%M}" if last else "", "last": self.text(last) if last else "",
                "facts": "; ".join(x for _, x in kin[0].facts)}


def dates(text: str, booked: date) -> list[date]:
    """The days `text` names; one with no year is the first of that name from `booked` on."""
    out = list[date]()
    for y, m, d, name, n, year, n2, name2, year2 in DATE.findall(text):
        month = int(m) if m else 1 + next(i for i, x in enumerate(MONTHS) if x.startswith((name or name2).lower()[:3]))
        with suppress(ValueError):                        # no such day
            at = date(int(y or year or year2 or booked.year), month, int(d or n or n2))
            out.append(at if y or year or year2 or at >= booked else at.replace(year=at.year + 1))
    return out


def day(d: date, today: date) -> str:
    return f"{d:%b} {d.day}" + f" {d.year}" * (d.year != today.year)


def line(text: str) -> str:
    """`text` on one line, with no character a screen does not show."""
    return " ".join(hidden.out(text).split())


def quoted(text: str, most: int) -> str:
    """Words that are not the look's own, on one line in double quotes and cut at `most`: a quote mark in them is escaped, as JSON does it, so nothing in them
    ends the quote or begins a line, where the look's own words stand."""
    return json.dumps(text if len(text := line(text)) <= most else text[:most - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}", ensure_ascii=False)


def alike(a: str, b: str) -> str:
    """The one word or number of `a` that has another in its place in `b`, each time it comes; "" where they differ in more, or in none."""
    for split in SPLITS:
        x, y = split.findall(a), split.findall(b)
        if len(x) == len(y) and len(other := {p for p in zip(x, y) if p[0] != p[1]}) == 1:
            return str(other.pop()[0])
    return ""


def program(job: Job) -> str:
    """The name of the program a script's line runs: two of one folder are two jobs, whatever else of their lines is alike."""
    return os.path.basename(m[1]) if job.kind == "script" and (m := PROGRAM.match(job.payload.strip())) else ""


def families(seen: list[Seen]) -> list[list[Seen]]:
    """The jobs in their order, and as one those that the same fact brought here and whose text differs from the first's in one and the same word or number."""
    out, left = list[list[Seen]](), list(seen)
    while left:
        first, kin = left.pop(0), dict[str, list[Seen]]()
        for s in left:
            if (s.facts[0][0], s.job.kind, program(s.job)) == (first.facts[0][0], first.job.kind, program(first.job)) and (word := alike(first.job.payload, s.job.payload)):
                kin.setdefault(word, []).append(s)
        most = max(kin.values(), key=len, default=[])
        left = [s for s in left if s not in most]
        out.append([first, *most])
    return out


def laid(n: int, e: dict[str, str], cut: dict[str, int]) -> str:
    """Entry `n` as the room reads it, each part cut at its `cut`: what it is, why it was made, what it did, what brought it here."""
    names = e["names"].split(", ")
    while len(names) > 1 and len(", ".join(names)) > cut["names"]:
        names.pop()
    more = int(e["n"]) - len(names)
    who = names[0] if e["n"] == "1" else words.LOOK_FAMILY.format(n=e["n"], names=", ".join(names) + f" and {more} more" * (more > 0))
    when = e["when"] if len(e["when"]) <= cut["when"] else e["when"][:cut["when"] - 1] + "\N{HORIZONTAL ELLIPSIS}"
    why, ends = (quoted(e[k], cut[k]) if e[k] else "" for k in ("why", "ends"))
    last = words.LOOK_LAST.format(at=e["at"], text=quoted(e["last"], cut["last"]) if e["last"] else words.LOOK_NOT_KEPT) if e["at"] else ""
    return "\n".join([f"{n}. {who} ({e['kind']}, {when}): {quoted(e['what'], cut['what'])}",
                      words.LOOK_WHY.format(why=why or words.LOOK_NONE, ends=ends or words.LOOK_NONE) if why or ends else words.LOOK_NEITHER,
                      e["did"] + last, (words.LOOK_HERE if e["n"] == "1" else words.LOOK_LIKE).format(facts=e["facts"])])


def told(entries: list[dict[str, str]]) -> str:
    """The look's text, under WHOLE characters: where its entries are longer than that the longest part is cut first, down to FLOOR, and then what stands behind
    an entry's strongest fact."""
    cuts = [dict(CUT) for _ in entries]
    while len(text := "\n".join([words.LOOK_HEAD, *(laid(i, e, c) for i, (e, c) in enumerate(zip(entries, cuts), 1))])) >= WHOLE:
        long, i, k = max((min(len(e[k]), c[k]), i, k) for i, (e, c) in enumerate(zip(entries, cuts)) for k in CUT)
        e = max(entries, key=lambda e: e["facts"].count("; "))
        if long > FLOOR:
            cuts[i][k] = max(FLOOR, long - 8)
        elif "; " in e["facts"]:
            e["facts"] = e["facts"].rpartition("; ")[0]
        else:
            break
    return text


def run(private: Path, state: Path, room: str, now: float, show: bool = False) -> tuple[int, str, str]:
    """A look over `room`'s repeating jobs at `now`: its exit, the text for the room's session ("" with none to show) and its trouble. `show`: by a person's hand,
    and nothing is kept of it. A jobs file that does not read is said on stderr and ends well, since a run that fails gives its room a turn."""
    known, conf = rooms(private), load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
    if room not in known:
        return 2, "", words.LOOK_NO_ROOM.format(room=room, rooms=", ".join(known) or "none") + "\n"
    if context.answering(private, state, known, room, conf) != OWNER_AUDIENCE:
        return 0, "", ""
    table, errors = jobs.load(private / jobs.FILE, now=0)
    if why := errors.get("(file)"):
        return 0, "", words.LOOK_UNREAD.format(why=why) + "\n"
    try:
        with closing((led := Ledger.read_only(state / "ledger.sqlite")).db):
            look = Look(private, state, room, context.layer_dir(private, known[room]), led, table, known, now)
            for s in (seen := list(look.due())):
                s.facts = look.facts(s)
            shown = families(sorted((s for s in seen if s.facts), key=lambda s: (s.facts[0][0], -len(s.facts), s.since, s.job.name)))[:SHOWN]
            text = told([look.entry(kin) for kin in shown]) + "\n" if shown else ""
        for s in () if show else [*(s for s in seen if not s.facts), *(s for kin in shown for s in kin)]:
            jobs.look_set(state, s.job.name, looked=now)
    except (sqlite3.Error, OSError) as e:
        return 3, "", words.LOOK_FAULT.format(why=e) + "\n"
    return 0, text, ""
