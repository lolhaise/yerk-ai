"""`yerk waits`: what the timed waits of the rooms' browsers would give back if each ended once its page had changed and come to rest, per
room and in all, added up from the lines the web plug-in's hand proxy leaves for a browser whose table says settle = "log"
(plugins/web/lib/settle.mjs): one JSON line of numbers a wait, in `file`, with the seconds asked and taken and where a rest of each of RESTS
would have ended it (`ends`: null, it would have run its full time). A line with no `ends` is a wait whose looks failed: counted, never read
as one that would have run full. Nothing here is written, and no wait is shorter for it yet."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .latency import DAY

RESTS = ("0.5", "0.7", "1.0")        # the rests a line reads its wait at, in seconds (settle.mjs RESTS), as its `ends` names them


def file(state: Path, room: str) -> Path:
    """The room's lines: what the daemon hands the proxy (mcp_server.room_config), what is read here, and what a room's erase takes."""
    return state / "waits" / f"{room}.jsonl"


def read(path: Path, since: float) -> list[dict[str, Any]]:
    """The file's lines from `since` on; one cut short by a crash is passed by."""
    out = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            r = json.loads(line)
            if float(r["at"]) >= since and float(r["asked"]) >= 0 and float(r["taken"]) >= 0:
                out.append(r)
        except (ValueError, TypeError, KeyError):
            continue
    return out


def added(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """{waits, asked, saved and full (each by rest), unread} of some lines: minutes asked; the minutes each rest would have saved, each wait's
    time (as asked, or as long as the server let it run) less its end; how many would have run full; and how many no look could read."""
    seen = [r for r in rows if isinstance(r.get("ends"), dict)]
    ends = {x: [(r, r["ends"].get(x)) for r in seen] for x in RESTS}
    return {"waits": len(rows), "asked": sum(float(r["asked"]) for r in rows) / 60, "unread": len(rows) - len(seen),
            "saved": {x: sum(max(0.0, min(float(r["asked"]), float(r["taken"])) - float(e)) for r, e in got if e is not None) / 60 for x, got in ends.items()},
            "full": {x: sum(e is None for _, e in got) for x, got in ends.items()}}


def lines(state: Path, days: float, now: float | None = None) -> list[str]:
    """The table: a row a room, then all of them."""
    since, span = (time.time() if now is None else now) - days * DAY, f"the last {days:g} day" + "s" * (days != 1)
    rooms = {p.stem: got for p in sorted((state / "waits").glob("*.jsonl")) if (got := read(p, since))}
    if not rooms:
        return [f'no timed browser wait on record in {span}: a room\'s browser writes them with settle = "log" beside tick in its table']
    rows = [*rooms.items(), ("all", [r for got in rooms.values() for r in got])]
    wide = max(len(n) for n, _ in rows) + 2
    out = [f"timed browser waits, {span}: what they would give back if each ended once its page had changed and come to rest",
           f"{'':<{wide}}{'':>7}{'minutes':>9}{'  minutes saved, a rest of':<30}{'  would have run full':<24}{'not':>6}",
           f"{'room':<{wide}}{'waits':>7}{'asked':>9}" + "".join(f"{x + ' s':>10}" for x in RESTS) + "".join(f"{x + ' s':>8}" for x in RESTS) + f"{'read':>6}"]
    for name, got in rows:
        a = added(got)
        out.append(f"{name:<{wide}}{a['waits']:>7}{a['asked']:>9.1f}" + "".join(f"{a['saved'][x]:>10.1f}" for x in RESTS)
                   + "".join(f"{a['full'][x]:>8}" for x in RESTS) + f"{a['unread']:>6}")
    return out
