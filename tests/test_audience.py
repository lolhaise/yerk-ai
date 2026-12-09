"""Who a room answers, its audience (config.audience: its privacy and its people), is bound with its session, and a session
made for one audience is never resumed, copied or carried into the room once it answers another. The one place a session
is chosen (engine.RoomProcess.start) mints a new one; the room (room.Room) drops every file that would carry the old one's
words, closes its process and starts the new session with AUDIENCE_RECAP alone, which carries nothing of it. The case
behind it: a stand-in room switched to answer a person still held the owner's turns of two earlier days, an owner day log
read among them, at its first turn with that person. Every person, room and canary here is made up."""
import json
import re
from pathlib import Path

import pytest

from yerk_ai.accounts import Account
from yerk_ai.config import OWNER_AUDIENCE, audience, table
from yerk_ai.engine import RoomProcess, RoomSpec, SessionTable
from yerk_ai.ledger import Ledger
from yerk_ai.lifted.classify import FailureTable

FAKE = Path(__file__).with_name("fake_claude.py")
FAMILY = {"privacy": "family", "people": [11]}


@pytest.fixture
def make(tmp_path, monkeypatch):
    """A room's process on the stand-in, its spec answering `aud`."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    ledger, failures = Ledger(tmp_path / "ledger.sqlite"), FailureTable.load(table("failures.toml"))

    def _make(aud=""):
        spec = RoomSpec(room="r1", model="m", cwd=tmp_path, tools=["Read"], audience=aud)
        return RoomProcess(spec, Account("one", tmp_path / "cfg"), tmp_path, ledger=ledger, failures=failures)
    return _make


def starts(tmp_path):
    return [json.loads(x)["argv"] for x in (tmp_path / "argv.jsonl").read_text().splitlines()]


def row(state, room):
    return SessionTable(state / "sessions.json").get(room) or {}


# T5 (D3)
def test_the_audience_is_the_rooms_privacy_and_its_people_in_one_fixed_form():
    owner, fam = audience("r", {"privacy": "owner"}), audience("r", FAMILY)
    assert re.fullmatch(r"[0-9a-f]{16}", owner) and owner == audience("r", {}) == OWNER_AUDIENCE    # unset privacy: the owner's
    assert fam != owner and audience("r", {"privacy": "family"}) not in (owner, fam)
    assert audience("r", {"privacy": "family", "people": [11, 22]}) == audience("r", {"privacy": "family", "people": [22, "11"]})
    assert audience("r", {"privacy": "family", "people": [11, 22, 31]}) != audience("r", {"privacy": "family", "people": [11, 22]})
    assert audience("r", {"privacy": "shared", "people": [11]}) != fam


# T6 (D4, D5)
def test_every_bind_writes_the_audience_so_a_row_never_keeps_another_sessions(tmp_path):
    t = SessionTable(tmp_path / "sessions.json")
    t.bind("r1", "s-one", "one", audience="a" * 16)
    t.bind("r1", "s-two", "one", audience="b" * 16)
    assert t.get("r1")["audience"] == "b" * 16
    t.bind("r1", "s-three", "one")                        # a bind that names none leaves none, never the row's old one
    assert t.get("r1")["audience"] == "" and t.get("r1")["session_id"] == "s-three"


def test_a_start_resumes_only_a_session_made_for_who_the_room_answers_and_never_copies_or_resumes_another(make, tmp_path):
    fam = audience("r1", FAMILY)
    with make(OWNER_AUDIENCE) as rp:
        sid = rp.start()
        rp.ask("one", timeout=20)
    with make(fam) as rp:                                 # who it answers changed: a new session, never --resume
        new = rp.start()
    argv = starts(tmp_path)[-1]
    assert new != sid and "--resume" not in argv and argv[argv.index("--session-id") + 1] == new
    assert (row(tmp_path, "r1")["session_id"], row(tmp_path, "r1")["audience"]) == (new, fam)
    with make(fam) as rp:                                 # the same audience: resumed as ever
        assert rp.start() == new
    argv = starts(tmp_path)[-1]
    assert argv[argv.index("--resume") + 1] == new
    with make(OWNER_AUDIENCE) as rp:                      # a copy of a session made for others is never made
        with pytest.raises(RuntimeError, match="another audience"):
            rp.start(fork=True)
        with pytest.raises(RuntimeError, match="another audience"):
            rp.start(resume=new, audience=fam)            # nor a resume of one, by the audience its caller gives
    assert (row(tmp_path, "r1")["session_id"], row(tmp_path, "r1")["audience"]) == (new, fam)
    assert len(starts(tmp_path)) == 3                     # neither refusal launched anything
    with make(fam) as rp:
        assert rp.start(resume=new, audience=fam) == new


# T8 (D6)
def test_a_row_from_before_audiences_goes_on_in_an_owner_room_stamped_and_a_family_room_starts_fresh_once(make, tmp_path):
    rows = tmp_path / "sessions.json"

    def unstamped():
        data = json.loads(rows.read_text())
        data["r1"].pop("audience", None)
        rows.write_text(json.dumps(data))
    with make() as rp:
        sid = rp.start()
        rp.ask("one", timeout=20)
    unstamped()
    with make(OWNER_AUDIENCE) as rp:
        assert rp.start() == sid
    assert row(tmp_path, "r1")["audience"] == OWNER_AUDIENCE          # stamped
    unstamped()
    fam = audience("r1", FAMILY)
    with make(fam) as rp:                                 # whether it was switched cannot be read: a new session
        new = rp.start()
    assert new != sid and row(tmp_path, "r1")["audience"] == fam
    with make(fam) as rp:                                 # once
        assert rp.start() == new
