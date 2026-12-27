"""Checks that a tick of the needs pipeline never holds the daemon's event loop, which every room's messages pass through, on a store of
months. The case behind it: with [needs] at_once above 1 a tick counted the road once for every need on file, and each count read the whole
store again, so 172 needs in 400 KB held the loop a third of a second every two minutes, and three seconds on a busy box. The cases: the
longest hold, by the daemon's own beat; how often a tick reads the store beside what it writes; what a read gives after every kind of write,
another program's, two in a row, one by hand, a broken one; that the rows a reader has are its own; and that every step a need takes and
every line said is the one a tick takes that reads the file anew each time. Every need, room, account, date and sha here is made up."""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from collections import Counter
from types import SimpleNamespace as NS

import pytest
from test_needs import need
from test_needs_pipeline import GREEN, SLUG, end
from test_needs_side_by_side import proven, wide  # noqa: F401  (wide: a fixture)

from yerk_ai import beat, needs, words
from yerk_ai.config import REPO, head, write_private

DAY, MOST = "2031-09-09", 0.05                   # the day of the needs on the road; the seconds no step of a tick may hold the loop
ASKED = {"asked": "a made-up question " * 6, "tried": "a made-up try " * 6, "shadow": "", "room": "example-room", "at": f"{DAY} 10:00", "mid": "m-0", "owner": True, "sender": ""}
SETTLED = ["live"] * 147 + ["merged"] * 7 + ["held"] * 7 + ["stuck"] * 6 + ["filed"] * 4 + [needs.DOWN]


def of(n: int, state: str, day: str = DAY, **more) -> dict:
    return {"day": day, "n": n, "ability": f"do the made-up thing {n}", "state": state, "asks": [{**ASKED, "needed": f"do the made-up thing {n}"}] * 4, **more}


def months(y, *more: dict) -> None:
    """The store as months of use leave it: 172 needs in some 400 KB, none of them on the road, and `more`."""
    rows = [of(i + 1, s, f"2031-{1 + i // 28:02}-{1 + i % 28:02}", why="a made-up reason", last="w00000: died", workers=["w00000"] * 9,
               checks={f"ci/{c}": ["success", "512 passed"] for c in "abcdefg"}) for i, s in enumerate(SETTLED)]
    write_private(y.state / needs.STORE, text := json.dumps([*rows, *more], indent=1))
    assert len(rows) == 172 and 390_000 < len(text) < 480_000, len(text)


def sha(n: int) -> str:
    return f"{n:040x}"


def road(hub) -> list[dict]:
    """A need at each step a tick moves, and GitHub's answers for them: built, its pull request seen; its checks still out; all green; stuck, all in since;
    merged and proven live, another riding it; queued."""
    def pr(n: int, statuses: list) -> dict:
        hub.routes[("GET", f"/repos/{SLUG}/pulls/{n}")] = (200, {"head": {"sha": sha(n)}, "merged": False, "state": "open"})
        hub.routes[("GET", f"/repos/{SLUG}/commits/{sha(n)}/status")] = (200, {"state": "pending", "statuses": statuses})
        return {"pr": n, "head": sha(n), "since": time.time(), "branch": f"need-{DAY}-{n}"}
    hub.routes[("GET", f"/repos/{SLUG}/pulls?head=example-owner:need-{DAY}-201&state=open")] = (200, [{"number": 201, "head": {"sha": sha(201)}}])
    return [of(201, "built", branch=f"need-{DAY}-201", since=time.time()), of(202, "pr", **pr(202, GREEN[:3])), of(203, "pr", **pr(203, GREEN)),
            of(204, "stuck", on="checks", why="late", **pr(204, GREEN)), of(205, "merged", pr=205, merge=head(REPO), merged_at=time.time() - 60),
            of(206, "riding", rides={"day": DAY, "n": 205}), of(207, "queued")]


def longest_hold(y, monkeypatch, work) -> float:
    """The longest the daemon's own beat (y.beat) waited for the loop while `work` ran on it: its probes go out each millisecond, and its clock is what the
    loop's own thread did, so no other program's load on the box counts."""
    waits: list[float] = []

    async def go() -> None:
        clock = time.pthread_getcpuclockid(threading.get_ident())
        monkeypatch.setattr(beat, "time", NS(monotonic=lambda: time.clock_gettime(clock), time=time.time, strftime=time.strftime, localtime=time.localtime))
        y.beat.every, y.beat.limit, y.beat.send, answer = 0.01, 3600.0, lambda m: True, y.beat.answer
        y.beat.answer = lambda: (answer(), waits.append(y.beat.held))
        ticker = asyncio.create_task(y.beat.tick())

        async def answered() -> None:
            n = len(waits)
            while len(waits) < n + 2:                    # one asked before now, and one after
                await asyncio.sleep(0.001)
        await answered()
        waits.clear()
        await work()
        await answered()
        ticker.cancel()
    asyncio.run(go())
    return max(waits)


@pytest.fixture
def counted(monkeypatch):
    """How often the whole store was read, its text parsed, and how often it was written."""
    n, loads, write = Counter(), json.loads, needs.write_private
    monkeypatch.setattr(needs, "json", NS(loads=lambda s: (n.update(["read"]), loads(s))[1], dumps=json.dumps))
    monkeypatch.setattr(needs, "write_private", lambda p, text: (n.update(["written"] if p.name == needs.STORE else []), write(p, text))[1])
    return n


@pytest.mark.parametrize("at_once", [1, 5])
def test_no_step_of_a_tick_holds_the_loop_on_a_store_of_months(wide, monkeypatch, at_once):  # noqa: F811
    y, rec, hub, units, weeks = wide
    y.conf["needs"]["at_once"] = at_once
    quiet, busy, now = list[float](), list[float](), dict[int, str]()
    for _ in range(3):                               # the least of three: a step that holds the loop does so each time, and what the box does in this
        months(y)                                    # thread meanwhile (memory taken back, a sweep of a whole run's heap) comes once
        quiet.append(longest_hold(y, monkeypatch, y.pipeline.tick))
        months(y, *road(hub))
        proven(y)
        busy.append(longest_hold(y, monkeypatch, y.pipeline.tick))
        now = now or {r["n"]: r["state"] for r in needs.load(y.state) if r["day"] == DAY}       # as the first tick left them
    assert max(min(quiet), min(busy)) < MOST, (quiet, busy)
    assert now == {201: "pr", 202: "pr", 203: "reading", 204: "pr" if at_once > 1 else "stuck", 205: "live", 206: "live", 207: "building" if at_once > 1 else "queued"}


@pytest.mark.parametrize("at_once", [1, 5])
def test_a_tick_reads_the_store_once_for_each_write_of_it_and_not_at_all_while_nothing_wrote_it(wide, counted, at_once):  # noqa: F811
    y, rec, hub, units, weeks = wide
    y.conf["needs"]["at_once"] = at_once
    months(y, *road(hub))
    proven(y)
    asyncio.run(y.pipeline.tick())
    assert counted["written"] >= 6 and counted["read"] <= 1 + counted["written"], counted       # the first read, and one after each write at most
    months(y)
    asyncio.run(y.pipeline.tick())
    counted.clear()
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert [needs.called(y.state, r) for r in needs.load(y.state)] == [str(n) for n in range(1, 173)]
    assert counted == {}, "a quiet tick, or a need's number said, read the whole store again"


def test_a_read_gives_what_the_file_holds_now_whoever_wrote_it_and_however(tmp_path):
    p, text = tmp_path / needs.STORE, lambda s: json.dumps([of(1, s)])
    states = lambda: [r["state"] for r in needs.load(tmp_path)]  # noqa: E731
    assert states() == []                                          # no store yet, and none is kept as the answer
    write_private(p, text("filed"))
    assert states() == states() == ["filed"]
    was = p.stat()
    write_private(p, text("built"))                                # another program's: a new file of the same length, its time put back
    os.utime(p, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert p.stat().st_size == was.st_size and states() == ["built"]
    for s in ("filed", "built", "filed"):                          # one right behind another, none of them read in between
        write_private(p, text(s))
    assert states() == ["filed"]
    p.write_text(text("stuck"))                                    # by hand, in place, its time put back too
    os.utime(p, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert states() == ["stuck"]
    for broken in ('[{"n": 1', '{"needs": []}'):
        write_private(p, broken)
        for _ in range(2):                                         # broken each time it is asked, never what it held before nor empty
            with pytest.raises(needs.Unreadable):
                needs.load(tmp_path)
    write_private(p, text("live"))
    assert states() == ["live"]
    p.unlink()
    assert states() == []


def test_the_file_last_read_stays_open_so_no_later_file_can_pass_for_it_and_no_other_one_does(tmp_path):
    """A file system may give a new file the number of one just deleted, and its clock stands still for some milliseconds: two writes in a row could
    leave a file that looks like the one last read. While that one is open its number is its own."""
    def fds() -> int:
        return len(os.listdir("/proc/self/fd"))
    p = tmp_path / needs.STORE
    write_private(p, json.dumps([of(1, "filed")]))
    needs.load(tmp_path)
    kept = needs.LAST[2]
    assert os.path.samestat(os.fstat(kept), p.stat())
    write_private(p, json.dumps([of(1, "built")]))
    write_private(p, json.dumps([of(1, "stuck")]))
    assert os.fstat(kept).st_nlink == 0 and os.fstat(kept).st_ino != p.stat().st_ino
    before = fds()
    for i in range(20):
        write_private(p, json.dumps([of(i, "filed")]) if i % 4 else "[broken")
        try:
            needs.load(tmp_path)
        except needs.Unreadable:
            pass
    assert fds() == before, "a read left its file open"


def test_the_rows_of_one_read_are_no_other_readers_to_find_changed(wide, monkeypatch):  # noqa: F811
    y, rec, hub, units, weeks = wide
    y.conf["needs"]["auto"] = False
    day = need(y, "example-room", "what is on this map", "no reader", "read a made-up map")["day"]
    mine, theirs = needs.load(y.state)[0], needs.load(y.state)[0]
    mine.update(state="live", pr=9)
    assert theirs["state"] == needs.load(y.state)[0]["state"] == "filed" and "pr" not in needs.load(y.state)[0]
    real = needs.write_private

    def full(path, text):
        if path.name == needs.STORE:
            raise OSError(28, "No space left on device")
        return real(path, text)
    monkeypatch.setattr(needs, "write_private", full)
    for change in (lambda: needs.file(y.memory, y.state, "example-room", "m-2", "and this one", "no reader", "read a made-up map", mine=y.owner),
                   lambda: needs.update(y.memory, y.state, day, 1, {"state": "queued", "worker": "w11111"})):
        with pytest.raises(OSError):
            change()
        r = needs.load(y.state)[0]                                 # what could not be written is not what anyone reads
        assert (r["state"], len(r["asks"]), r.get("workers")) == ("filed", 1, None) and json.loads((y.state / needs.STORE).read_text()) == [r]
    monkeypatch.setattr(needs, "write_private", real)
    assert needs.file(y.memory, y.state, "example-room", "m-2", "and this one", "no reader", "read a made-up map", mine=y.owner)["count"] == 2
    assert len(theirs["asks"]) == 1 and len(needs.load(y.state)[0]["asks"]) == 2


def test_stuck_needs_are_taken_up_oldest_first_while_the_road_has_room_and_no_check_is_asked_for_past_that(wide):  # noqa: F811
    y, rec, hub, units, weeks = wide
    y.conf["needs"]["at_once"] = 2
    months(y, of(201, "building", worker="w22222"), *(of(n, "stuck", on="checks", why="late", pr=n, head=sha(n)) for n in (204, 203, 202)))
    for n in (202, 203, 204):
        hub.routes[("GET", f"/repos/{SLUG}/commits/{sha(n)}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert {r["n"]: r["state"] for r in needs.load(y.state) if r["day"] == DAY} == {201: "building", 202: "pr", 203: "stuck", 204: "stuck"}
    assert [path for _, path, _ in hub.calls if "/commits/" in path] == [f"/repos/{SLUG}/commits/{sha(202)}/status"]
    assert rec.lines == [words.NEED_LATE.format(n=202, pr=202)]


def anew(state) -> list[dict]:
    """The store read whole and parsed at every ask, as it was before one read was kept."""
    try:
        rows = json.loads((state / needs.STORE).read_text())
    except FileNotFoundError:
        return []
    return [r for r in rows if isinstance(r, dict)]


def course(y, rec, hub, units) -> list:
    """Every step of seven needs side by side, tick by tick, each worker's end said by hand between them: after each tick, every need on the road as its
    row has it, what was asked of GitHub, the units started and every line said, a worker's id and a time by where they first came."""
    months(y, *road(hub))
    hub.routes |= {("PUT", f"/repos/{SLUG}/pulls/{n}/merge"): (200, {"merged": True, "sha": head(REPO)}) for n in (201, 203, 204, 207)}
    ids, out = dict[str, str](), []

    def told(x) -> str:
        return re.sub(r"\b[0-9a-f]{6}\b|\b\d{10}\.\d+\b", lambda m: ids.setdefault(m[0], f"#{len(ids)}") if "." not in m[0] else "TIME", json.dumps(x, sort_keys=True, default=str))
    for step in range(5):
        proven(y)                                     # each tick its own: a merge counts a deploy from a second before it on, and five ticks may take longer
        asyncio.run(y.pipeline.tick())
        rows = [r for r in needs.load(y.state) if r["day"] == DAY]
        out.append((step, told(rows), told(hub.calls), told([a[a.index("--") + 1:] for a in units.argv]), told(rec.lines)))
        for r in rows:
            if (w := r.get("worker")) and r["state"] in ("building", "reading"):
                n = r["n"]
                hub.routes[("GET", f"/repos/{SLUG}/pulls?head=example-owner:need-{DAY}-{n}&state=open")] = (200, [{"number": n, "head": {"sha": sha(n)}}])
                hub.routes[("GET", f"/repos/{SLUG}/pulls/{n}")] = (200, {"head": {"sha": sha(n)}, "merged": False, "state": "open"})
                end(y, w, f"branch need-{DAY}-{n} at 1234567: a made-up thing" if r["state"] == "building" else "merge" if n != 204 else "unsure: a made-up doubt")
        hub.routes[("GET", f"/repos/{SLUG}/commits/{sha(202)}/status")] = (200, {"state": "failure", "statuses": [{**GREEN[0], "state": "failure"}, *GREEN[1:]]})
    return out


def test_every_step_and_every_line_is_the_one_of_a_tick_that_reads_the_store_anew_each_time(wide, tmp_path, monkeypatch, request):  # noqa: F811
    y, rec, hub, units, weeks = wide
    kept = course(y, rec, hub, units)
    states = {r["n"]: r["state"] for r in needs.load(y.state) if r["day"] == DAY}
    assert {states[205], states[206]} == {"live"} and states[204] == "held" and states[202] == "fixing" and len(rec.lines) >= 15, states     # it did go somewhere
    for x in (rec.lines, hub.calls, units.argv):
        x.clear()
    hub.routes.clear()
    y.ledger.db.execute("DELETE FROM deploys")
    y.workers.live.clear()
    y.pipeline.was, y.pipeline.told = None, set()
    monkeypatch.setattr(needs, "load", anew)
    assert course(y, rec, hub, units) == kept
