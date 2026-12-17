"""Reply pairs: what texting chose for a person beside what the owner sent them himself, one JSON object a line in
<the reply list's folder>/replies/<key>.jsonl (the newest KEEP, the file 0600 in a 0700 folder, written whole), shown to the
writer before its next decision for that person (`shown`). A pair is kept where the owner's own text answers the row that holds
their newest text before it (the intake, before that row is closed: `Pairs.answer`), and where his `edit` on a card makes a
new draft (`Pairs.edited`). Their words are in no ledger: the intake hands each text of theirs here as it files it (`heard`),
kept in memory only. A restart loses them, so before the link watches a chat again it reads the last two hours' of them from the
bridge (`Pairs.unheard`, `again`); where that fails a card's quotes stand in. Nothing here decides, sends, closes a row or changes a sheet;
what goes wrong is one log line with the person's key and the error's class name, never a word of a text."""
from __future__ import annotations

import json
import logging
import math
import threading
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import write_private
from ..ledger import Ledger

log = logging.getLogger("yerk.texting")
WITHIN = 2 * 3600            # his text this long after their newest or later: a new conversation, no pair
JOIN = 600                   # his next texts this soon after his first, before they write again, join the same pair
MOST = 5                     # his texts in one pair
CUT = 300                    # a text in a pair, in characters (holds.CUT, a card's quote)
THEIRS = 5                   # their texts of the row in a pair: its last ones
HEARD = 20                   # their texts a person kept in memory, by guid
KEEP = 50                    # pairs on file a person, the newest
SHOW = 8                     # pairs in the writer's pack, the newest made before the row's first text
LINE = 1000                  # a pair's line in the pack, in characters
OPEN = ("decided", "release-ready", "queued", "would-send", "held")      # a row his text answers (Intake.answered's and a card)
TAPS = ("tapback", "a tapback taken away")                  # an inbound row of theirs that is no text (Intake.take's notes)
LOCK = threading.Lock()      # one write of a pairs file at a time


def words_of(text: Any) -> str:
    """A text's words: never the mark a file leaves in it."""
    return str(text or "").replace("\ufffc", "").strip()


def cut(text: Any) -> str:
    return str(text)[:CUT]


def plain(key: str) -> bool:
    """A person's key that names a file in the replies folder and nothing else."""
    return bool(key) and Path(key).name == key and not key.startswith(".")


def where(file: Path, key: str) -> Path:
    return file.parent / "replies" / f"{key}.jsonl"


def quotes(shown: Any) -> list[str]:
    """Their texts as a card quotes them (holds.quote): its lines that start "> ", the mark taken off."""
    return [x[2:] for x in str(shown or "").split("\n") if x.startswith("> ")]


def by_owner(row: dict[str, Any]) -> bool:
    """A row his own `edit` made: its parts are his words, never texting's."""
    try:
        v = json.loads(row.get("verdict") or "{}")
    except ValueError:
        return False
    return isinstance(v, dict) and v.get("by") == "owner"


def made(row: dict[str, Any], t: float, theirs: list[str], his: list[str]) -> dict[str, Any]:
    """One pair: when, what was chosen and drafted (none and a card that only asks: no draft), the tapback, their words, his."""
    decision = str(row.get("decision") or "")
    try:
        parts = [] if decision in ("none", "react") else [cut(x) for x in json.loads(row.get("parts") or "[]")]
    except ValueError:
        parts = []
    return {"t": t, "chose": decision, "drafted": parts, **({"react": str(row.get("react") or "")} if decision == "react" else {}),
            "theirs": [cut(x) for x in theirs][-THEIRS:], "his": [cut(x) for x in his][:MOST]}


def read(path: Path, key: str) -> list[dict[str, Any]]:
    """The pairs on file, oldest first; a line that does not read is passed over (one log line, its class name alone)."""
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        return []
    got, bad = [], ""
    for x in lines:
        try:
            d = json.loads(x)
            if not isinstance(d, dict) or not isinstance(d.get("t"), (int, float)) or \
                    not all(isinstance(d.get(k, []), list) for k in ("drafted", "theirs", "his")):
                raise ValueError("not a pair")
            got.append(d)
        except ValueError as e:
            bad = bad or type(e).__name__
    if bad:
        log.warning("texting: a reply pair of %s did not read and is passed over: %s", key, bad)
    return got


def write(path: Path, pairs: list[dict[str, Any]]) -> None:
    path.parent.mkdir(mode=0o700, exist_ok=True)
    write_private(path, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in pairs[-KEEP:]))


def one(text: str) -> str:
    return '"' + " / ".join(x.strip() for x in text.splitlines() if x.strip()) + '"'


def entry(d: dict[str, Any]) -> str:
    """A pair as one line of the pack: when, what they wrote, what was chosen and drafted, what the owner sent."""
    chose = str(d.get("chose") or "")
    drafted = [str(x) for x in d.get("drafted") or []]
    if chose == "react":
        what = f"react: {d.get('react')}"
    elif drafted:
        what = f"{chose}: " + " ".join(one(x) for x in drafted)
    else:
        what = "held, a card that only asked" if chose == "held" else chose
    s = " | ".join([f"{datetime.fromtimestamp(float(d['t'])).astimezone():%m-%d %H:%M}",
                    "them: " + (" ".join(one(str(x)) for x in d.get("theirs") or []) or "(no words on file)"),
                    "chosen " + what, "the owner sent: " + " ".join(one(str(x)) for x in d.get("his") or [])])
    return s if len(s) <= LINE else s[:LINE - 3] + "..."


def shown(file: Path, key: str, before: float) -> str:
    """The pack's `how the owner answered` for `key`: the last SHOW pairs made before `before` (the row's first text), oldest
    first, a line each; "" with none (no fence at all) and where the file does not read."""
    if not plain(key):
        return ""
    try:
        got = [d for d in read(where(file, key), key) if float(d["t"]) < before][-SHOW:]
        return "\n".join(entry(d) for d in got)
    except Exception as e:                  # the decision is made all the same, with no fence
        log.warning("texting: the reply pairs of %s were not read: %s", key, type(e).__name__)
        return ""


class Pairs:
    """The intake's and the holds' side: `file` the reply list's path, `ledger` where the rows and their texts' times are."""

    def __init__(self, file: Path, ledger: Ledger):
        self.file, self.ledger = file, ledger
        self.heard: dict[str, OrderedDict[str, str]] = {}      # a person's last HEARD texts, guid -> words: memory only
        self.open: dict[str, float] = {}                       # a person's pair his next text joins: its time (his first text's)

    def keep(self, key: str, add: dict[str, Any] | None = None, join: tuple[float, str] | None = None) -> bool:
        """One pair added, or one text of his joined to the pair made at `join[0]`; True when it was written."""
        if not plain(key):
            return False
        try:
            with LOCK:
                path = where(self.file, key)
                got = read(path, key)
                if join is not None:
                    d = next((d for d in reversed(got) if d.get("t") == join[0]), None)
                    if d is None or len(d.get("his") or []) >= MOST:
                        return False
                    d["his"] = [*d["his"], cut(join[1])]
                else:
                    got.append(add or {})
                write(path, got)
            return True
        except Exception as e:                  # never the intake's or the card's failure: his text is filed all the same
            log.warning("texting: no reply pair kept for %s: %s", key, type(e).__name__)
            return False

    def said(self, key: str, guid: str, text: str) -> None:
        """A text of theirs, as the intake files it: its words kept in memory, and the pair his next text would join closed."""
        self.open.pop(key, None)
        h = self.heard.setdefault(key, OrderedDict())
        h[guid] = words_of(text)
        h.move_to_end(guid)
        while len(h) > HEARD:
            h.popitem(last=False)

    def unheard(self, key: str, now: float) -> set[str]:
        """Their texts of the last WITHIN on the ledger, the newest HEARD, whose words are not in memory: a restart lost them."""
        if not plain(key):
            return set()
        try:
            texts = [str(x["message_id"]) for x in self.ledger.texting_day(key, now - WITHIN, math.nextafter(now, math.inf))
                     if "message_id" in x and x.get("sender") == key and x.get("note") not in TAPS]
        except Exception as e:                  # asked as the link connects, which no pair may keep from it
            log.warning("texting: the last texts of %s were not looked up: %s", key, type(e).__name__)
            return set()
        return set(texts[-HEARD:]) - (self.heard.get(key) or {}).keys()

    def again(self, key: str, rows: list[dict[str, Any]], now: float) -> None:
        """The words of exactly those texts out of rows the bridge read again, kept as `said` keeps them, ahead of any heard since.
        None of them is a new text, so the pair his next text would join stays open."""
        try:
            want = self.unheard(key, now)
            old = {str(r.get("guid")): words_of(r.get("text")) for r in sorted(rows, key=lambda r: int(r.get("id") or 0)) if str(r.get("guid")) in want}
            self.heard[key] = OrderedDict([*old.items(), *(self.heard.get(key) or {}).items()][-HEARD:])
        except Exception as e:                  # a row that is no row: the pair is made as it would be without them
            log.warning("texting: the last texts of %s were not read again: %s", key, type(e).__name__)

    def answer(self, key: str, text: str, at: float | None) -> None:
        """The owner's own text to `key`, read before the intake closes anything: joined to his open pair, else one pair for the
        row that holds their newest text before it, when that row is still open and was texting's own decision."""
        mine = words_of(text)
        if at is None or not mine or not plain(key):
            return
        try:
            if (first := self.open.get(key)) is not None:
                if at - first <= JOIN and self.keep(key, join=(first, mine)):
                    return
                self.open.pop(key, None)
            if (r := self.row(key, at)) is None:
                return
            if self.keep(key, made(r, at, self.theirs(key, r), [mine])):
                self.open[key] = at
        except Exception as e:
            log.warning("texting: no reply pair kept for %s: %s", key, type(e).__name__)

    def row(self, key: str, at: float) -> dict[str, Any] | None:
        """The row his text at `at` answers: the newest that holds their newest text made at or before it, within WITHIN, when it
        is open (decided, release-ready, queued, a would-send not handed, held) and not one his own `edit` made."""
        texts = [x for x in self.ledger.texting_day(key, at - WITHIN, math.nextafter(at, math.inf))
                 if "message_id" in x and x.get("sender") == key and x.get("note") not in TAPS]
        if not texts:
            return None
        last = str(texts[-1]["message_id"])
        rows = [r for state in ("deciding", *OPEN) for r in self.ledger.texting_rows(key, state)
                if last in str(r.get("inbound") or "").split(",")]
        r = max(rows, key=lambda r: int(r["id"]), default=None)
        if r is None or r["state"] == "deciding" or r["state"] == "would-send" and r.get("handed") is not None or by_owner(r):
            return None
        return r

    def theirs(self, key: str, r: dict[str, Any]) -> list[str]:
        """The words of the row's last THEIRS texts: as heard, else (a restart) the card's quotes, else what was heard."""
        gs = [g for g in str(r.get("inbound") or "").split(",") if g][-THEIRS:]
        h: dict[str, str] = dict(self.heard.get(key) or {})
        if all(g in h for g in gs):
            return [h[g] for g in gs if h[g]]
        return quotes(r.get("shown"))[-THEIRS:] or [h[g] for g in gs if h.get(g)]

    def edited(self, key: str, r: dict[str, Any], text: str, at: float) -> None:
        """His `edit` on the card of row `r`: one pair, their words the card's quotes; nothing joins it. None where `r` is one
        his own `edit` made."""
        if by_owner(r) or not plain(key):
            return
        self.keep(key, made(r, at, quotes(r.get("shown")), [words_of(text)]))
