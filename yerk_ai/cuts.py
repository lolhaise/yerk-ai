"""The line a session is given with a message whose reply a restart cut (words.REPLY_CUT), so a turn taken up again knows what was lost, what
is done and what may be. It is built from the ledger's rows of that one turn (Ledger.did) and nothing else: the parts already in the
room, the sends, deletes and holds on record, the workers it started, and each call let through on the owner's word that never came
back. discord.py puts it after a message, jobs.py after a note or a watch's finding and workers.py after a worker's report (of);
room.py gives it to the session that was cut and to no other."""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from . import deletes, emails, hidden, texts, words
from .config import kept_json
from .ledger import Ledger
from .room import Inbound

log = logging.getLogger("yerk.cuts")
FIRST, WIDE = 8, 120                                  # a text part is named by its first words; no name or call past these columns
TO = re.compile(r"to (.+?), \d+ characters, ")        # a send's receipt (emails.receipt, Yerkd.tool_text) opens with whom it reached
FREED = " freed: "                                    # a delete's (Yerkd.tool_delete) ends with its paths after this


def part(r: dict[str, Any], room: str) -> str:
    """One delivery of the turn: a file by its name, a text by its first eight words in quotes; one it sent into another room than
    its own (`room`) says which."""
    there = words.CUT_THERE.format(room=r["room"]) if r["room"] != room else ""
    if r["kind"] == "file":
        return words.CUT_FILE.format(name=words.line(str(r["file"] or ""), WIDE)) + there
    said = str(r["body"] or "").replace('"', "'").split()
    return words.CUT_SAID.format(said=words.line(" ".join(said[:FIRST]), WIDE) + "..." * (len(said) > FIRST)) + there


def outcome(g: dict[str, Any], holds: dict[int, dict[str, Any]]) -> str:
    """What one gate row of the turn says is done, "" for one that says nothing of it (a rewrite, a refusal, a release). A hold is
    waiting for the owner's word only while its row says so: one approved, let through or closed since is not said, and one whose
    line never reached the room (approved at -1: Ledger.hold_add) has to be asked again to be seen."""
    detail, kind = str(g["detail"] or ""), (str(g["gate"]), str(g["decision"]))
    if kind == ("approval", "hold"):
        row = holds.get(int(g["id"]), {})
        open_, unseen = row.get("approved", 0) is None, row.get("approved") == -1.0
        return (words.CUT_HOLD if open_ else words.CUT_UNSEEN if unseen else "").format(what=detail.split(":")[0])
    if kind not in words.CUT_DID:
        return ""
    to = TO.match(detail)
    return words.CUT_DID[kind].format(to=words.line(to[1] if to else detail, WIDE), what=words.line(detail, WIDE))


def asked(call: str) -> tuple[str, str, str]:
    """A released call as its row keeps it (gates.call_key): its tool where that is one of the daemon's own three, what the outcome
    that tool writes of it opens with (a delete's: its paths), and the call in a few words, to whom or what instead of its JSON."""
    tool, _, rest = call.partition(" ")
    try:
        ti = json.loads(rest) if tool in (emails.TOOL, texts.TOOL, deletes.TOOL) else {}
        if tool == emails.TOOL:
            return tool, emails.receipt(ti, {"id": "", "error": ""}), f"to {', '.join(ti['to'])}"
        if tool == texts.TOOL:                            # a list's last text is the last receipt its call writes
            rows = texts.listed(ti) or [ti]
            return tool, f"to {texts.who(rows[-1]['to'])}, {len(rows[-1]['text'])} characters, ", f"to {', '.join(texts.who(r['to']) for r in rows)}"
        if tool == deletes.TOOL:
            return tool, ", ".join(ti["paths"]), ", ".join(ti["paths"])
    except (ValueError, KeyError, TypeError):             # no call these tools make: said as it is
        pass
    return "", "", call


def told(r: dict[str, Any], gates: list[dict[str, Any]]) -> bool:
    """A gate row of the turn says how the released call `r` ended: written after it was let through, by the tool it called (a text,
    an email, a delete: the daemon's own write one), for exactly what it asked."""
    tool, opens, _ = asked(str(r["call"] or ""))
    rows = [str(g["detail"] or "") for g in gates if tool and g["tool"] == tool and (g["gate"], g["decision"]) in words.CUT_DID
            and float(g["t"]) >= float(r["released"])]
    return any(FREED in d and opens.startswith(d.partition(FREED)[2]) if tool == deletes.TOOL else d.startswith(opens[:300]) for d in rows)


def its_own(w: dict[str, Any]) -> bool:
    """A worker the room started, never one the needs pipeline started in it (its worker.json names the need)."""
    return "need" not in kept_json(Path(str(w["staging"])) / "worker.json")


def line(room: str, did: dict[str, list[dict[str, Any]]], files: list[dict[str, Any]], ago: float) -> str:
    """words.REPLY_CUT over what the ledger has of the cut turn of `room` (`did`, Ledger.did), each empty part "none". `files`: those already in the
    room for the message itself (Ledger.files_sent_for), an earlier cut of it among them, each named once."""
    keys = {r["key"] for r in did["parts"]}
    parts = [part(r, room) for r in [*did["parts"], *(f for f in files if f["key"] not in keys)]]
    holds = {int(h["gate_id"]): h for h in did["holds"]}
    done = [x for g in did["gates"] if (x := outcome(g, holds))] + [words.CUT_WORKER.format(id=w["id"]) for w in did["workers"] if its_own(w)]
    loose = [f"{r['what']} ({words.line(asked(str(r['call'] or ''))[2], WIDE)})" for r in did["released"]
             if r["ended"] is None and not told(r, did["gates"])]
    return words.REPLY_CUT.format(n=max(0, round(ago)), parts="; ".join(parts) or words.CUT_NONE, done="; ".join(done) or words.CUT_NONE,
                            loose=words.CUT_LOOSE.format(what="; ".join(loose)) if loose else "")


def of(ledger: Ledger, room: str, turn: str, plain: str, sent: list[dict[str, Any]]) -> tuple[tuple[str, str, str], ...]:
    """The line a message goes with when a planned stop cut the reply to it in turn `turn` (Inbound.cut): words.REPLY_CUT, from what the ledger has
    of that turn alone (line), `plain` (the line every other session gets) and the session it is for; () when no stop's row says which session that
    was, or the line cannot be built: the message goes with `plain`, never lost. `sent`: the files already in the room for it."""
    try:
        if not (was := ledger.cut_of(turn)):
            return ()
        told = line(room, ledger.did(room, turn, was["began"], was["at"]), sent, time.time() - was["at"])
    except Exception:
        log.exception("room %s: what the cut turn %s did could not be read", room, turn)
        return ()
    return ((was["session"], "\n" + hidden.out(told), plain),)


def again(ledger: Ledger, room: str, m: Inbound) -> None:
    """The line on `m`'s cut reply, in its text and on it, as its turn starts: how long ago the restart was is counted then, however long the turn
    has waited in line since that line was made."""
    turn = str((ledger.inbound_get(m.id) or {}).get("cut_turn") or "") if m.cut else ""
    if turn and (now := of(ledger, room, turn, m.cut[0][2], ledger.files_sent_for([m.id]))):
        m.text, m.cut = m.text.replace(m.cut[0][1], now[0][1]), now
