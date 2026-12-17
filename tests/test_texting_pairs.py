"""Checks reply pairs: where you answer a person yourself, what texting chose for them is kept beside what you sent, in your
private layer, and its writer reads the last few before its next decision for that person. Nothing here decides, sends,
closes a row or changes a sheet. Every person, handle, text and folder here is made up."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from yerk_ai import config
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger
from yerk_ai.texting import holds, intake, pairs, writer
from yerk_ai.texting.bridge import Bridge
from yerk_ai.texting.people import load
from test_texting_holds import Card
from test_texting_link import listed
from test_texting_writer import answer, deciding, setup as writer_setup

G1, G2 = "+15550000171", "+15550000172"
LIST = (f'[owner]\nname = "Sam"\n\n[people.gamma]\nfirst = "Gamma"\nhandles = ["{G1}"]\nsheet = "people/gamma.toml"\n\n'
        f'[people.delta]\nfirst = "Delta"\nhandles = ["{G2}"]\nsheet = "people/delta.toml"\n')
SHEET = 'open = []\nreacts = ["love"]\n\n[voice]\ncard = "short, lower case"\n'
HOUR = 3600.0
OPENED = ("decided", "release-ready", "queued", "would-send")


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


class World:
    """A reply list of two made-up people, a ledger, the intake (with the list's path unless `file` is False), the holds and
    a stand-in for the sender's stop. Their texts begin at `base`, four hours ago."""

    def __init__(self, root: Path, file: bool = True, people: str = LIST, now: float | None = None):
        self.root, self.file = root, file
        self.priv = root / "private" / "texting"
        (self.priv / "people").mkdir(parents=True)
        (root / "state" / "texting").mkdir(parents=True)
        for f, text in ((self.priv / "people.toml", people), (self.priv / "people" / "gamma.toml", SHEET), (self.priv / "people" / "delta.toml", SHEET)):
            f.write_text(text)
            os.chmod(f, 0o600)
        self.led, self.card, self.said = Ledger(root / "ledger.sqlite"), Card(), dict[str, str]()
        self.now = now or datetime.now().timestamp()
        self.base = self.now - 4 * HOUR
        self.h = holds.Holds({"mode": "live"}, self.priv / "people.toml", root / "state", self.led, "owner-room", self.thread, self.card.show,
                             clock=lambda: self.now)
        self.stops: list[tuple[dict[str, Any], str]] = []
        self.fresh()
        self.n = 0

    def fresh(self) -> None:
        """The intake made anew, as a restart makes it: nothing kept in memory."""
        self.it = intake.Intake({"mode": "live"}, load(self.priv / "people.toml"), self.led, lambda *a, **k: True, clock=lambda: self.now,
                                **({"file": self.priv / "people.toml"} if self.file else {}))
        self.it.withdraw = self.h.withdraw
        self.it.stop = self.stop

    def stop(self, r: dict[str, Any], why: str) -> None:
        """The sender's cancel, as the ledger sees it: the call kept, the row cancelled with why."""
        self.stops.append((r, why))
        self.led.texting_set(int(r["id"]), state="cancelled", reason=why)

    async def thread(self, key: str) -> list[dict[str, Any]]:
        return [{"guid": g, "is_from_me": False, "text": t} for g, t in self.said.items()]

    def p(self, key: str = "gamma") -> Any:
        return self.it.people.people[key]

    def them(self, text: str, at: float, key: str = "gamma", **extra: Any) -> str:
        self.n += 1
        g = f"{key}-t{self.n}"
        self.said[g] = text
        assert self.it.take(self.p(key), {"guid": g, "is_from_me": False, "text": text, "created_at": iso(at), **extra}) == "them"
        return g

    def burst(self) -> int:
        """Their open burst closed: one `deciding` row; its id."""
        self.now += 60
        self.it.tick()
        return int(max(self.led.texting_in("deciding"), key=lambda r: int(r["id"]))["id"])

    def owner(self, text: str, at: float | None, key: str = "gamma", **extra: Any) -> str:
        self.n += 1
        msg = {"guid": f"{key}-o{self.n}", "is_from_me": True, "text": text, **({"created_at": iso(at)} if at is not None else {}), **extra}
        return self.it.take(self.p(key), msg)

    def row(self, text: str | list[str], at: float, decision: str = "reply", parts: list[str] | None = None, state: str = "decided",
            key: str = "gamma", react: str = "") -> int:
        """Their texts (a minute apart), their burst closed and decided as `decision`, standing in `state`."""
        for i, t in enumerate([text] if isinstance(text, str) else text):
            self.them(t, at + 60 * i, key)
        rid = self.burst()
        self.led.texting_set(rid, decision=decision, parts=json.dumps(parts or []), react=react, state=state, reason="")
        return rid

    def card_of(self, text: str | list[str], at: float, parts: list[str] | None = None, key: str = "gamma") -> int:
        """A held decision of theirs, shown as a card: with a draft (`parts`) or only asking."""
        rid = self.row(text, at, "held", parts, "decided", key)
        asyncio.run(self.h.tick())
        assert self.led.texting_get(rid)["state"] == "held"     # type: ignore[index]
        return rid

    def pairs(self, key: str = "gamma") -> list[dict[str, Any]]:
        f = self.priv / "replies" / f"{key}.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def table(self) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
        """The texting and inbound rows, but the wall-clock columns: what a run with no pairs must leave the same."""
        t = [tuple(r)[:1] + tuple(r)[2:] for r in self.led.db.execute("SELECT * FROM texting ORDER BY id")]
        i = [tuple(r)[:4] + tuple(r)[5:] for r in self.led.db.execute("SELECT * FROM inbound ORDER BY message_id")]
        return t, i


def both(tmp_path: Path, go: Any) -> tuple[World, World]:
    """The same story twice: with the list's path (pairs kept) and with none (main's intake): every row and stop the same."""
    w = World(tmp_path / "with")
    plain = World(tmp_path / "without", file=False, now=w.now)
    for x in (w, plain):
        go(x)

    def stops(x: World) -> list[tuple[dict[str, Any], str]]:
        return [({k: v for k, v in r.items() if k != "t"}, why) for r, why in x.stops]
    assert w.table() == plain.table() and stops(w) == stops(plain)
    assert plain.pairs() == [] and not list(plain.priv.rglob("*.jsonl"))
    return w, plain


@pytest.mark.parametrize("state", OPENED)
def test_his_text_on_a_drafted_reply_not_gone_yet_keeps_one_pair_and_closes_the_row_as_main_does(tmp_path: Path, state: str) -> None:
    """T1 (R1, R2): decided, release-ready, queued and would-send (its job not handed): one pair each; the row closed as on main."""
    got: dict[str, Any] = {}

    def go(x: World) -> None:
        got[x.root.name] = rid = x.row(["lake on sunday?", "bring the blue kite"], x.base, parts=["sure, noon?"], state=state)
        before = x.led.texting_get(rid)
        assert x.owner("yes!! noon works\nbringing snacks", x.base + 300) == "owner"
        assert x.stops == ([(before, "owner answered")] if state in ("queued", "would-send") else [])     # the sender's stop, as on main
        assert [(r["state"], r["reason"]) for r in [x.led.texting_get(rid) or {}]] == [("cancelled", "owner answered")]
    w, _ = both(tmp_path, go)
    assert w.pairs() == [{"t": w.base + 300, "chose": "reply", "drafted": ["sure, noon?"], "theirs": ["lake on sunday?", "bring the blue kite"],
                          "his": ["yes!! noon works\nbringing snacks"]}]


@pytest.mark.parametrize("draft", [["yes, the red one"], []])
def test_his_text_on_a_card_keeps_one_pair_and_the_card_is_withdrawn_as_on_main(tmp_path: Path, draft: list[str]) -> None:
    """T2 (R1): a card with a draft, and a card that only asks (`drafted` empty); each withdrawn as on main."""
    def go(x: World) -> None:
        rid = x.card_of("which bike is yours", x.base, draft)
        x.owner("the red one by the gate", x.base + 600)
        assert (x.led.texting_get(rid) or {})["state"] == "withdrawn"
    w, _ = both(tmp_path, go)
    assert w.pairs() == [{"t": w.base + 600, "chose": "held", "drafted": draft, "theirs": ["which bike is yours"], "his": ["the red one by the gate"]}]


def test_his_text_after_a_none_keeps_a_pair_with_no_draft(tmp_path: Path) -> None:
    """T3 (R1): texting chose silence and he answered: a pair, `drafted` empty."""
    def go(x: World) -> None:
        x.row("ha the pigeon again", x.base, "none", ["unused"])
        x.owner("that pigeon has a lease", x.base + 120)
    w, _ = both(tmp_path, go)
    assert w.pairs() == [{"t": w.base + 120, "chose": "none", "drafted": [], "theirs": ["ha the pigeon again"], "his": ["that pigeon has a lease"]}]


def test_a_pair_keeps_their_last_five_texts_and_cuts_each_text_at_300_characters(tmp_path: Path) -> None:
    """R2: the row's last five texts of theirs; each text of theirs, of the draft and of his cut at 300 characters."""
    w = World(tmp_path)
    w.row([f"line {i} " + "a" * 400 for i in range(6)], w.base, parts=["b" * 400], state="release-ready")
    w.owner("c" * 400, w.base + 600)
    assert w.pairs() == [{"t": w.base + 600, "chose": "reply", "drafted": ["b" * 300], "theirs": [(f"line {i} " + "a" * 400)[:300] for i in range(1, 6)],
                          "his": ["c" * 300]}]
    assert pairs.CUT == holds.CUT                                    # a card's own cut


def test_the_daemon_hands_the_intake_the_reply_lists_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The intake the daemon makes keeps pairs beside its reply list; the holds the same."""
    monkeypatch.setattr(Bridge, "open", lambda self: None)            # no connection is made here
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "texting").mkdir()
    listed(private / "texting")
    (private / "yerkd.toml").write_text('[texting]\nmode = "dry"\nreport = "example-room"\n\n[imessage]\ncommand = ["true"]\n')
    (tmp_path / "state").mkdir()
    y = Yerkd(private, tmp_path / "state")
    for c in y.texting():
        c.close()
    assert y.texting_link is not None and y.holds is not None
    took = y.texting_link[1].pairs
    assert took is not None and took.file == private / "texting" / "people.toml" == y.holds.pairs.file


def test_a_react_keeps_its_tapback_and_no_draft(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.row("finished the mural", w.base, "react", [], "release-ready", react="love")
    w.owner("it looks unreal", w.base + 200)
    assert w.pairs() == [{"t": w.base + 200, "chose": "react", "drafted": [], "react": "love", "theirs": ["finished the mural"], "his": ["it looks unreal"]}]


def test_no_pair_for_what_his_text_did_not_answer(tmp_path: Path) -> None:
    """T4 (R1), guards on what main does to the rows: (a) a newer text of theirs still in its open burst; (b) of two rows,
    the newer alone; (c) past two hours; (d) a row his own `edit` made; (e) his tapback, a photo alone, a text with no time;
    (f) a row still deciding."""
    a = World(tmp_path / "a")                                        # (a)
    old = a.row("did the oven guy call", a.base, "none")
    a.them("also the cat is on the roof", a.base + 120)              # still in its open burst
    a.owner("on my way up", a.base + 180)
    assert a.pairs() == [] and (a.led.texting_get(old) or {})["state"] == "cancelled"
    b = World(tmp_path / "b")                                        # (b)
    first = b.row("ferry at six?", b.base, "none")
    second = b.row("or seven", b.base + 600, parts=["six is fine"])
    b.owner("seven, sorry", b.base + 900)
    assert [x["theirs"] for x in b.pairs()] == [["or seven"]] and b.pairs()[0]["drafted"] == ["six is fine"]
    assert {(b.led.texting_get(r) or {})["state"] for r in (first, second)} == {"cancelled"}
    for late, kept in ((2 * HOUR + 60, 0), (2 * HOUR - 60, 1)):     # (c) 2 h 1 min: a new conversation; 1 h 59: an answer
        c = World(tmp_path / f"c{kept}")
        c.row("lunch?", c.base, "none")
        c.owner("hey sorry just saw this", c.base + late)
        assert len(c.pairs()) == kept
    d = World(tmp_path / "d")                                        # (d)
    rid = d.card_of("can i borrow the ladder", d.base, ["sure"])
    assert asyncio.run(d.h.word("owner-room", "owner", "edit sure, it's in the shed", (d.led.texting_get(rid) or {})["card"])) is True
    assert len(d.pairs()) == 1                                       # the edit's own (R5)
    d.owner("shed is unlocked", d.base + 900)
    assert len(d.pairs()) == 1 and d.pairs()[0]["his"] == ["sure, it's in the shed"]
    e = [World(tmp_path / f"e{i}") for i in range(3)]               # (e)
    for x in e:
        x.row("look at this sunset", x.base, "none")
    assert e[0].owner("Loved “look at this sunset”", e[0].base + 60, is_reaction=True, is_reaction_add=True, reaction_type="love") == "owner"
    assert e[1].owner("￼", e[1].base + 90, attachments=[{"transfer_name": "IMG_9.heic", "mime_type": "image/heic", "total_bytes": 9}]) == "owner"
    assert e[2].owner("unreal colors", None) == "owner"
    assert [x.pairs() for x in e] == [[], [], []]
    assert [x.led.texting_in("cancelled")[0]["reason"] for x in e] == ["owner answered"] * 3
    f = World(tmp_path / "f")                                        # (f)
    f.them("free tonight?", f.base)
    f.burst()                                                        # deciding: the writer has not answered yet
    f.owner("yep", f.base + 60)
    assert f.pairs() == []
    g = World(tmp_path / "g")                                        # (g) a would-send whose job was handed: main leaves it, so no pair
    rid = g.row("movie at nine?", g.base, parts=["yes!"], state="would-send")
    g.led.texting_set(rid, handed=g.base + 30)
    g.owner("yes, nine", g.base + 60)
    assert g.pairs() == [] and (g.led.texting_get(rid) or {})["state"] == "would-send" and g.stops == []


def test_his_burst_is_one_pair_until_they_write_again_or_ten_minutes_pass_five_texts_at_most(tmp_path: Path) -> None:
    """T5 (R3)."""
    a = World(tmp_path / "a")
    a.row("so what's the plan", a.base, "none")
    for i, s in enumerate(("ok so", "dinner at mine", "bring nothing")):
        a.owner(s, a.base + 60 + 120 * i)                             # three in four minutes
    assert [x["his"] for x in a.pairs()] == [["ok so", "dinner at mine", "bring nothing"]]
    b = World(tmp_path / "b")
    b.row("so what's the plan", b.base, "none")
    b.owner("ok so", b.base + 60)
    b.owner("dinner at mine", b.base + 90)
    b.them("yesss", b.base + 100)                                    # they wrote again: his next is no part of it
    b.owner("bring nothing", b.base + 160)
    assert [x["his"] for x in b.pairs()] == [["ok so", "dinner at mine"]]
    c = World(tmp_path / "c")
    c.row("so what's the plan", c.base, "none")
    c.owner("ok so", c.base + 60)
    c.owner("dinner at mine", c.base + 60 + 599)
    c.owner("bring nothing", c.base + 60 + 601)                      # 10 min 1 s after his first
    assert [x["his"] for x in c.pairs()] == [["ok so", "dinner at mine"]]
    d = World(tmp_path / "d")
    d.row("so what's the plan", d.base, "none")
    for i in range(6):
        d.owner(f"part {i + 1}", d.base + 60 + 30 * i)
    assert [x["his"] for x in d.pairs()] == [[f"part {i + 1}" for i in range(5)]]
    e = World(tmp_path / "e")
    e.row("so what's the plan", e.base, "none")
    e.owner("ok so", e.base + 60)
    e.fresh()                                                        # a restart closes his open pair
    e.owner("dinner at mine", e.base + 90)
    assert [x["his"] for x in e.pairs()] == [["ok so"]]


def test_an_edit_keeps_one_pair_and_an_edit_of_his_own_edit_keeps_none(tmp_path: Path) -> None:
    """T6 (R5)."""
    w = World(tmp_path)
    rid = w.card_of(["want the spare tent", "the green one"], w.base, ["yes please"])
    w.now = w.base + 1000
    w.h.clock = lambda: w.base + 1000
    assert asyncio.run(w.h.word("owner-room", "owner", "edit yes!! the green one", (w.led.texting_get(rid) or {})["card"])) is True
    new = w.led.texting_last("gamma") or {}
    assert w.pairs() == [{"t": w.base + 1000, "chose": "held", "drafted": ["yes please"], "theirs": ["want the spare tent", "the green one"],
                          "his": ["yes!! the green one"]}]
    assert asyncio.run(w.h.word("owner-room", "owner", "edit yes, green", new["card"])) is True      # his own edit's card: none
    assert len(w.pairs()) == 1 and (w.led.texting_last("gamma") or {})["parts"] == json.dumps(["yes, green"])
    asks = w.card_of("is the trail open", w.base + 2000, [], key="delta")
    assert asyncio.run(w.h.word("owner-room", "owner", "edit no, closed till may", (w.led.texting_get(asks) or {})["card"])) is True
    assert [(x["chose"], x["drafted"], x["theirs"], x["his"]) for x in w.pairs("delta")] == [("held", [], ["is the trail open"], ["no, closed till may"])]
    w.owner("it was great", w.base + 3000)                         # his text after the edit's card: nothing joins an edit's pair
    assert len(w.pairs()) == 1 and w.pairs()[0]["his"] == ["yes!! the green one"]


def test_the_pairs_file_is_private_capped_and_no_word_of_a_text_reaches_a_log_or_the_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                                            caplog: pytest.LogCaptureFixture) -> None:
    """T7 (R4)."""
    caplog.set_level(logging.DEBUG)
    w = World(tmp_path / "a")
    seen: list[tuple[int, int, int]] = []
    real = os.replace

    def replace(src: Any, dst: Any) -> None:                         # the temp file and the folder, before the rename
        if Path(dst).parent.name == "replies":
            seen.append((stat.S_IMODE(Path(src).stat().st_mode), stat.S_IMODE(Path(dst).parent.stat().st_mode), int(Path(dst).exists())))
        real(src, dst)
    monkeypatch.setattr(config.os, "replace", replace)
    rid = w.card_of("is zorbquix still on", w.base, ["yes, the vexmorrow one"])
    w.owner("it is, wumplebrack at eight", w.base + 300)
    assert seen == [(0o600, 0o700, 0)] and stat.S_IMODE((w.priv / "replies" / "gamma.jsonl").stat().st_mode) == 0o600
    assert (w.led.texting_get(rid) or {})["state"] == "withdrawn"
    logs = "\n".join(r.getMessage() for r in caplog.records)
    for word in ("zorbquix", "vexmorrow", "wumplebrack"):
        assert word not in logs
        for f in tmp_path.rglob("*"):
            if f.is_file() and f.name != "gamma.jsonl" and not f.name.startswith("ledger.sqlite"):
                assert word not in f.read_text(errors="replace"), f
    db = sqlite3.connect(tmp_path / "a" / "ledger.sqlite")
    for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        cols = [c[1] for c in db.execute(f"PRAGMA table_info({t})")]
        for r in db.execute(f"SELECT * FROM {t}"):
            for col, v in zip(cols, r):
                assert "wumplebrack" not in str(v), (t, col)
                assert "zorbquix" not in str(v) or (t, col) == ("texting", "shown"), (t, col)
    cap = World(tmp_path / "cap")                                    # the newest 50 kept
    old = [{"t": cap.base - 1000 + i, "chose": "none", "drafted": [], "theirs": [f"old {i}"], "his": [f"was {i}"]} for i in range(50)]
    (cap.priv / "replies").mkdir(mode=0o700)
    (cap.priv / "replies" / "gamma.jsonl").write_text("".join(json.dumps(x) + "\n" for x in old[:9]) + "{cut off\n"
                                                     + "".join(json.dumps(x) + "\n" for x in old[9:]))     # a line that does not read: dropped
    cap.row("one more", cap.base, "none")
    cap.owner("and the 51st", cap.base + 60)
    assert cap.pairs()[:-1] == old[1:] and cap.pairs()[-1]["his"] == ["and the 51st"] and len(cap.pairs()) == 50
    odd = World(tmp_path / "odd", people=LIST.replace("[people.gamma]", '[people.".gamma"]').replace("[people.delta]", '[people."up/delta"]'))
    for key in (".gamma", "up/delta"):
        odd.row("hello there", odd.base, "none", key=key)
        odd.owner("hi!", odd.base + 60, key=key)
    assert not (odd.priv / "replies").exists() and [p.name for p in odd.priv.rglob("*.jsonl")] == []


def test_after_a_restart_a_cards_quotes_stand_in_for_their_words_and_a_none_keeps_none(tmp_path: Path) -> None:
    """T7b (R2): the intake made anew between their text and his."""
    w = World(tmp_path)
    w.card_of(["is the van free friday", "for the move"], w.base, ["yes all day"])
    w.row("lol ok", w.base + 600, "none", key="delta")
    w.fresh()
    w.owner("friday works", w.base + 900)
    w.owner("ha", w.base + 900, key="delta")
    assert [(x["theirs"], x["drafted"]) for x in w.pairs()] == [(["is the van free friday", "for the move"], ["yes all day"])]
    assert [(x["chose"], x["theirs"]) for x in w.pairs("delta")] == [("none", [])]


def test_only_the_texts_a_restart_lost_are_kept_again_ahead_of_any_since_with_his_open_pair_left_open(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """What the link reads again before it watches a chat (Link.unheard, heard), at the intake: only texts of the last two hours
    cost a read, the bridge's other rows are left alone, and a row that is no row costs one log line with no word of a text."""
    w = World(tmp_path)
    w.them("from this morning", w.now - 3 * HOUR)
    w.fresh()
    p = w.p()
    assert w.it.unheard(p) == 0                                     # nothing of the last two hours: no read
    lost = [w.them("is the van free friday", w.now - 900), w.them("for the move", w.now - 890)]
    assert w.it.unheard(p) == 0                                     # in memory still
    w.row("lol ok", w.now - 800, "none")
    w.owner("friday works", w.now - 700)
    assert [x["his"] for x in w.pairs()] == [["friday works"]]
    heard = w.it.pairs.heard["gamma"]
    for g in lost:
        del heard[g]
    assert w.it.unheard(p) == 2 * pairs.HEARD
    rows = [{"id": 9, "guid": "gamma-new", "text": "one the watch has not handed on"}, {"id": 8, "guid": lost[1], "text": "for the move"},
            {"id": 7, "guid": lost[0], "text": "is the van free friday"}, {"id": 6, "guid": "his", "is_from_me": True, "text": "his own"}]
    w.it.heard(p, rows)
    assert list(w.it.pairs.heard["gamma"].values()) == ["is the van free friday", "for the move", "lol ok"] and w.it.unheard(p) == 0
    w.owner("bring straps", w.now - 650)                            # still the pair his last text opened
    assert [x["his"] for x in w.pairs()] == [["friday works", "bring straps"]]
    w.fresh()
    w.it.heard(p, [{"id": "no number", "guid": lost[0], "text": "wumplebrack"}])
    assert w.it.pairs.heard == {} and [r.getMessage() for r in caplog.records if "read again" in r.getMessage()] == [
        "texting: the last texts of gamma were not read again: ValueError"]
    for n in range(pairs.HEARD + 5):                                # more in two hours than are ever kept: nothing is lost
        w.them(f"text {n}", w.now - 600 + n)
    assert w.it.unheard(p) == 0


def test_a_pairs_folder_that_cannot_be_made_costs_one_log_line_and_nothing_else(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """T8 (R4), at the intake: a plain file stands where the folder goes."""
    caplog.set_level(logging.DEBUG)

    def go(x: World) -> None:
        (x.priv / "replies").write_text("not a folder")
        x.row("did you feed the fish", x.base, "none")
        assert x.owner("fed the fish", x.base + 60) == "owner"
    w, _ = both(tmp_path, go)
    mine = [r.getMessage() for r in caplog.records if "pair" in r.getMessage()]
    assert mine == ["texting: no reply pair kept for gamma: NotADirectoryError"]
    states = dict(w.led.db.execute("SELECT note, state FROM inbound WHERE sender = 'owner'").fetchall())
    assert states == {"the owner's own text": "filed"} and [r["state"] for r in w.led.texting_rows("gamma", "cancelled")] == ["cancelled"]


def pack_of(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lines: str | None, folder: bool = False) -> tuple[str, Ledger, int]:
    """One decision of the writer's (its clock and tag fixed) with `lines` as alex's pairs file (None: no file at all)."""
    w, led = writer_setup(tmp_path, monkeypatch)
    w.clock = lambda: 1_900_000_000.0
    monkeypatch.setattr(writer.secrets, "token_hex", lambda n: "f00d")
    f = tmp_path / "private" / "texting" / "replies" / "alex.jsonl"
    if lines is not None or folder:
        f.parent.mkdir(mode=0o700)
        if folder:
            f.mkdir()
        else:
            f.write_text(lines or "")
    r = deciding(led, ago=900)
    led.inbound_set("g-1", created=1_900_000_000.0 - 900)
    monkeypatch.setenv("FAKE_CLAUDE_JSON", answer(decision="none"))
    asyncio.run(w.decide(led.texting_get(int(r["id"])) or {}))
    return (tmp_path / "stdin.txt").read_text(), led, int(r["id"])


def pair(t: float, theirs: list[str], his: list[str], chose: str = "none", drafted: list[str] | None = None) -> str:
    return json.dumps({"t": t, "chose": chose, "drafted": drafted or [], "theirs": theirs, "his": his}) + "\n"


def fenced(pack: str) -> list[str]:
    return [x.split(" ===")[0].removeprefix("=== ") for x in pack.split("\n") if x.startswith("=== ") and not x.startswith("=== end ")]


def test_the_writer_reads_the_last_eight_pairs_oldest_first_between_the_sheet_and_the_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T9 (R6)."""
    first = 1_900_000_000.0 - 900
    rows = [pair(first - 9000 + 600 * i, [f"note {i}"], [f"reply {i}"]) for i in range(7)]
    rows += [pair(first - 60, ["can you grab milk\nthe oat one"], ["on it\nanything else?"], "reply", ["sure"]),
             pair(first - 30, ["x" * 900], ["y" * 900], "reply", ["z" * 300])]
    pack, led, rid = pack_of(tmp_path, monkeypatch, "".join(rows))
    assert fenced(pack) == ["baseline f00d", "sheet f00d", "how the owner answered f00d", "thread f00d", "their texts f00d", "memory f00d", "place f00d", "held f00d"]
    body = pack.split("=== how the owner answered f00d ===\n")[1].split("\n=== end how the owner answered f00d ===")[0].split("\n")
    assert len(body) == 8 and body[0].split(" | ")[1] == 'them: "note 1"' and body[5].split(" | ")[1] == 'them: "note 6"'
    when = datetime.fromtimestamp(first - 60).astimezone().strftime("%m-%d %H:%M")
    assert body[6] == f'{when} | them: "can you grab milk / the oat one" | chosen reply: "sure" | the owner sent: "on it / anything else?"'
    assert len(body[7]) == 1000 and body[7].endswith("...") and "\n" not in body[7]
    assert body[1] == f'{datetime.fromtimestamp(first - 9000 + 1200).astimezone():%m-%d %H:%M} | them: "note 2" | chosen none | the owner sent: "reply 2"'
    assert (led.texting_get(rid) or {})["state"] == "decided"


def test_no_pair_made_before_the_row_is_no_fence_and_the_pack_is_mains(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T10 (R6): a person with no pairs (a guard) and one whose only pairs are from after the row's first text: the same pack,
    byte for byte, and no fence."""
    none, _, _ = pack_of(tmp_path / "none", monkeypatch, None)
    after, _, _ = pack_of(tmp_path / "after", monkeypatch, pair(1_900_000_000.0 - 899, ["later"], ["much later"]) + pair(1_900_000_000.0 - 900, ["at"], ["once"]))
    assert after == none and "how the owner answered" not in none
    assert fenced(none) == ["baseline f00d", "sheet f00d", "thread f00d", "their texts f00d", "memory f00d", "place f00d", "held f00d"]


def test_a_pairs_file_that_does_not_read_costs_the_fence_or_its_bad_lines_never_the_decision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                                            caplog: pytest.LogCaptureFixture) -> None:
    """T8 (R4), at the writer: lines that do not read are passed over; a file that cannot be read at all is no fence."""
    caplog.set_level(logging.DEBUG)
    first = 1_900_000_000.0 - 900
    some, led, rid = pack_of(tmp_path / "some", monkeypatch, "{not json\n" + pair(first - 60, ["hi"], ["hey you"]) + '["a list"]\n'
                             + json.dumps({"t": first - 50, "chose": "none", "theirs": ["ok"], "his": 7}) + "\n")
    assert (led.texting_get(rid) or {})["state"] == "decided"
    body = some.split("=== how the owner answered f00d ===\n")[1].split("\n=== end")[0]
    assert body.endswith('| them: "hi" | chosen none | the owner sent: "hey you"') and "\n" not in body
    bad, led, rid = pack_of(tmp_path / "bad", monkeypatch, "{not json\n\x00\x01\n")
    assert (led.texting_get(rid) or {})["state"] == "decided" and "how the owner answered" not in bad
    gone, led, rid = pack_of(tmp_path / "dir", monkeypatch, None, folder=True)
    assert (led.texting_get(rid) or {})["state"] == "decided" and "how the owner answered" not in gone
    said = [r.getMessage() for r in caplog.records if "pair" in r.getMessage()]
    assert said == ["texting: a reply pair of alex did not read and is passed over: JSONDecodeError"] * 2 + \
        ["texting: the reply pairs of alex were not read: IsADirectoryError"]
