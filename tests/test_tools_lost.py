"""An add-on that Claude Code's init says failed or needs-auth is named, never silent: once a process start, since Claude Code
2.1.347 sends its init again at every turn's start with the same statuses. A room that answers the owner alone has one line on
the turn's card; a room with people never there, and the machine room one line by the jobs' alert route instead; in both the
turn's row says it in its note. `pending` can still connect and is never named. And a turn yerkd's own stop cut is no failed
turn in yerk status's summary. Every room, account, add-on and folder here is made up."""
import json
import shutil
import time
from pathlib import Path

import pytest
from test_jobs import Rec

from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import Turn
from yerk_ai.ledger import Ledger
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
SERVERS = [{"name": "yerk", "status": "connected"}, {"name": "lantern", "status": "failed"},
           {"name": "abacus", "status": "needs-auth"}]
CARD_LINES = ["lantern didn't connect at the start, so", "its tools are missing for now",     # each held to phone width
              "abacus didn't connect at the start, so", "its tools are missing for now"]
MACHINE = [("machine", "example-room: lantern didn't connect at the start, so its tools are missing for now"),
           ("machine", "example-room: abacus didn't connect at the start, so its tools are missing for now")]
NOTE = "tools lost at start: lantern failed, abacus needs-auth"


class Cards(Rec):
    """Rec, with each card text a room posts or edits kept with its room's name."""

    def __init__(self):
        super().__init__()
        self.card_texts = []

    def open_card(self, room, text, kind="turn"):
        self.card_texts.append((room, str(text)))

    def progress(self, room, text):
        self.card_texts.append((room, str(text)))


@pytest.fixture
def den(tmp_path, monkeypatch):
    """A daemon on a copy of the example layer: its room example-room (the owner's, or with `people` a family room with one
    person) and a machine room on one recording channel, the stand-in Claude Code on one made-up account, its init's add-ons
    `servers`; the room shut after the test's last check."""
    made = []

    def make(servers, people=False):
        monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
        monkeypatch.setenv("FAKE_CLAUDE_MCP", json.dumps(servers))
        priv, state = tmp_path / "private", tmp_path / "state"
        shutil.copytree(EXAMPLE_PRIVATE, priv)
        state.mkdir()
        y = Yerkd(priv, state, only_account=Account("loft", tmp_path / "cfg-loft"))
        chan = Cards()
        y.room_confs["machine"] = {"role": "machine", "model": "m"}
        y.channels["machine"] = chan
        if people:
            y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
        made.append(room := y.add_room("example-room", chan))
        return y, room, chan

    yield make
    for room in made:
        room.shutdown()


def turn(y, room, mid, text):
    """One message from the owner, read to its end: its turn's row and its inbound row."""
    y.ledger.inbound_add(mid, room.name, "c", "owner", len(text))
    room.submit(Inbound(mid, "owner", text))
    end = time.time() + 20
    while (room.busy or room.queue or not (y.ledger.inbound_get(mid) or {}).get("answered")) and time.time() < end:
        time.sleep(0.02)
    rows = y.ledger._select("SELECT * FROM turns WHERE room = ? ORDER BY id", (room.name,))
    return rows[-1], y.ledger.inbound_get(mid)


def lines_of(texts):
    """Each card text's lines past its head that name an add-on: what Room._lost put there."""
    return [[x for x in t.split("\n")[1:] if "didn't connect" in x or x == "its tools are missing for now"] for t in texts]


def test_an_add_on_that_failed_or_needs_auth_at_the_start_is_one_line_on_an_owner_rooms_card_and_its_rows_note(den):
    """T1: the init names lantern failed and abacus needs-auth beside yerk connected: the owner room's card has each one's line
    once, under its head, from the init on; the row's note says both; nothing goes to the machine room or as a notice."""
    y, room, chan = den(SERVERS)
    row, inbound = turn(y, room, "m1", "hello")
    assert (row["outcome"], row["note"]) == ("ok", NOTE)
    assert inbound["answered"] and inbound["turn_id"] == row["id"] and [ids for _, ids in chan.replies] == [["m1"]]
    texts = [t for r, t in chan.card_texts if r == "example-room"]
    named = lines_of(texts)
    assert CARD_LINES in named and all(x in ([], CARD_LINES) for x in named)       # one line each, never twice on a card
    assert [t.split("\n")[1:5] for t in texts if lines_of([t]) != [[]]][-1] == CARD_LINES   # right under the head
    assert chan.notified == [] and chan.notices == []


def test_a_room_with_people_never_has_the_line_on_its_card_and_the_machine_room_gets_one_line_each(den):
    """T2: the same init in a room with people: no card of the room says it, the machine room has one line for each add-on,
    the row's note says both."""
    y, room, chan = den(SERVERS, people=True)
    row, inbound = turn(y, room, "m1", "hello")
    assert (row["outcome"], row["note"]) == ("ok", NOTE)
    assert inbound["answered"] and inbound["turn_id"] == row["id"]
    texts = [t for _, t in chan.card_texts]
    assert texts and not any("didn't connect" in t or "missing for now" in t for t in texts)
    assert chan.notified == MACHINE and chan.notices == []


@pytest.mark.parametrize("servers", [[{"name": "yerk", "status": "connected"}, {"name": "lantern", "status": "pending"}],
                                     [{"name": "yerk", "status": "connected"}, {"name": "lantern", "status": "connected"}]],
                         ids=["pending", "connected"])
@pytest.mark.parametrize("people", [False, True], ids=["owner", "people"])
def test_an_add_on_pending_or_every_one_connected_names_nothing(den, servers, people):
    """T3: an add-on still `pending` can connect yet, and every one connected is the usual start: no card line, no note, no
    line in the machine room, in an owner room or one with people. The reader first: of an init's add-ons beside one failed,
    that one alone is down."""
    t = Turn(started=0.0)
    t.observe(0.0, {"type": "system", "subtype": "init", "mcp_servers": [*servers, {"name": "kettle", "status": "failed"}]})
    assert t.down == {"kettle": "failed"}
    y, room, chan = den(servers, people=people)
    row, inbound = turn(y, room, "m1", "hello")
    assert (row["outcome"], row["note"], bool(inbound["answered"])) == ("ok", None, True)
    assert chan.card_texts and not any("didn't connect" in t or "missing for now" in t for _, t in chan.card_texts)
    assert chan.notified == [] and chan.notices == []


@pytest.mark.parametrize("people", [False, True], ids=["owner", "people"])
def test_the_init_of_the_processs_next_turn_says_it_again_and_nothing_is_named_twice(den, people):
    """T4: Claude Code sends its init again at the next turn's start, the same add-on still failed: the same process names
    nothing more: the second turn's card has no line, its row no note, the machine room no second line."""
    y, room, chan = den(SERVERS, people=people)
    first, _ = turn(y, room, "m1", "hello")
    pid, cards = room.rp.proc.pid, len(chan.card_texts)
    second, inbound = turn(y, room, "m2", "and again")
    assert room.rp.proc.pid == pid and second["session_id"] == first["session_id"]     # the same process, its second init
    assert (first["note"], second["outcome"], second["note"], bool(inbound["answered"])) == (NOTE, "ok", None, True)
    later = [t for _, t in chan.card_texts[cards:]]
    assert later and not any("didn't connect" in t or "missing for now" in t for t in later)
    assert chan.notified == (MACHINE if people else [])
    assert [ids for _, ids in chan.replies] == [["m1"], ["m2"]]


def test_a_turn_yerkds_stop_cut_is_no_failed_turn_in_the_summary_and_an_exited_one_still_is(tmp_path):
    """T5: yerk status's failed turns (Ledger.turn_summary) leave out a turn yerkd's own stop cut, as a compacted or dropped
    one; a turn whose process ended on its own is still there, by its class."""
    led = Ledger(tmp_path / "ledger.sqlite")
    for outcome, failure in (("ok", None), ("cut", None), ("exited", "fatal"), ("compacted", None), ("dropped", None), ("cut", None)):
        led.record(room="den", account="loft", session_id="s1", started=100.0, ended=101.0, outcome=outcome, failure=failure)
    last, failed = led.turn_summary(50.0)
    assert last == {"den": 101.0}
    assert failed == [{"room": "den", "outcome": "exited", "failure": "fatal", "n": 1}]
