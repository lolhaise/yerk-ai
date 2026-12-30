#!/usr/bin/env python3
"""Plays the top of one minute: many script jobs due every minute start in the same second, each the way its systemd unit starts it,
against a daemon of the run's own on a made-up ledger of a busy install's size. Prints how long the daemon's event loop was blocked
in all, its longest block, and the CPU seconds of the whole burst (every run's processes and the daemon's own).

    python tests/minute_burst.py --scratch DIR                          # this tree, once
    python tests/minute_burst.py --scratch DIR --tree A --tree B --times 3    # two checkouts back to back, three times each
    ... --warm       the ledger's pages left in memory (without it they are dropped first, as a box short of memory drops them)
    ... --say N      N of the checks find something, so their room is told
    ... --person     a person's message lands once half of the runs are over: how long until the daemon has taken it
    ... --edit       a reminder is booked just before the burst, so the jobs file is not the one the runs before it read
    ... --spread S   each check starts at a second of its own under S, by its name, as its timer's RandomizedDelaySec and FixedRandomDelay have it (50 in life)
    ... --held P     the checks alone held to P percent of a core, as a CPUQuota on their slice holds them; the daemon under test never is
    ... --work S     each check's own script takes S seconds of a core before it ends (about 0.3 on a busy install; none here)
    ... --cards N    N cards at work in the daemon meanwhile, each edited once a second: the event loop writes each edit's row itself
    ... --row MS     each row a check writes holds the ledger's write lock about MS ms of a core (none here; 15 were measured on a busy install's disk)

The daemon is verify_daemon.py's: yerkd's own main() with the outside world replaced (no Discord, no Claude, no systemd, no network). Every
name, row and sentence in the ledger is made up; it is built once in DIR and copied for each run. Named here, not a test file: a run
takes minutes and measures the box as well as the code, so it is read beside another tree's, never held to a figure of its own."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import json
import os
import shlex
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

HERE = Path(__file__).resolve()
CHECKS, MINUTES = 32, 19172          # the jobs due every minute, and the minutes the ledger goes back
# how many runs each check has: about half stand since the first minute, the rest joined later (a busy install's, rounded to nothing)
AGES = (19172, 19069, 18925, 18896, 17837, 17831, *[17430] * 3, *[17411] * 3, *[17339] * 3, 17335, 5399, 5271, 5004, 4701, 4701, 4302,
        3303, 3272, *[3271] * 5, 2808, 1323, 1248)
RUNS = 385363                        # job runs in all: what the checks leave is other jobs'
OTHERS = (                           # the other tables that grow beside them: rows a minute, columns, filler bytes in a row
    ("outbound", 19.3, ("room", "channel", "kind", "message_id", "chars", "sent", "body"), 390),
    ("hook_calls", 13.9, ("t", "room", "session_id", "turn", "event", "ms", "outcome"), 40),
    ("evidence", 5.8, ("t", "room", "session_id", "turn", "tool", "target", "chars"), 90),
    ("tool_times", 5.7, ("tool_use_id", "t", "room", "session_id", "turn", "tool", "ms"), 60),
    ("deliveries", 1.5, ("key", "room", "kind", "body", "state", "created", "sent"), 500))
EVERY, LEAST = 0.005, 0.010          # the probe's timer on the loop, and how late it must come to count as a block
ROOM = "example-room"


def name(i: int) -> str:
    return f"check-{i:02d}"


def second(unit: str, spread: float) -> float:
    """Where under `spread` seconds a check starts: by its name, so the same each time and no even row, as systemd's own hash of a timer's name gives them."""
    return int(hashlib.sha256(unit.encode()).hexdigest(), 16) % 10**6 / 10**6 * spread


@contextlib.contextmanager
def ceiling(percent: int) -> Iterator[str]:
    """A control group of the run's own beside this process, held to `percent` of a core, for the launcher to start the checks in; "" with no percent. A
    threaded one: what runs here stays where it is, so nothing else is held. This process's own group must be its user's to divide."""
    if not percent:
        yield ""
        return
    here = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().partition("::")[2].lstrip("/")
    (at := here / f"minute-burst-{os.getpid()}").mkdir()
    try:
        (at / "cgroup.type").write_text("threaded")
        (here / "cgroup.subtree_control").write_text("+cpu")
        (at / "cpu.max").write_text(f"{percent * 1000} 100000")
        yield str(at)
    finally:
        at.rmdir()
        with contextlib.suppress(OSError):           # another run's group beside it still needs it
            (here / "cgroup.subtree_control").write_text("-cpu")


def jobs_file(say: int, work: float) -> str:
    """130 jobs, about 60 KB, as a busy install's file: the checks, other scripts, notes and agent jobs with their messages."""
    head = 'tz = "UTC"\nroom = "example-room"\n'
    busy = f"{shlex.quote(sys.executable)} -ISc 'from time import process_time as t\nwhile t() < {work}: pass'; " if work else ""
    out = [f'[jobs.{name(i)}]\nkind = "script"\nschedule = "*:0/1"\n{head}deliver = "tell"\n'
           f'command = {json.dumps(busy + ("echo a made-up finding" if i < say else "test ! -e nothing-to-find"))}\n' for i in range(CHECKS)]
    out += [f'[jobs.other-{i:02d}]\nkind = "script"\nschedule = "*:0/5"\n{head}command = "true"\n' for i in range(45)]
    out += [f'[jobs.note-{i:02d}]\nkind = "note"\nschedule = "*-*-* 09:00"\n{head}message = "{"a made-up line of a note. " * 14}"\n' for i in range(35)]
    out += [f'[jobs.agent-{i:02d}]\nkind = "agent"\nschedule = "*-*-* 09:30"\n{head}message = """\n{("a made-up line of a brief. " * 4 + chr(10)) * 14}"""\n'
            for i in range(18)]
    return "\n".join(out)


def made_up(path: Path) -> None:
    """The ledger, a minute at a time, so each table's rows lie among the others' on the disk as they do where they grew together."""
    from yerk_ai.ledger import Ledger
    part = path.with_suffix(".part")
    part.unlink(missing_ok=True)
    led = Ledger(part)
    led.db.execute("PRAGMA synchronous=OFF")
    led.db.execute("BEGIN")
    t0, made, n, left = time.time() - MINUTES * 60, [0.0] * len(OTHERS), 0, RUNS - sum(AGES)
    run = ("INSERT INTO job_runs (job, kind, room, unit, planned, fired, ended, exit, result, delivery, message_ids, chars, folder, made, deliver, "
           "generation, cap, tz, week_under, card) VALUES (?, 'script', 'example-room', ?, ?, ?, ?, 'exited 0', 'nothing', 'silent (no output)', '', 0, ?, "
           "'owner', ?, ?, 10.0, 'UTC', 0.0, 0)")
    for m in range(MINUTES):
        t = t0 + m * 60
        due = [(name(i), "tell", f"{i:016x}") for i, age in enumerate(AGES) if MINUTES - m <= age]
        due += [(f"past-{k % 600:03d}", "announce", f"{k % 600:016x}") for k in range(left * m // MINUTES, left * (m + 1) // MINUTES)]
        at = f"/made/up/home/of/somebody/.local/state/yerk/and/no/real/folder/jobs/{{}}/{int(t)}-0000"
        led.db.executemany(run, [(j, f"yerk-job-{j}", t, t, t + 0.9, at.format(j), d, g) for j, d, g in due])
        for k, (table, rate, cols, size) in enumerate(OTHERS):
            rows = []
            while made[k] < rate * (m + 1):
                made[k] += 1
                n += 1
                rows.append([f"{table}-{n:09d}" if c in ("tool_use_id", "key") else t if c in ("t", "sent", "created") else n if c in ("chars", "ms")
                             else "x" * size if c in ("body", "target", "outcome", "tool") else f"{c}-{n % 40}" for c in cols])
            led.db.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", rows)
    led.db.execute("COMMIT")
    led.checkpoint()
    led.close()
    part.rename(path)


def slow_rows(db: sqlite3.Connection, ms: float) -> None:
    """Every row of a run, its first and its end, made to hold the ledger about `ms` ms: a join of a small table with itself, inside the write."""
    db.execute("CREATE TABLE made_up_wait AS SELECT id AS x FROM job_runs LIMIT 1000")
    t = time.process_time()
    db.execute(ask := "SELECT count(*) FROM made_up_wait a, made_up_wait b").fetchone()
    db.execute("DELETE FROM made_up_wait WHERE rowid > ?", (max(1, int(1000 * (ms / 1000 / (time.process_time() - t)) ** 0.5)),))
    for name, when in (("begun", "INSERT"), ("over", "UPDATE")):
        db.execute(f"CREATE TRIGGER made_up_{name} AFTER {when} ON job_runs BEGIN {ask}; END")
    db.commit()


class Held:
    """How long the loop was held: a timer due on it every EVERY s, and how late each came."""
    def __init__(self, loop):
        self.loop, self.late, self.on, self.due = loop, [], True, 0.0
        loop.call_soon_threadsafe(self.next)

    def next(self) -> None:
        self.due = self.loop.time() + EVERY
        self.loop.call_at(self.due, self.tick)

    def tick(self) -> None:
        if (late := self.loop.time() - self.due) > LEAST:
            self.late.append(late)
        if self.on:
            self.next()


def launch(spec: dict) -> None:
    """Every unit's start line at its own second (`after`, all 0: at once); a line `half` once half of them are over, then what they took. The ledger's pages
    are dropped from memory here first, and never by the daemon's own process: a file closed there takes sqlite's locks on it along."""
    if spec["held"]:                                 # and so every check it starts
        (Path(spec["held"]) / "cgroup.procs").write_text(str(os.getpid()))
    if spec["cold"]:
        fd = os.open(spec["cold"], os.O_RDONLY)
        os.fsync(fd)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        os.close(fd)
    t0 = time.monotonic()
    pids, kept = {}, []                              # kept: a Popen let go of is reaped by the next one made, and its figures lost
    due = sorted(spec["units"], key=lambda x: x[3])
    cpu, failed, total = 0.0, [], len(due)
    while due or pids:
        while due and time.monotonic() - t0 >= due[0][3]:
            unit, argv, env, _ = due.pop(0)
            with open(Path(spec["log"]) / unit, "wb") as f:
                kept.append(subprocess.Popen(argv, env=env, cwd=spec["cwd"], stdin=subprocess.DEVNULL, stdout=f, stderr=f))
                pids[kept[-1].pid] = unit
        pid, status, use = os.wait4(-1, os.WNOHANG if due else 0) if pids else (0, 0, None)
        if not pid:                                  # nothing over yet and one still to start
            time.sleep(0.005)
        if (unit := pids.pop(pid, None)) is None:
            continue
        cpu += use.ru_utime + use.ru_stime
        failed += [unit] if status else []
        if len(due) + len(pids) == total // 2:
            print("half", flush=True)
    print(json.dumps({"runs_cpu": cpu, "over": time.monotonic() - t0, "failed": failed}), flush=True)


def one(root: Path, ledger: Path, warm: bool, say: int, person: bool, edit: bool, spread: float, held_at: str, work: float, cards: int, row: float) -> dict:
    """One burst on a daemon of its own in this process; what it took."""
    import verify_daemon as vd
    from yerk_ai import jobs
    from yerk_ai.config import audience, rooms

    got: dict = {}

    class Burst(vd.Run):
        def build(self) -> str:
            if why := super().build():
                return why
            (self.private / "jobs.toml").write_text(jobs_file(say, work))
            shutil.copyfile(ledger, self.state / "ledger.sqlite")
            if row:
                with contextlib.closing(sqlite3.connect(self.state / "ledger.sqlite")) as db:
                    slow_rows(db, row)
            table, room = jobs.load(self.private / "jobs.toml", now=0)[0], audience(ROOM, rooms(self.private)[ROOM])
            for i in range(CHECKS):                  # each check's taking is the one its rows in the ledger hold, its stamp who its room answers
                jobs.take(self.state, name(i), table[name(i)], f"{i:016x}")
                jobs.stamp(self.state, name(i), ROOM, room, f"{i:016x}")
            time.sleep(2.1)                          # an install's files are older than its daemon's start
            return ""

        def patch(self) -> None:
            kept = vd.Yerkd.keep_meters.__defaults__, vd.pipeline.Pipeline.watch.__defaults__, vd.workers.PUMP_EVERY
            super().patch()                          # its shortened periods back at their own: this run measures, it does not hurry
            vd.Yerkd.keep_meters.__defaults__, vd.pipeline.Pipeline.watch.__defaults__, vd.workers.PUMP_EVERY = kept

        def units_of(self, env: dict) -> list:
            """Each check's unit as the tree writes it: its ExecStart and its Environment."""
            table, out = jobs.load(self.private / "jobs.toml", now=0)[0], []
            for i in range(CHECKS):
                text = jobs.unit_texts(table[name(i)], jobs.Env(sys.executable, Path(vd.ROOT), self.private, self.state))[1]
                mine = dict(shlex.split(x.partition("=")[2])[0].split("=", 1) for x in text.splitlines() if x.startswith("Environment="))
                argv = next(shlex.split(x.partition("=")[2]) for x in text.splitlines() if x.startswith("ExecStart="))
                out.append((name(i), argv, {**env, **mine}, second(name(i), spread)))
            return out

        async def card(self, key: str) -> None:
            """A card at work: edited as often as the adapter lets it be."""
            while self.at_work:
                await self.dc.worker_card(ROOM, key, f"a made-up step at {time.monotonic()}")

        def burst(self, env: dict) -> dict:
            log = self.root / f"units-{time.monotonic_ns()}"
            log.mkdir()
            spec = json.dumps({"units": self.units_of(env), "log": str(log), "cwd": str(vd.ROOT), "held": held_at,
                               "cold": "" if warm else str(self.state / "ledger.sqlite")})
            p = subprocess.Popen([sys.executable, "-I", str(HERE), "--launch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            assert p.stdin and p.stdout
            held, cpu, took = Held(self.loop), time.process_time(), None
            p.stdin.write(spec)
            p.stdin.close()
            assert p.stdout.readline() == "half\n"
            if person:
                t = time.monotonic()
                self.message("example-quiet", "a made-up question", 9000 + len(list(self.root.glob("units-*"))))
                took = time.monotonic() - t
            out = json.loads(p.stdout.readline())
            p.wait()
            time.sleep(0.1)
            held.on, cpu = False, time.process_time() - cpu
            return {**out, "daemon_cpu": cpu, "blocked": sum(held.late), "longest": max(held.late, default=0.0), "blocks": len(held.late), "person": took}

        def checks(self) -> None:
            self.wait(lambda: self.dc.connected)
            time.sleep(2.0)                          # its start's own work over (the reattach reads every open run)
            self.at_work = True
            working = [asyncio.run_coroutine_threadsafe(self.card(f"made-up-{i}"), self.loop) for i in range(cards)]
            env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "USER", "LOGNAME") if k in os.environ}
            for which in ("first", "burst"):         # the first one after the jobs were set, or a deploy, is told apart from the ones after it
                got[which] = self.burst(env)
                time.sleep(0.5)
                if edit and which == "first":        # somebody books a reminder between the two: the jobs file is another
                    with open(self.private / "jobs.toml", "a") as f:
                        f.write('\n[jobs.booked-now]\nkind = "note"\nat = "2099-01-01 09:00"\ntz = "UTC"\nroom = "example-room"\n'
                                'message = "a made-up reminder"\n')
            self.at_work = False
            for c in working:
                c.result(30)
            db = sqlite3.connect(f"file:{self.state / 'ledger.sqlite'}?mode=ro", uri=True)
            got["rows"] = [list(r) for r in db.execute("SELECT exit, result, delivery, count(*) FROM job_runs WHERE id > ? GROUP BY 1, 2, 3", (RUNS,))]
            db.close()

        def after(self, threads) -> None:
            pass

    out, sys.stdout = sys.stdout, sys.stderr          # what it says of itself is no result
    try:
        Burst(root, False).go()
    finally:
        sys.stdout = out
    return got


def main() -> int:
    p = argparse.ArgumentParser(prog="minute_burst", description=__doc__.split("\n\n")[0])
    p.add_argument("--scratch", type=Path, help="a folder for the made-up ledger (about 400 MB) and each run's copy of it")
    p.add_argument("--tree", type=Path, action="append", help="a checkout to measure (default: this one); several run back to back")
    p.add_argument("--times", type=int, default=1)
    p.add_argument("--warm", action="store_true")
    p.add_argument("--say", type=int, default=0)
    p.add_argument("--person", action="store_true")
    p.add_argument("--edit", action="store_true")
    p.add_argument("--spread", type=float, default=0.0, metavar="S")
    p.add_argument("--held", type=int, default=0, metavar="P")
    p.add_argument("--work", type=float, default=0.0, metavar="S")
    p.add_argument("--cards", type=int, default=0, metavar="N")
    p.add_argument("--row", type=float, default=0.0, metavar="MS")
    p.add_argument("--launch", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--build", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.launch:
        launch(json.loads(sys.stdin.read()))
        return 0
    if a.scratch is None:
        p.error("--scratch DIR: where the made-up ledger and each run's copy go")
    a.scratch = a.scratch.resolve()
    if a.one or a.build:                              # in a process of its own, on the tree PYTHONPATH names
        ledger = a.scratch / "made-up.sqlite"
        if a.build:
            made_up(ledger)
        else:
            with ceiling(a.held) as at:
                print(json.dumps(one(a.one, ledger, a.warm, a.say, a.person, a.edit, a.spread, at, a.work, a.cards, a.row)))
        return 0
    trees = [t.resolve() for t in a.tree or [HERE.parent.parent]]
    a.scratch.mkdir(parents=True, exist_ok=True)
    call = [sys.executable, "-P", str(HERE), "--scratch", str(a.scratch)]
    on = lambda t: {**os.environ, "PYTHONPATH": f"{t}{os.pathsep}{t / 'tests'}", "YERK_CLAUDE": "/bin/false"}   # noqa: E731
    if not (a.scratch / "made-up.sqlite").is_file():
        subprocess.run([*call, "--build"], env=on(trees[0]), check=True)
    print(f"{CHECKS} checks, {'none with anything' if not a.say else f'{a.say} with something'} to say; a made-up ledger of "
          f"{(a.scratch / 'made-up.sqlite').stat().st_size / 1e6:.0f} MB, {RUNS:,} runs, its pages {'in memory' if a.warm else 'on the disk'}; "
          f"{f'each at its own second of {a.spread:g}' if a.spread else 'all at once'}" + f", held to {a.held} percent of a core" * bool(a.held)
          + f", {a.work:g} s of work each" * bool(a.work) + f", {a.cards} cards at work" * bool(a.cards)
          + f", {a.row:g} ms of the ledger held a row" * bool(a.row), flush=True)
    seen: dict[Path, list[dict]] = {t: [] for t in trees}
    for _ in range(a.times):
        for t in trees:
            root = a.scratch / f"run-{time.monotonic_ns()}"
            root.mkdir()
            try:
                flags = [f"--{x}" for x in ("warm", "person", "edit") if getattr(a, x)]
                r = subprocess.run([*call, "--one", str(root), "--say", str(a.say), "--spread", str(a.spread), "--held", str(a.held),
                                    "--work", str(a.work), "--cards", str(a.cards), "--row", str(a.row), *flags], env=on(t), capture_output=True, text=True, cwd=t)
                got = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else {}
                if "rows" not in got:
                    print(f"{t.name}: no result\n{r.stderr[-2500:]}")
                    return 1
            finally:
                shutil.rmtree(root, ignore_errors=True)
            for which in [k for k in ("first", "burst") if k in got]:
                b = got[which]
                cpu = b["runs_cpu"] + b["daemon_cpu"]
                print(f"{t.name:12s} {which:5s}  blocked {b['blocked'] * 1000:6.0f} ms in all, longest {b['longest'] * 1000:5.0f} ms   CPU {cpu:5.2f} s (runs "
                      f"{b['runs_cpu']:5.2f}, daemon {b['daemon_cpu']:4.2f}), {cpu / CHECKS * 1000:4.0f} ms a check   over in {b['over']:4.1f} s"
                      + (f"   the person's message taken in {b['person'] * 1000:.0f} ms" if b["person"] is not None else "")
                      + (f"   ENDED BADLY: {', '.join(b['failed'])}" if b["failed"] else ""), flush=True)
            print(f"{'':12s} rows: {got['rows']}")
            seen[t].append(got["burst"])
    if len(seen) == 2 or a.times > 1:
        for t, bs in seen.items():
            blocked, cpu = (statistics.median(x) for x in ([b["blocked"] for b in bs], [b["runs_cpu"] + b["daemon_cpu"] for b in bs]))
            print(f"{t.name:12s} median of {len(bs)}: blocked {blocked * 1000:.0f} ms, longest {max(b['longest'] for b in bs) * 1000:.0f} ms at most, "
                  f"CPU {cpu:.2f} s, {cpu / CHECKS * 1000:.0f} ms a check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
