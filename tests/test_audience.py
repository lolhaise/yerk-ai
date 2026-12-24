"""Who a room answers, its audience (config.audience: its privacy and its people), is bound with its session, and a session
made for one audience is never resumed, copied or carried into the room once it answers another. The one place a session
is chosen (engine.RoomProcess.start) mints a new one; the room (room.Room) drops every file that would carry the old one's
words, closes its process and starts the new session with AUDIENCE_RECAP alone, which carries nothing of it. The case
behind it: a stand-in room switched to answer a person still held the owner's turns of two earlier days, an owner day log
read among them, at its first turn with that person. Every person, room and canary here is made up."""
import asyncio
import json
import linecache
import re
import sys
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_jobs import ENV, FakeSystemd, Rec, manager, ran, watch, watching, write_jobs
from test_people import install
from test_workers import ended, setup  # noqa: F401  (setup: a fixture)

from yerk_ai import jobs
from yerk_ai import room as roommod
from yerk_ai import words
from yerk_ai import workers as wk
from yerk_ai.accounts import Account, Cooldowns
from yerk_ai.config import OWNER_AUDIENCE, audience, people, table
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, RoomSpec, SessionTable
from yerk_ai.ledger import Ledger
from yerk_ai.lifted.classify import FailureTable
from yerk_ai.room import AUDIENCE_RECAP, CARRY, Inbound, Room

FAKE = Path(__file__).with_name("fake_claude.py")
CANARY = "quillfeather-7731"                      # the earlier session's own word: never in the new one
FAMILY = {"privacy": "family", "people": [11]}


@pytest.fixture(autouse=True)
def rooms_shut(monkeypatch):
    """Every Room a test here makes is shut at its end, after its last check: a room left running keeps its stand-in process,
    its pipes and its session lock open in the suite's own process to the end of the whole run, and past 500 open descriptors
    conftest's `descriptors` collects garbage after every test that follows."""
    made, real = [], Room.__init__

    def init(self, *a, **kw):
        real(self, *a, **kw)
        made.append(self)
    monkeypatch.setattr(Room, "__init__", init)
    yield
    for room in made:
        room.shutdown()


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


class Chan:
    def __init__(self):
        self.replies = []

    def open_card(self, room, text, kind="turn"):
        pass

    def taken(self, room, message_id):
        pass

    def waiting(self, room, message_id):
        pass

    def unwait(self, room, message_id):
        pass

    def progress(self, room, text):
        pass

    def reply(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return [f"m{len(self.replies)}"]

    def notice(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return ["n1"]

    def silent(self, room, inbound, card, key=None):
        return ["c1"]


@pytest.fixture
def room_env(tmp_path, monkeypatch):
    """A Room on the stand-in whose spec is built at each start from its conf as the daemon's is (spec_for): its audience
    from the conf the Room reads, which a test changes in place as the people tool does (join_added)."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(tmp_path / "said.jsonl"))
    ledger = Ledger(tmp_path / "ledger.sqlite")

    def make_room(conf):
        spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
        return Room("r", conf, spec, [Account("one", tmp_path / "cfg1")], Chan(), tmp_path, ledger,
                    FailureTable.load(table("failures.toml")), Cooldowns(tmp_path / "cooldowns.json"))
    return make_room, ledger


def say(room, ledger, mid, text, sender="owner"):
    ledger.inbound_add(mid, room.name, "c", sender, len(text))
    msg = Inbound(mid, sender, text)
    return msg, room.submit(msg)


def until(test, timeout=20):
    end = time.time() + timeout
    while not test() and time.time() < end:
        time.sleep(0.02)
    assert test()


def wait_idle(room):
    until(lambda: not (room.busy or room.queue))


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


# T9 (D7)
def test_a_room_whose_privacy_changes_starts_a_new_session_with_the_audience_line_alone_and_carries_nothing(room_env, tmp_path):
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    _, got = say(room, ledger, "1", f"hello {CANARY}")
    assert got == "started"
    wait_idle(room)
    first, folder = room.rp.session_id, tmp_path / "rooms" / "r"
    (folder / "starts").mkdir(exist_ok=True)             # where a seed given is kept, as a room with a start file has it
    assert CANARY in room.last_reply
    room.renew()                                          # /new's recap, its last reply in it; then a move's seed, a copy's
    assert CANARY in (folder / "fresh-next").read_text()  # tail, the one kept for a way back and an ask to move
    for name, rec in (("seed.json", {"from": first, "copy": "c-1", "summary": CANARY, "last_reply": CANARY, "tail": CANARY, "made": time.time()}),
                      ("copy-tail", {"session_id": first, "text": CANARY}), ("back-tail", {"session_id": first, "text": CANARY}),
                      ("freshen", {"asked": time.time(), "tries": 0, "last": 0})):
        (folder / name).write_text(json.dumps(rec))
    assert all((folder / n).is_file() for n in CARRY) and set(CARRY) == {"seed.json", "copy-tail", "back-tail", "fresh-next", "freshen"}
    conf.update(FAMILY)
    msg, got = say(room, ledger, "2", "and now?", sender="person")
    assert got == "started"
    wait_idle(room)
    assert msg.sent == f"{AUDIENCE_RECAP}\n\nand now?"
    assert AUDIENCE_RECAP == ("(Yerk AI: who this room answers changed, so this is a new session; nothing of the earlier one is in this "
                              "context.)")
    assert room.rp.session_id != first and (row(tmp_path, "r")["session_id"], row(tmp_path, "r")["audience"]) == (room.rp.session_id, audience("r", conf))
    assert "--resume" not in starts(tmp_path)[-1] and not any((folder / n).exists() for n in CARRY)
    assert CANARY not in room.channel.replies[-1] and CANARY not in room.last_reply


def test_no_compaction_starts_or_copies_a_session_once_who_the_room_answers_changed(room_env, tmp_path):
    """The idle compaction and `yerk room compact` start no process for the room between the change and its next run, so
    no session is made for the new audience outside a run, where the room drops what would carry the old one (_turn)."""
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    room.window, room.compact_at, room.context = 100000, 0.1, 90000      # big enough to compact
    conf.update(FAMILY)
    assert room.idle_compact(asked=True) is False and room.fork is None    # no copy of the owner's session
    assert room.reap_idle(force=True) and not (room.rp and room.rp.alive())
    n = len(starts(tmp_path))
    assert room.compact_now() == "fresh" and len(starts(tmp_path)) == n    # none alive: none started to compact
    assert room.idle_compact(asked=True) is False and len(starts(tmp_path)) == n
    msg, _ = say(room, ledger, "2", "hi", sender="person")
    wait_idle(room)
    assert msg.sent == f"{AUDIENCE_RECAP}\n\nhi" and len(starts(tmp_path)) == n + 1


# T10 (D7, through the people tool)
def her_room(tmp_path, monkeypatch, **kw):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    priv, state = install(tmp_path, **kw)
    y = Yerkd(priv, state, only_account=Account("one", tmp_path / "cfg1"))
    return y, y.add_room("her-room", Chan()), state


def joined(y, *ids):
    y.joined("her-room", [{"id": str(i), "name": f"p{i}", "day": "Jan 1", "by": "m:1"} for i in ids])


def test_a_person_added_by_the_people_tool_meets_a_new_session_idle_or_after_the_running_turn_never_folded_in(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch)
    _, got = say(room, y.ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    assert y.carried("her-room", "one") == "\n" + words.CARRIED          # an account change's line: the session goes on
    joined(y, 41)                                         # idle, its process alive
    assert 41 in people("her-room", y.room_confs["her-room"]) and room.rp is not None and room.rp.alive()
    assert y.carried("her-room", "one") == ""             # it does not: its next message starts a new one
    msg, _ = say(room, y.ledger, "2", "hi from the newcomer", sender="person")
    wait_idle(room)
    second = room.rp.session_id
    assert second != first and msg.sent == f"{AUDIENCE_RECAP}\n\nhi from the newcomer"
    assert row(state, "her-room")["audience"] == audience("her-room", y.room_confs["her-room"])
    said, _ = say(room, y.ledger, "3", "SLOW a long one", sender="person")   # a person's turn running when the people change
    until(lambda: room.reading)
    joined(y, 41, 51)
    late, got = say(room, y.ledger, "4", "and one more", sender="person")
    assert got == "queued"                                # a person's line joins a person's turn: never folded into a session made for others
    wait_idle(room)
    assert said.sent == "SLOW a long one" and room.rp.session_id not in (first, second)
    assert late.sent == f"{AUDIENCE_RECAP}\n\nand one more" and "and one more" not in room.channel.replies[-2]


# T11 (D7: the way back)
def test_back_to_a_session_made_for_another_audience_is_refused_and_the_row_stays(room_env, tmp_path):
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    first, folder = room.rp.session_id, tmp_path / "rooms" / "r"
    say(room, ledger, "2", "and again")
    wait_idle(room)
    at = time.time()
    moved = {"from": "s-before", "from_transcript": "", "from_account": "one", "copy": "c-1", "copy_transcript": "", "to": first, "at": at, "since": at}
    for rec, now in (({**moved, "from_audience": OWNER_AUDIENCE}, FAMILY), (moved, FAMILY), ({**moved, "from_audience": audience("r", FAMILY)}, {})):
        conf.clear()
        conf.update(now)
        (folder / "moved.json").write_text(json.dumps(rec))
        before = row(tmp_path, "r")
        assert room.back() == (False, words.BACK_AUDIENCE), (rec.get("from_audience"), now)
        assert row(tmp_path, "r") == before and json.loads((folder / "moved.json").read_text()) == rec
    assert words.BACK_AUDIENCE == ("who this room answers changed since the move: the session it was moved from is not for them, so it "
                                   "stays on its own")
    conf.clear()
    (folder / "moved.json").write_text(json.dumps(moved))   # from before audiences, on an owner room: back as ever
    ok, _ = room.back()
    assert ok and row(tmp_path, "r")["session_id"] == "s-before"


# T12 (D5, D7: a restart)
def test_a_restart_that_reads_the_room_as_family_with_people_starts_a_new_session(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch, privacy="owner", listed="")
    say(room, y.ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    assert row(state, "her-room")["audience"] == OWNER_AUDIENCE
    room.shutdown()
    toml = tmp_path / "private" / "rooms.toml"
    toml.write_text(toml.read_text().replace('privacy = "owner"\npeople = []', 'privacy = "family"\npeople = [31]'))
    y2 = Yerkd(tmp_path / "private", state, only_account=Account("one", tmp_path / "cfg1"))
    room2 = y2.add_room("her-room", Chan())
    msg, _ = say(room2, y2.ledger, "2", "a person's first", sender="person")
    wait_idle(room2)
    assert room2.rp.session_id != first and "--resume" not in starts(tmp_path)[-1]
    assert msg.sent == f"{AUDIENCE_RECAP}\n\na person's first" and row(state, "her-room")["audience"] == audience("her-room", y2.room_confs["her-room"])


# T13 (D8)
def test_a_person_dropped_starts_a_new_session_as_one_added_does(room_env, tmp_path):
    make_room, ledger = room_env
    conf = {"privacy": "family", "people": [11, 22]}
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}", sender="person")
    wait_idle(room)
    first = room.rp.session_id
    conf["people"] = [11]
    msg, _ = say(room, ledger, "2", "just us now", sender="person")
    wait_idle(room)
    assert room.rp.session_id != first and msg.sent == f"{AUDIENCE_RECAP}\n\njust us now"
    say(room, ledger, "3", "and on", sender="person")     # the same people: the same session
    wait_idle(room)
    assert row(tmp_path, "r")["session_id"] == room.rp.session_id != first


# F1: who the room answers changes during the owner's own turn (the people tool: join_added changes the conf the Room reads
# in place), and a process starts again inside that run: nothing the earlier session carried reaches the new one.
SUMMARY = "tinderwick-4419"                       # made up: a move's summary, written while the room answered the owner


def said(tmp_path, end):
    """Every text the stand-in was given (FAKE_CLAUDE_STDIN), in order, that ends with `end`."""
    return [t for t in map(json.loads, (tmp_path / "said.jsonl").read_text().splitlines()) if t.endswith(end)]


def seeded(tmp_path, room, **extra):
    """A move's seed waiting for a fresh session, as _move writes it (seed.json), its summary and last reply SUMMARY."""
    folder = tmp_path / "rooms" / room.name
    (folder / "starts").mkdir(exist_ok=True)
    (folder / "seed.json").write_text(json.dumps({"from": room.rp.session_id, "copy": "c-1", "copy_transcript": "", "summary": SUMMARY,
                                                  "last_reply": SUMMARY, "tail": "", "made": time.time(), **extra}))
    return folder


def test_the_retry_after_a_change_between_runs_carries_nothing_the_control(room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    assert CANARY in room.last_reply
    conf.update(FAMILY)                           # between runs: the run's top (D7)
    msg, got = say(room, ledger, "2", "SLOW EMPTY_TWICE go on")
    assert got == "started"
    wait_idle(room)
    assert row(tmp_path, "r")["audience"] == audience("r", conf) and CANARY not in msg.sent


def test_a_restart_after_a_change_inside_the_run_starts_fresh_and_the_retry_carries_no_last_reply(room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    assert CANARY in room.last_reply and row(tmp_path, "r")["audience"] == OWNER_AUDIENCE
    msg, got = say(room, ledger, "2", "SLOW EMPTY_TWICE go on")     # empty: the same session resumed, then fresh with a recap
    assert got == "started"
    until(lambda: room.reading)
    conf.update(FAMILY)                           # the people tool during the owner's own turn
    wait_idle(room)
    r, after = row(tmp_path, "r"), said(tmp_path, "go on")[1:]      # what each process was given after the change
    assert r["session_id"] != first and r["audience"] == audience("r", conf) and len(after) == 2
    assert after[0] == after[1] == msg.sent == f"{AUDIENCE_RECAP}\n\nSLOW EMPTY_TWICE go on"   # the retry's line too


def test_a_seed_waiting_is_never_given_to_a_session_started_after_a_change_inside_the_run(room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    folder = seeded(tmp_path, room)
    msg, got = say(room, ledger, "2", "SLOW EMPTY_TWICE go on")     # its run starts fresh with the seed (owner era: given)
    assert got == "started"
    until(lambda: room.reading)
    assert SUMMARY in msg.sent
    conf.update(FAMILY)
    wait_idle(room)
    after = said(tmp_path, "go on")[1:]
    assert row(tmp_path, "r")["audience"] == audience("r", conf) and len(after) == 2
    assert after[0] == after[1] == f"{AUDIENCE_RECAP}\n\nSLOW EMPTY_TWICE go on"
    assert not any((folder / name).exists() for name in CARRY)


def test_a_hop_after_a_change_inside_the_run_gives_the_next_accounts_session_no_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(tmp_path / "said.jsonl"))
    ledger = Ledger(tmp_path / "ledger.sqlite")
    conf: dict = {}
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
    room = Room("r", conf, spec, [Account("one", tmp_path / "cfg1"), Account("two", tmp_path / "cfg2")], Chan(), tmp_path,
                ledger, FailureTable.load(table("failures.toml")), Cooldowns(tmp_path / "cooldowns.json"))
    say(room, ledger, "1", "hello")
    wait_idle(room)
    seeded(tmp_path, room)
    monkeypatch.setenv("FAKE_CLAUDE_FAIL_DIRS", str(tmp_path / "cfg1"))   # account one at its limit from its next process
    msg, got = say(room, ledger, "2", "SLOW go on")
    assert got == "started"
    until(lambda: room.reading)
    conf.update(FAMILY)
    wait_idle(room)
    r = row(tmp_path, "r")
    if room.rp:
        room.rp.close()
    assert r["account"] == "two" and r["audience"] == audience("r", conf) and "--session-id" in starts(tmp_path)[-1]
    assert msg.sent == f"{AUDIENCE_RECAP}\n\nSLOW go on" and SUMMARY not in said(tmp_path, "go on")[-1]


def test_a_seed_is_named_and_given_only_while_the_room_answers_who_it_was_moved_under(room_env, tmp_path):
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    sid = room.rp.session_id
    folder = seeded(tmp_path, room, audience=OWNER_AUDIENCE, to=sid)
    assert room._seed_due() is not None           # the owner's room: owed to its session
    conf.update(FAMILY)
    assert room._seed_due() is None               # owed to that session no more once the room answers others
    room._seed_to("s-new")                        # nor named to a session started now
    assert json.loads((folder / "seed.json").read_text())["to"] == sid


def test_the_fresh_retry_line_carries_the_last_reply_only_while_the_room_answers_who_the_run_began_on(room_env):
    make_room, _ = room_env
    conf: dict = {}
    room = make_room(conf)
    room.last_reply, began = f"echo: {CANARY}", audience("r", conf)
    assert CANARY in room._retry_recap(began)
    conf.update(FAMILY)
    assert room._retry_recap(began) == AUDIENCE_RECAP


# F2: an audience is read as made for the session it was written with: a row whose session changed under it (main's bind
# after a rollback merges, so the field stays) is a row from before audiences (D6)
def test_an_audience_written_for_another_session_is_read_as_none_fresh_once_in_a_family_room_resumed_in_an_owners(make, tmp_path):
    def main_bound(aud):
        with make(aud) as rp:
            older = rp.start()
            rp.ask("one", timeout=20)
        with make(aud) as rp:                     # a fresh start main made: its bind wrote no audience and merged
            newer = rp.start(fresh=True)
            rp.ask("two", timeout=20)
        SessionTable(tmp_path / "sessions.json").update("r1", audience_for=older)
        return newer
    fam = audience("r1", FAMILY)
    newer = main_bound(fam)
    with make(fam) as rp:
        fresh = rp.start()
    assert fresh != newer and "--resume" not in starts(tmp_path)[-1]
    assert row(tmp_path, "r1")["audience"] == fam and row(tmp_path, "r1")["audience_for"] == fresh
    with make(fam) as rp:                         # once
        assert rp.start() == fresh
    newer = main_bound(OWNER_AUDIENCE)
    with make(OWNER_AUDIENCE) as rp:
        assert rp.start() == newer
    assert row(tmp_path, "r1")["audience_for"] == newer


# Fix 2: what a session is given in its first message is chosen for the audience of the process it is written into (its
# spec's, fixed at its start), never for a reading of the conf at another moment: a change can land after the pass's check
# and before the start reads the spec (the old process's close, the wait for it), as the people tool changes it in place.

def inside_start(monkeypatch, conf, before, after=None):
    """At the room's next fresh start (Room._start, fresh): its conf changed in place as join_added changes it, by `before`
    once the pass's check passed and the spec is not read yet, then by `after` once the process started, nothing written to
    it yet. The list it returns holds True once that start ran."""
    real, hit = Room._start, []

    def start(self, account, fresh=False):
        if not fresh or hit:
            return real(self, account, fresh=fresh)
        hit.append(True)
        conf.update(before)
        real(self, account, fresh=fresh)
        conf.update(after or {})
    monkeypatch.setattr(Room, "_start", start)
    return hit


def test_a_change_after_the_pass_check_inside_the_fresh_retrys_start_gives_its_session_no_last_reply(room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    assert CANARY in room.last_reply and row(tmp_path, "r")["audience"] == OWNER_AUDIENCE
    hit = inside_start(monkeypatch, conf, FAMILY)
    msg, got = say(room, ledger, "2", "SLOW EMPTY_TWICE go on")     # empty twice: resumed, then the fresh retry's RESUME_RECAP
    assert got == "started"
    wait_idle(room)
    r = row(tmp_path, "r")
    assert hit and r["session_id"] != first and r["audience"] == audience("r", conf)
    assert said(tmp_path, "go on")[2:] == [msg.sent] and msg.sent == f"{AUDIENCE_RECAP}\n\nSLOW EMPTY_TWICE go on"


def test_a_change_inside_the_start_of_a_run_begun_on_new_gives_its_session_no_last_reply(room_env, tmp_path, monkeypatch):
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    room.renew()                                  # /new: the next run starts fresh on NEW_RECAP, the start of the last reply in it
    assert CANARY in (tmp_path / "rooms" / "r" / "fresh-next").read_text()
    hit = inside_start(monkeypatch, conf, FAMILY)
    msg, got = say(room, ledger, "2", "go on")
    assert got == "started"
    wait_idle(room)
    r = row(tmp_path, "r")
    assert hit and r["session_id"] != first and r["audience"] == audience("r", conf)
    assert said(tmp_path, "go on") == [msg.sent] and msg.sent == f"{AUDIENCE_RECAP}\n\ngo on"
    assert not (tmp_path / "rooms" / "r" / "fresh-next").exists()


def test_a_seed_is_given_only_to_a_session_made_for_who_it_was_moved_under_whoever_the_room_answers_at_the_write(
        room_env, tmp_path, monkeypatch):
    make_room, ledger = room_env
    conf: dict = dict(FAMILY)
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    first = room.rp.session_id
    folder = seeded(tmp_path, room, audience=audience("r", conf))   # moved while the room answered 11 alone: theirs
    hit = inside_start(monkeypatch, conf, {"people": [11, 22]}, after={"people": [11]})   # 22 added, then dropped
    sends = recording(monkeypatch, conf)
    msg, got = say(room, ledger, "2", "go on")
    assert got == "started"
    wait_idle(room)
    r, minted = row(tmp_path, "r"), [a[a.index("--session-id") + 1] for a in starts(tmp_path) if "--session-id" in a]
    assert hit and r["session_id"] == minted[-1] != first and len(minted) == 3 and r["audience"] == audience("r", FAMILY)
    assert said(tmp_path, "go on") == [msg.sent] and msg.sent == "go on"     # the session made for 11 alone, bare: the one
    assert sends == [(r["audience"], r["audience"], "go on")]                # made for 11 and 22 given nothing, no seed
    assert not (folder / "seed.json").exists()    # taken with the change's drops (CARRY), as the pass's check's: it names no session


def test_a_seed_stranded_by_a_change_inside_its_fresh_start_goes_and_the_next_two_messages_resume_one_session(
        room_env, tmp_path, monkeypatch):
    make_room, ledger = room_env
    conf: dict = {}
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    folder = seeded(tmp_path, room)               # moved while the room answered the owner (none on file: from before audiences)
    hit = inside_start(monkeypatch, conf, FAMILY)  # inside the seed's own fresh start: neither named nor given
    msg, got = say(room, ledger, "2", "go on")
    assert got == "started"
    wait_idle(room)
    second, n = row(tmp_path, "r")["session_id"], len(starts(tmp_path))
    assert hit and msg.sent == "go on" and row(tmp_path, "r")["audience"] == audience("r", conf)
    for mid in ("3", "4"):
        say(room, ledger, mid, "and again")
        wait_idle(room)
        assert row(tmp_path, "r")["session_id"] == second and not (folder / "seed.json").exists()
    assert not any("--session-id" in a for a in starts(tmp_path)[n:])   # no fresh start made due by the seed


# Two changes inside one pass: a person added inside a start (the engine makes a session for the room with them) and dropped
# again during that session's turn, before the next pass's check, or the mirror (dropped inside the start, back during the
# turn). Every text written to a process (its session, who it was made for, who the room answers then) and every reply posted
# (its session, who that was made for) is recorded: (i) no text to a session made for one audience holds a reply line a
# session made for another gave, (ii) no message of the room is written to a session made for others than the room answers.
BOTH = {"privacy": "family", "people": [11, 22]}


def crossing(room_env, tmp_path, monkeypatch, start, inside, then, at=1, reap=True):
    """The room answering `start`, its first message answered (CANARY in its reply); `inside` made in place at the `at`th
    start of the next run, before its spec is read; `then` the room's next two messages, the second folded in during the
    session made inside that start, `start` again right after. Returns the sends, the replies and that session's audience."""
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = dict(start)
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    assert CANARY in room.last_reply and row(tmp_path, "r")["audience"] == audience("r", start)
    if reap:
        assert room.reap_idle(force=True)        # the idle close: the next run's first pass starts the process again
    sends, replies, calls = [], [], []
    send, real_start, reply = RoomProcess.send, Room._start, room.channel.reply

    def sending(self, text):
        sends.append((self.spec.audience, audience("r", conf), text))
        return send(self, text)

    def starting(self, account, fresh=False):
        calls.append(fresh)
        if len(calls) == at:
            conf.update(inside)                   # as join_added changes it: the spec read inside this start answers it
        return real_start(self, account, fresh=fresh)

    def replying(name, text, inbound, card=None, key=None):
        replies.append((room.rp.spec.audience, text))
        return reply(name, text, inbound, card, key=key)
    monkeypatch.setattr(RoomProcess, "send", sending)
    monkeypatch.setattr(Room, "_start", starting)
    room.channel.reply = replying
    assert say(room, ledger, "2", then[0])[1] == "started"
    until(lambda: room.reading and room.rp is not None and room.rp.session_id != first)
    made = room.rp.spec.audience                  # the session made inside that start
    assert say(room, ledger, "3", then[1])[1] == "folded"       # during its turn (CHATTY: about 2 s), before the change back
    conf.update(start)                            # the change back, as join_added makes it: in place
    wait_idle(room)
    assert made == audience("r", inside) != audience("r", start) and len(calls) >= at
    crossed = [(ra, aud) for ra, rt in replies for aud, _, text in sends if aud != ra and rt.strip().split("\n")[0][:160] in text]
    written = [(aud, now, text) for aud, now, text in sends if aud != now and not text.startswith(("/compact", "/fast"))]
    assert not crossed, f"(i) a reply of one audience's session reached a session made for another: {crossed}"
    assert not written, f"(ii) a message written to a session made for others than the room answered: {written}"
    return sends, replies


def test_a_person_added_inside_the_empty_replys_resume_and_dropped_in_its_turn_leaves_the_retry_no_reply_of_theirs(
        room_env, tmp_path, monkeypatch):
    (tmp_path / "mark.empty-2").touch()           # EMPTY_TWICE empties once: the retry's own turn answers
    sends, _ = crossing(room_env, tmp_path, monkeypatch, FAMILY, BOTH, ("EMPTY_ONCE CHATTY go on", "EMPTY_TWICE more"),
                        at=2, reap=False)         # the run's first start resumes the room's own session, the add in the resume's
    assert sends[-1] == (audience("r", FAMILY), audience("r", FAMILY), f"{AUDIENCE_RECAP}\n\nEMPTY_TWICE more")


def test_a_person_added_inside_the_first_start_and_dropped_in_its_turn_leaves_the_retry_after_the_resume_no_reply_of_theirs(
        room_env, tmp_path, monkeypatch):
    sends, _ = crossing(room_env, tmp_path, monkeypatch, FAMILY, BOTH, ("CHATTY go on", "EMPTY_TWICE more"))
    assert [t for a, _, t in sends if a == audience("r", FAMILY)][-1].endswith("\n\nEMPTY_TWICE more")


def test_a_person_added_inside_the_first_start_and_dropped_in_its_turn_is_written_nothing_of_the_room_after(
        room_env, tmp_path, monkeypatch):
    sends, replies = crossing(room_env, tmp_path, monkeypatch, FAMILY, BOTH, ("CHATTY go on", "TOO_LONG_ONCE more"))
    assert replies[-1] == (audience("r", FAMILY), f"echo: {AUDIENCE_RECAP}\n\nTOO_LONG_ONCE more")


def test_a_person_dropped_inside_the_first_start_and_back_in_its_turn_leaves_the_retry_no_reply_said_without_them(
        room_env, tmp_path, monkeypatch):
    sends, _ = crossing(room_env, tmp_path, monkeypatch, BOTH, FAMILY, ("CHATTY go on", "EMPTY_TWICE more"))
    assert [t for a, _, t in sends if a == audience("r", BOTH)][-1].endswith("\n\nEMPTY_TWICE more")


def recording(monkeypatch, conf):
    """Every text written to a process: who it was made for, who the room answers then, the text."""
    sends, real = [], RoomProcess.send

    def send(self, text):
        sends.append((self.spec.audience, audience("r", conf), text))
        return real(self, text)
    monkeypatch.setattr(RoomProcess, "send", send)
    return sends


def test_a_session_the_compactions_own_start_made_for_others_is_never_written_the_room_after_the_change_back(
        room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = dict(FAMILY)
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    real = Room._compact

    def compact(self, account):                   # the process died after its failure: the compaction starts one, a person
        self.rp.close()                           # added inside that start (the session it makes is theirs) and dropped
        conf.update(BOTH)                         # again once its /compact is written, before the next pass
        real(self, account)
        conf.update(FAMILY)
    monkeypatch.setattr(Room, "_compact", compact)
    sends = recording(monkeypatch, conf)
    msg, got = say(room, ledger, "2", "TOO_LONG_ONCE go on")
    assert got == "started"
    wait_idle(room)
    assert [s for s in sends if s[0] != s[1] and not s[2].startswith("/compact")] == []
    assert msg.sent == f"{AUDIENCE_RECAP}\n\nTOO_LONG_ONCE go on" and row(tmp_path, "r")["audience"] == audience("r", FAMILY)


def asked_compaction_adds(room_env, tmp_path, monkeypatch, renew=False):
    """A family room answered (CANARY in its last reply), its process closed; `yerk room compact` starts one, a person added
    inside that start: the session it makes is theirs, the reply kept the room's before them. With `renew`, /new first."""
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = dict(FAMILY)
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    assert CANARY in room.last_reply and room.reap_idle(force=True)
    if renew:
        room.renew()
    real = Room._start

    def start(self, account, fresh=False):
        conf.update(BOTH)
        return real(self, account, fresh=fresh)
    monkeypatch.setattr(Room, "_start", start)
    assert room.compact_now() in ("ok", "empty", "compacted")
    monkeypatch.setattr(Room, "_start", real)
    assert row(tmp_path, "r")["audience"] == audience("r", BOTH)
    return room, ledger


def test_a_reply_kept_from_before_a_person_added_inside_an_asked_compactions_start_rides_no_retry_of_theirs(
        room_env, tmp_path, monkeypatch):
    room, ledger = asked_compaction_adds(room_env, tmp_path, monkeypatch)
    msg, got = say(room, ledger, "2", "SLOW EMPTY_TWICE go on")       # empty twice: the fresh retry's RESUME_RECAP
    assert got == "started"
    wait_idle(room)
    assert msg.sent == f"{AUDIENCE_RECAP}\n\nSLOW EMPTY_TWICE go on" and CANARY not in json.dumps(said(tmp_path, "go on"))


def test_a_reply_kept_from_before_a_person_added_inside_an_asked_compactions_start_rides_no_new_line_of_theirs(
        room_env, tmp_path, monkeypatch):
    room, ledger = asked_compaction_adds(room_env, tmp_path, monkeypatch, renew=True)
    msg, got = say(room, ledger, "2", "go on")                         # /new's NEW_RECAP, built from that reply
    assert got == "started"
    wait_idle(room)
    assert said(tmp_path, "go on") == [msg.sent] and msg.sent == f"{AUDIENCE_RECAP}\n\ngo on"


def test_a_session_made_inside_the_first_start_for_a_person_added_there_is_the_runs_and_the_empty_resume_goes_on_in_it(
        room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = dict(FAMILY)
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    first = room.rp.session_id
    assert room.reap_idle(force=True)
    real, calls = Room._start, []

    def start(self, account, fresh=False):
        calls.append(fresh)
        if len(calls) == 1:
            conf.update(BOTH)                     # a person added inside it, as join_added does: the room answers them from now
        return real(self, account, fresh=fresh)
    monkeypatch.setattr(Room, "_start", start)
    sends = recording(monkeypatch, conf)
    msg, got = say(room, ledger, "2", "EMPTY_ONCE go on")              # empty: the same session once more
    assert got == "started"
    wait_idle(room)
    made = row(tmp_path, "r")
    assert made["session_id"] != first and made["audience"] == audience("r", BOTH)
    assert [t for _, _, t in sends] == ["EMPTY_ONCE go on", "EMPTY_ONCE go on"] and msg.sent == "EMPTY_ONCE go on"
    assert {a for a, _, _ in sends} == {audience("r", BOTH)} and len([s for s in starts(tmp_path) if "--session-id" in s]) == 2


# Fix 4: a message is written only into a session made for who the room answers when it is written (a person added inside a
# start and dropped before its first write: that session is never written to), and /new's line keeps its label, who the
# session whose reply it carries was made for, in its own file across a restart.

@pytest.mark.parametrize("drop", ["inside_its_start", "while_the_pack_is_built"])
def test_a_session_made_inside_a_start_for_a_person_dropped_before_its_first_write_is_never_written_to_once_they_are_back(
        room_env, tmp_path, monkeypatch, drop):
    make_room, ledger = room_env
    conf: dict = dict(FAMILY)
    room = make_room(conf)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    first = room.rp.session_id
    assert room.reap_idle(force=True)             # the idle close: the next run's first pass starts the process again
    real, pack, made, sends, send = Room._start, Room._pack_due, [], [], RoomProcess.send

    def start(self, account, fresh=False):
        if made:
            return real(self, account, fresh=fresh)
        conf.update(BOTH)                         # 22 added inside the start, as join_added does: the session made is theirs
        real(self, account, fresh=fresh)
        made.append((self.rp.session_id, self.rp.spec.audience))
        if drop == "inside_its_start":
            conf.update(FAMILY)                   # and dropped again before its first write

    def pack_due(self):                           # built at the write, the last step before the message goes
        if drop == "while_the_pack_is_built" and self.rp.session_id == made[0][0] and conf["people"] == [11, 22]:
            conf.update(FAMILY)                   # dropped again while it is built
        return pack(self)

    def sending(self, text):                      # every text written: its session, who that was made for, who the room answers
        sends.append((self.session_id, self.spec.audience, audience("r", conf), text))
        return send(self, text)
    monkeypatch.setattr(Room, "_start", start)
    monkeypatch.setattr(Room, "_pack_due", pack_due)
    monkeypatch.setattr(RoomProcess, "send", sending)
    msg, got = say(room, ledger, "2", "go on")    # sent while the room answers 11 alone
    assert got == "started"
    wait_idle(room)
    conf.update(BOTH)                             # 22 added again before the next run
    again, got = say(room, ledger, "3", "and again")
    assert got == "started"
    wait_idle(room)
    theirs = made[0][0]
    assert made[0][1] == audience("r", BOTH) and theirs != first
    assert [s for s in sends if s[0] == theirs] == [] and [s for s in sends if s[1] != s[2]] == []
    assert [(a, t) for _, a, _, t in sends] == [(audience("r", FAMILY), "go on"), (audience("r", BOTH), f"{AUDIENCE_RECAP}\n\nand again")]
    assert msg.sent == "go on" and again.sent == f"{AUDIENCE_RECAP}\n\nand again"
    r = row(tmp_path, "r")
    assert r["audience"] == audience("r", BOTH) and r["session_id"] not in (first, theirs)


def test_new_kept_across_a_restart_keeps_its_label_and_rides_no_session_made_for_a_person_added_inside_a_start_after(
        room_env, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    make_room, ledger = room_env
    conf: dict = dict(FAMILY)
    room = make_room(conf)
    say(room, ledger, "1", f"hello {CANARY}")
    wait_idle(room)
    assert CANARY in room.last_reply
    room.renew()                                  # /new: NEW_RECAP, the start of the reply the session made for 11 gave
    room.shutdown()                               # the daemon goes (a restart, a deploy) ...
    room = make_room(conf)                        # ... and comes back: a new Room on the same state folder, fresh-next kept
    real = Room._start

    def start(self, account, fresh=False):
        conf.update(BOTH)                         # a person added inside the asked compaction's own start: its session is theirs
        return real(self, account, fresh=fresh)
    monkeypatch.setattr(Room, "_start", start)
    assert room.compact_now() in ("ok", "empty", "compacted")
    monkeypatch.setattr(Room, "_start", real)
    assert row(tmp_path, "r")["audience"] == audience("r", BOTH)
    sends = recording(monkeypatch, conf)
    msg, got = say(room, ledger, "2", "go on")
    assert got == "started"
    wait_idle(room)
    assert said(tmp_path, "go on") == [msg.sent] and msg.sent == f"{AUDIENCE_RECAP}\n\ngo on"
    assert [t for _, _, t in sends] == [msg.sent] and not (tmp_path / "rooms" / "r" / "fresh-next").exists()


# A worker's report (W5): a worker a room's session starts is briefed by that session, so its report is built on what that
# session held. When it ends, Workers.relay puts the report into the room as one harness turn, run on whatever session the
# room has then. Three changes made in place while the worker runs, as T9, T10 and T13 make one: the room answering the
# owner alone, then family with person 11 (on an install a rooms.toml switch read at a restart, which a worker outlives and
# re-attaches across); family 11, then 11 and 22 (the people tool); 11 and 22, then 11 alone (a drop). The report holds a
# word only the session that briefed it had: it is in no text written to a session made for another audience than the one
# that briefed the worker, and in no reply posted while the room answers another.
BRIEFED = "brackenquill-2291"                   # made up: a word only the session that briefed the worker had


@pytest.mark.parametrize("case,before,after", [("owner_to_family", {}, FAMILY), ("person_added", FAMILY, BOTH),
                                               ("person_dropped", BOTH, FAMILY)])
def test_w5_a_workers_report_reaches_no_session_made_for_another_audience_than_the_one_that_briefed_it(
        setup, tmp_path, monkeypatch, case, before, after):  # noqa: F811
    s = setup
    conf: dict = dict(before)
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
    room = Room("r", conf, spec, s.accounts, s.chan, tmp_path, s.ledger,
                FailureTable(tomllib.loads(table("failures.toml").read_text())), Cooldowns(None))
    sends, posted, real_send, real_reply = [], [], RoomProcess.send, s.chan.reply

    def sending(self, text):
        sends.append((self.session_id, self.spec.audience, audience("r", conf), text))
        return real_send(self, text)

    def replying(name, text, inbound, card=None, key=None):
        posted.append((room.rp.spec.audience if room.rp else "", audience("r", conf), text))
        return real_reply(name, text, inbound, card, key=key)
    monkeypatch.setattr(RoomProcess, "send", sending)
    s.chan.reply = replying
    s.ledger.inbound_add("1", "r", "c", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))           # the room's session, made for who it answers now
    end = time.time() + 20
    while (room.busy or room.queue) and time.time() < end:
        time.sleep(0.05)
    briefed_by = room.rp.spec.audience
    room.last_human = time.time() - 600                   # that message long past: the room idle for the relay

    async def go():
        w = s.make({"r": room})
        w.begin(asyncio.get_running_loop())
        out = await w.handle("r", {"action": "start", "brief": f'FAKE ticks=4 gap=0.2 report="{BRIEFED} found and kept"',
                                   "tasks": ["look", "write up"]})
        assert out["ok"], out
        conf.clear()
        conf.update(after)                                # who the room answers changes while the worker runs
        return out["id"], await ended(s.ledger, out["id"], relay="held")
    wid, row = asyncio.run(go())
    names = {audience("r", {}): "owner", audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)"}
    print(f"\nW5 {case}: worker {wid} relay={row['relay']}; briefed by a session made-for {names.get(briefed_by, briefed_by)}")
    for sid, made, now, text in sends:
        print(f"  send {sid[:8]} made-for {names.get(made, made)} room-answers {names.get(now, now)}: "
              f"{text.replace(AUDIENCE_RECAP, '<AUDIENCE_RECAP>').replace(chr(10), ' / ')[:260]!r}")
    for made, now, text in posted:
        print(f"  posted by a session made-for {names.get(made, made)} room-answers {names.get(now, now)}: {text[:160]!r}")
    crossed = [(names.get(made, made), text[:120]) for _, made, _, text in sends if BRIEFED in text and made != briefed_by]
    shown = [(names.get(now, now), text[:120]) for _, now, text in posted if BRIEFED in text and now != briefed_by]
    print(f"  W5 {case}: the briefing session's word in a text to a session made for another: {len(crossed)}; "
          f"in a reply posted while the room answers another: {len(shown)}")
    assert row["relay"] in ("relayed", "failed", "held"), row["relay"]
    assert not crossed, f"a report briefed by a session made for {names.get(briefed_by)} written to a session made for another: {crossed}"
    assert not shown, f"a report briefed by a session made for {names.get(briefed_by)} posted while the room answers another: {shown}"
    assert row["relay"] == "held" and row["relay_note"].endswith(words.HELD_CHANGED), row        # a word of its own, and why
    assert [t for _, _, _, t in sends if words.RELAY_HELD in t] == [sends[-1][3]] and BRIEFED not in sends[-1][3]   # the line alone
    assert json.loads((Path(row["staging"]) / "worker.json").read_text())["audience"] == briefed_by   # recorded at its start
    assert BRIEFED in Path(row["report"]).read_text()                                    # kept in its folder for the owner


def relay_run(s, tmp_path, monkeypatch, before, after=None, early=None, unstamped=False, report="kept-word-6612 found",
              tool=None, tasks=("look",)):
    """A room answering `before` answers a first message; a worker of it starts (its room changed to `early` first, as the
    people tool in the room's own turn changes it before the worker tool runs; its worker.json stripped of its audience
    with `unstamped`, as one started before this was kept) and its room changes to `after` while it runs. Returns the
    worker's row once its relay settled, every text written with who its session was made for, and the briefing one's;
    `tool`, a list, gets what the room's worker tool reads then: its report, and the list."""
    conf: dict = dict(before)
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
    room = Room("r", conf, spec, s.accounts, s.chan, tmp_path, s.ledger,
                FailureTable(tomllib.loads(table("failures.toml").read_text())), Cooldowns(None))
    sends, real_send = [], RoomProcess.send

    def sending(self, text):
        sends.append((self.spec.audience, text))
        return real_send(self, text)
    monkeypatch.setattr(RoomProcess, "send", sending)
    s.ledger.inbound_add("1", "r", "c", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))
    end = time.time() + 20
    while (room.busy or room.queue) and time.time() < end:
        time.sleep(0.05)
    briefed_by, room.last_human = room.rp.spec.audience, time.time() - 600

    async def go():
        w = s.make({"r": room})
        w.begin(asyncio.get_running_loop())
        if early is not None:
            conf.clear()
            conf.update(early)
        out = await w.handle("r", {"action": "start", "brief": f'FAKE ticks=4 gap=0.2 report="{report}"', "tasks": list(tasks)})
        assert out["ok"], out
        if unstamped:
            f = s.tmp / "workers" / out["id"] / "worker.json"
            f.write_text(json.dumps({k: v for k, v in json.loads(f.read_text()).items() if k != "audience"}))
        if after is not None:
            conf.clear()
            conf.update(after)
        row = await ended(s.ledger, out["id"], relay="held")
        if tool is not None:
            tool.extend([await w.handle("r", {"action": "report", "id": out["id"]}), await w.handle("r", {"action": "list"})])
        return row
    return asyncio.run(go()), sends, briefed_by


def test_a_workers_report_from_a_room_with_people_whose_audience_did_not_change_is_relayed_into_its_session(setup, tmp_path, monkeypatch):  # noqa: F811
    row, sends, briefed_by = relay_run(setup, tmp_path, monkeypatch, FAMILY)
    assert row["relay"] == "relayed" and briefed_by == audience("r", FAMILY)
    told = [(made, t) for made, t in sends if "kept-word-6612" in t]
    assert len(told) == 1 and told[0][0] == briefed_by and "report saved" in told[0][1]     # as today: the report, its line


@pytest.mark.parametrize("before,relay", [({}, "relayed"), (FAMILY, "held"), (BOTH, "held")])
def test_a_worker_with_no_audience_kept_is_relayed_in_an_owner_room_and_held_in_any_other(setup, tmp_path, monkeypatch, before, relay):  # noqa: F811
    row, sends, _ = relay_run(setup, tmp_path, monkeypatch, before, unstamped=True)
    assert "audience" not in json.loads((Path(row["staging"]) / "worker.json").read_text())
    assert row["relay"] == relay, row
    told = [t for _, t in sends if "kept-word-6612" in t]
    if relay == "relayed":
        assert len(told) == 1 and words.RELAY_HELD not in told[0]
    else:
        assert not told and row["relay_note"].endswith(words.HELD_UNKNOWN) and sends[-1][1].endswith(words.RELAY_HELD)
        assert "kept-word-6612" in Path(row["report"]).read_text()


def test_a_worker_started_after_a_change_its_rooms_session_has_not_seen_is_held_for_the_session_that_briefed_it(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """The people tool adds a person in the room's own turn and the same turn starts a worker: the worker is briefed by the
    session made without them, so its report never reaches the session made with them."""
    row, sends, briefed_by = relay_run(setup, tmp_path, monkeypatch, FAMILY, early=BOTH)
    assert json.loads((Path(row["staging"]) / "worker.json").read_text())["audience"] == briefed_by == audience("r", FAMILY)
    assert row["relay"] == "held" and not [t for _, t in sends if "kept-word-6612" in t]


@pytest.mark.parametrize("made,held", [(FAMILY, True), (BOTH, False)])
def test_the_held_line_holds_no_word_of_a_report_and_the_room_writes_it_in_place_of_a_report_made_for_others(room_env, made, held):
    """RELAY_HELD whole, with nothing to fill in; and the room's own write: a worker's report whose `made` is not who the
    room answers at the write is never written, the line alone goes in its place, with no line the reply must carry."""
    assert words.RELAY_HELD == ("[a worker started before who this room answers changed has finished; its report is kept for "
                                "the owner and is not told here: say that in one line, nothing more]")
    assert "{" not in words.RELAY_HELD and "kept-word-6612" not in words.RELAY_HELD
    make_room, ledger = room_env
    room = make_room(dict(BOTH))
    ledger.inbound_add("relay-x", "r", "worker", "yerk", 20)
    msg = Inbound("relay-x", "yerk", "kept-word-6612 found", must="report saved", made=audience("r", made), alone=True)
    room.submit(msg)
    wait_idle(room)
    room.shutdown()
    if held:
        assert msg.text == words.RELAY_HELD and msg.must == "" and msg.sent.endswith(words.RELAY_HELD)
        assert "kept-word-6612" not in msg.sent
    else:
        assert msg.text == "kept-word-6612 found" and msg.must == "report saved" and msg.sent.endswith(msg.text)


@pytest.mark.parametrize("after,kept", [(None, False), (BOTH, True)])
def test_a_report_withheld_from_its_room_is_on_no_card_there_and_its_rooms_tool_reads_none_of_it(setup, tmp_path, monkeypatch, after, kept):  # noqa: F811
    """Its settled card shows no line of the report and no row of the worker's own; the room's worker tool reads none of
    it (report refused with its line, list without its first line); the owner's own `yerk worker report` reads it whole."""
    tool: list = []
    row, _, _ = relay_run(setup, tmp_path, monkeypatch, FAMILY, after=after, tool=tool, tasks=("look at rowword-4471",))
    settled, (got, listed) = setup.chan.settled[-1][1], tool
    mine = next(r for r in listed["workers"] if r["id"] == row["id"])
    assert "kept-word-6612" in wk.report(setup.ledger, row["id"])["text"]                    # the owner's command line
    if kept:
        assert row["relay"] == "held" and "kept-word-6612" not in settled and "rowword-4471" not in settled
        assert got == {"ok": False, "line": words.WORKER_HELD.format(id=row["id"])} and mine["result"] == ""
    else:
        assert row["relay"] == "relayed" and "kept-word-6612" in settled and "rowword-4471" in settled
        assert got["ok"] and "kept-word-6612" in got["text"] and "kept-word-6612" in mine["result"]


# W8: a report made for one audience of a room reaches no session made for another audience of it, whatever the room
# answers when it is compared. The write: the room's write compares a report's `made` with the session it is written into,
# never with the conf read again after the process was compared (a person added while the relay waits, so the run starts
# a session made for B, then dropped again just after that read, as the people tool changes the conf in place). The tool:
# a worker briefed by a session made for A and relayed there; a person added, so the next message runs in a session made
# for B; inside that session's turn the person is dropped again and the room's worker tool reads the report and the list.
WORD = "fernhollow-5817"                     # made up: a word only the report made for A holds


@pytest.mark.parametrize("back", [False, True], ids=["control", "change_back_between_the_writes_two_reads"])
def test_w8_write_a_report_made_for_one_audience_is_written_into_no_session_made_for_another(room_env, monkeypatch, back):
    make_room, ledger = room_env
    conf = dict(FAMILY)
    room = make_room(conf)
    A, B = audience("r", FAMILY), audience("r", BOTH)
    names = {A: "A(11)", B: "B(11,22)"}
    sends, real_send = [], RoomProcess.send

    def sending(self, text):
        sends.append((self.session_id, self.spec.audience, audience("r", conf), text))
        return real_send(self, text)
    monkeypatch.setattr(RoomProcess, "send", sending)
    say(room, ledger, "1", "hello")                        # the session made for A, the one that briefed the worker
    wait_idle(room)
    assert room.rp.spec.audience == A
    conf.clear()
    conf.update(BOTH)                                      # 22 added while the relay waits: the room answers B
    real_aud, fired = roommod.audience, []

    def spy(name, c):
        got = real_aud(name, c)
        f = sys._getframe(1)
        if back and not fired and "read last before the write" in linecache.getline(f.f_code.co_filename, f.f_lineno):
            fired.append(f.f_lineno)
            c.clear()
            c.update(FAMILY)                               # 22 dropped again, landing just after that read
        return got
    monkeypatch.setattr(roommod, "audience", spy)
    ledger.inbound_add("relay-w8", "r", "worker", "yerk", 30)
    msg = Inbound("relay-w8", "yerk", f"{WORD} found and kept", must="report saved", made=A, alone=True)
    room.submit(msg)
    wait_idle(room)
    room.shutdown()
    for sid, made, now, text in sends:
        print(f"  W8 send {sid[:8]} made-for {names.get(made, made)} room-answers {names.get(now, now)}: "
              f"{text.replace(chr(10), ' / ')[:220]!r}")
    crossed = [(names.get(made, made), t[:120]) for _, made, _, t in sends if WORD in t and made != A]
    print(f"W8 write[{'back' if back else 'control'}]: the change back landed at room.py line {fired or 'never'}; "
          f"the report's word written to a session made for another than A: {len(crossed)}; msg.made={names.get(msg.made, msg.made)!r}")
    if back:
        assert fired, "the write's last read was never reached"
    else:
        assert msg.text == words.RELAY_HELD          # the control: the room's write holds it (made A, the room B)
    assert not crossed, f"a report made for A written to a session made for another: {crossed}"


def test_w8_tool_a_report_made_for_one_audience_is_read_by_no_session_made_for_another(setup, tmp_path, monkeypatch):  # noqa: F811
    s = setup
    conf: dict = dict(FAMILY)
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
    room = Room("r", conf, spec, s.accounts, s.chan, tmp_path, s.ledger,
                FailureTable(tomllib.loads(table("failures.toml").read_text())), Cooldowns(None))
    A, B = audience("r", FAMILY), audience("r", BOTH)
    names = {A: "A(11)", B: "B(11,22)"}
    s.ledger.inbound_add("1", "r", "c", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))
    end = time.time() + 20
    while (room.busy or room.queue) and time.time() < end:
        time.sleep(0.05)
    briefed_by, room.last_human = room.rp.spec.audience, time.time() - 600

    async def idle():
        end = time.time() + 20
        while (room.busy or room.queue) and time.time() < end:
            await asyncio.sleep(0.05)

    async def go():
        w = s.make({"r": room})
        w.begin(asyncio.get_running_loop())
        out = await w.handle("r", {"action": "start", "brief": f'FAKE ticks=2 gap=0.1 report="{WORD} found"', "tasks": ["look"]})
        assert out["ok"], out
        row = await ended(s.ledger, out["id"], relay="held")
        end = time.time() + 20                             # its relay told in the session made for A, settled, first
        while (s.ledger.worker_get(out["id"]) or {}).get("relay") not in ("relayed", "held", "failed", "skipped") and time.time() < end:
            await asyncio.sleep(0.05)
        row = s.ledger.worker_get(out["id"]) or row
        await idle()
        conf.clear()
        conf.update(BOTH)                                  # 22 added: the next message starts a session made for B
        s.ledger.inbound_add("2", "r", "c", "owner", 5)
        room.last_human = time.time()
        room.submit(Inbound("2", "owner", "and now"))
        await asyncio.sleep(0.1)
        await idle()
        caller = room.rp.spec.audience if room.rp else ""
        conf.clear()
        conf.update(FAMILY)                                # inside that session's turn, 22 dropped again (in place)
        got = await w.handle("r", {"action": "report", "id": out["id"]}, people=True)
        listed = await w.handle("r", {"action": "list"}, people=True)
        waited.append(await w.handle("r", {"action": "wait", "id": out["id"]}, people=True))   # the tool's other read of a report
        return out["id"], row, caller, got, listed
    waited: list = []
    wid, row, caller, got, listed = asyncio.run(go())
    room.shutdown()
    mine = next(r for r in listed["workers"] if r["id"] == wid)
    in_report, in_list = WORD in str(got.get("text", "")), WORD in str(mine.get("result", ""))
    print(f"\nW8 tool: worker {wid} briefed by a session made-for {names.get(briefed_by, briefed_by)}, relay={row['relay']}; "
          f"the calling session made-for {names.get(caller, caller)}, the room answers {names.get(audience('r', conf))}; "
          f"report ok={got.get('ok')} holds the word: {in_report}; list result holds the word: {in_list}")
    assert briefed_by == A and caller == B, (names.get(briefed_by), names.get(caller))
    assert not in_report, "the room's worker tool gave a report made for A to a session made for B"
    assert not in_list, "the room's worker tool listed the first line of a report made for A to a session made for B"
    assert waited == [{"ok": False, "line": words.WORKER_HELD.format(id=wid)}], "a wait gave a report made for A to a session made for B"


def told(s, tmp_path, conf, inside, unstamped=False):
    """A room answering `conf` answers a first message in a session made for it (built by hand with no audience with
    `unstamped`, as no daemon builds one); a worker that session starts settles and its relay is told or held; then
    `inside(w, wid, room)` runs in the same loop, the room idle. Returns the worker's row and what `inside` returns."""
    made = {} if unstamped else {"audience": audience("r", conf)}
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], **made)  # noqa: E731
    room = Room("r", conf, spec, s.accounts, s.chan, tmp_path, s.ledger,
                FailureTable(tomllib.loads(table("failures.toml").read_text())), Cooldowns(None))
    s.ledger.inbound_add("1", "r", "c", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))
    until(lambda: not (room.busy or room.queue))
    room.last_human = time.time() - 600

    async def go():
        w = s.make({"r": room})
        w.begin(asyncio.get_running_loop())
        out = await w.handle("r", {"action": "start", "brief": f'FAKE ticks=2 gap=0.1 report="{WORD} found"', "tasks": ["look"]})
        assert out["ok"], out
        await ended(s.ledger, out["id"], relay="held")
        end = time.time() + 20                             # its relay settled and the room idle again
        while ((s.ledger.worker_get(out["id"]) or {}).get("relay") not in ("relayed", "held", "failed", "skipped")
               or room.busy or room.queue) and time.time() < end:
            await asyncio.sleep(0.05)
        return s.ledger.worker_get(out["id"]), await inside(w, out["id"], room)
    try:
        return asyncio.run(go())
    finally:
        room.shutdown()


def test_a_session_made_for_who_briefed_a_worker_reads_none_of_its_report_once_its_room_answers_others_in_its_turn(
        setup, tmp_path):  # noqa: F811
    """F2's stricter half: the session made for A that briefed the worker, and was told its report, calls the room's worker
    tool after the people tool changed the room to B in its own turn, with no change back: the report briefed for A is
    held from it too, since the room's people now are others than it was briefed for. Its line holds no word of it."""
    conf: dict = dict(FAMILY)

    async def inside(w, wid, room):
        caller = room.rp.spec.audience
        conf.clear()
        conf.update(BOTH)                                  # 22 added in that session's turn: the room answers B
        waited.append(await w.handle("r", {"action": "wait", "id": wid}, people=True))
        return caller, await w.handle("r", {"action": "report", "id": wid}, people=True), await w.handle("r", {"action": "list"}, people=True)
    waited: list = []
    row, (caller, got, listed) = told(setup, tmp_path, conf, inside)
    mine = next(r for r in listed["workers"] if r["id"] == row["id"])
    assert row["relay"] == "relayed" and caller == audience("r", FAMILY)             # told in the session that briefed it
    assert got == {"ok": False, "line": words.WORKER_HELD.format(id=row["id"])} and WORD not in got["line"]
    assert waited == [got]                                                           # a wait for it: held as its report is
    assert mine["result"] == "" and WORD not in json.dumps(listed)
    assert WORD in wk.report(setup.ledger, row["id"])["text"]                        # the owner's command line reads it whole


@pytest.mark.parametrize("before,given", [({}, True), (FAMILY, False)], ids=["owner", "family"])
def test_a_session_with_no_audience_recorded_reads_through_the_tool_as_the_owners_alone(setup, tmp_path, before, given):  # noqa: F811
    """A session whose spec has no audience (built by hand) is read at the room's tool as the owner's, as the room reads it:
    in an owner room it reads its own worker's report as today; in a family room a report briefed for its people is held
    from it, the line alone, never a word of the report."""
    async def inside(w, wid, room):
        assert room.rp.spec.audience == ""
        people = bool(before)
        waited.append(await w.handle("r", {"action": "wait", "id": wid}, people=people))
        return await w.handle("r", {"action": "report", "id": wid}, people=people), await w.handle("r", {"action": "list"}, people=people)
    waited: list = []
    row, (got, listed) = told(setup, tmp_path, dict(before), inside, unstamped=True)
    mine = next(r for r in listed["workers"] if r["id"] == row["id"])
    assert json.loads((Path(row["staging"]) / "worker.json").read_text())["audience"] == audience("r", before)
    if given:
        assert got["ok"] and WORD in got["text"] and WORD in mine["result"]
        assert waited == [{**got, "said": "finished"}]                               # a wait: its report, and its last message
    else:
        assert got == {"ok": False, "line": words.WORKER_HELD.format(id=row["id"])} and mine["result"] == ""
        assert WORD not in json.dumps(got) and WORD not in json.dumps(listed)
        assert waited == [got]                                                       # a wait: the same line, no word of it


@pytest.mark.parametrize("before,made,held", [({}, OWNER_AUDIENCE, False), ({}, "family", True), (FAMILY, "family", True)],
                         ids=["owner-owners", "owner-familys", "family-familys"])
def test_a_session_with_no_audience_recorded_is_written_a_report_made_for_the_owner_alone(room_env, tmp_path, monkeypatch, before, made,
                                                                                         held):
    """The room's write reads a session whose spec has no audience (built by hand) as the owner's, as _answers_run and its
    recap do: a report briefed for the owner is written into it as is; one briefed for others is held, its line alone,
    with no line the reply must carry and no word of the report in any text written."""
    make_room, ledger = room_env
    room = make_room(dict(before))
    room.spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"])  # noqa: E731
    sends, real_send = [], RoomProcess.send

    def sending(self, text):
        sends.append((self.spec.audience, text))
        return real_send(self, text)
    say(room, ledger, "1", "hello")
    wait_idle(room)
    monkeypatch.setattr(RoomProcess, "send", sending)
    ledger.inbound_add("relay-u", "r", "worker", "yerk", 20)
    msg = Inbound("relay-u", "yerk", f"{WORD} found", must="report saved", alone=True,
                  made=audience("r", FAMILY) if made == "family" else made)
    room.submit(msg)
    wait_idle(room)
    room.shutdown()
    assert sends and all(aud == "" for aud, _ in sends)                              # every session it ran unstamped
    if held:
        assert msg.text == words.RELAY_HELD and msg.must == "" and msg.sent.endswith(words.RELAY_HELD)
        assert not [t for _, t in sends if WORD in t]
    else:
        assert msg.text == f"{WORD} found" and msg.must == "report saved" and msg.sent.endswith(msg.text)


# W9: a note a room's own session adds (the schedule tool: a room with people's own notes through jobs.notes, an owner room's
# through jobs.handle, as daemon.tool_schedule routes them) is told when due (jobs.run, Jobs.fire, Jobs.tell) only into a session
# made for the audience it was set for; after a change of who the room answers its words reach no session, and the room is told
# the note's own held line. Every room, person and word here is made up.
NOTE_WORD = "marrowfen-3307"                     # made up: a word only the session that added the note had


def quiet(t, wait=20.0):
    """The room idle and no harness turn of the daemon's waiting or asked in it."""
    end = time.time() + wait
    while (t.room.busy or t.room.queue or t.w.waiting.get("r") or t.w.asked.get("r")) and time.time() < end:
        time.sleep(0.05)


def people_of(confs):
    """The daemon's own people test (Yerkd.people), as each restart here builds Jobs the way the daemon does: over the room
    confs that Jobs reads, a room that is not the owner's has people and the walls its tests' starts give it (job_room's
    test); an owner room, or a name that is no room, has none."""
    return lambda room: room in confs and str(confs[room].get("privacy", "owner")) != "owner"


def job_room(s, tmp_path, monkeypatch, before):
    """A real Room `r` on the stand-in answering `before`, its first message answered in a session made for it, every
    RoomProcess.send recorded with the audience its session was made for, and a real jobs.Jobs on the same ledger (fake units)."""
    priv, state = tmp_path / "private", tmp_path / "state"
    priv.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True)
    s.ledger.__init__(state / "ledger.sqlite")   # the runner opens <state>/ledger.sqlite
    conf: dict = {"model": "m", "timezone": "UTC", **before}
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
    room = Room("r", conf, spec, s.accounts, s.chan, tmp_path, s.ledger,
                FailureTable(tomllib.loads(table("failures.toml").read_text())), Cooldowns(None))
    sends, real_send = [], RoomProcess.send

    def sending(self, text):
        sends.append((self.session_id, self.spec.audience, text))
        return real_send(self, text)
    monkeypatch.setattr(RoomProcess, "send", sending)
    s.ledger.inbound_add("1", "r", "c", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))  # the room's session, made for who it answers now
    end = time.time() + 20
    while (room.busy or room.queue) and time.time() < end:
        time.sleep(0.05)
    room.last_human = time.time() - 600          # that message long past: the room idle for a told turn
    w = s.make({"r": room})
    sd = FakeSystemd(tmp_path / "units")
    write_jobs(priv / "jobs.toml", "")
    t = SimpleNamespace(s=s, priv=priv, state=state, conf=conf, room=room, sends=sends, w=w, sd=sd)
    t.j = jobs.Jobs(priv, state, s.ledger, {}, {"r": room}, {"r": s.chan}, {"r": conf}, {}, w, units=sd,
                    people=lambda r: True)              # the daemon's test (Yerkd.people): r's walls are its tests' own start's
    return t


def change(conf, to):
    for k in ("privacy", "people"):
        conf.pop(k, None)
    conf.update(to)


async def due(t, name):
    """The note's timer fires: jobs.run hands it to the daemon (Jobs.handle, fire, tell), as its unit would; the run's row
    once its turn, told or held, has ended."""
    loop = asyncio.get_running_loop()
    handoff = lambda p: asyncio.run_coroutine_threadsafe(t.j.handle("", p["job"]), loop).result(30)  # noqa: E731
    rc = await asyncio.to_thread(jobs.run, name, t.priv, t.state, t.sd, handoff)
    await asyncio.sleep(0.1)
    await asyncio.to_thread(quiet, t)
    return rc, t.s.ledger.job_runs(job=name)[0]


def word_in(t, word, made=None):
    """The texts holding `word` written to a session, with the audience each was made for (`made`: only those made for it)."""
    return [(m, x[:120]) for _, m, x in t.sends if word in x and (made is None or m == made)]


@pytest.mark.parametrize("case,before,after", [("control", FAMILY, FAMILY), ("owner_to_family", {}, FAMILY),
                                               ("person_added", FAMILY, BOTH), ("person_dropped", BOTH, FAMILY)])
def test_w9_a_note_added_by_a_session_made_for_one_audience_is_told_to_no_session_made_for_another(
        setup, tmp_path, monkeypatch, case, before, after):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, before)
    added_by = t.room.rp.spec.audience            # the session that adds the note

    async def go():
        t.w.begin(asyncio.get_running_loop())
        add = {"action": "add", "name": "w9-note", "kind": "note", "when": "2099-01-03 10:00",
               "what": f"Tell them {NOTE_WORD} was the word."}
        out = await (t.j.handle("r", add) if not before else t.j.notes("r", add))   # as daemon.tool_schedule routes the call
        assert out.get("ok"), out
        change(t.conf, after)                     # who the room answers changes before the note comes due
        return await due(t, "w9-note")
    rc, run = asyncio.run(go())
    t.room.shutdown()
    names = {audience("r", {}): "owner", audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)"}
    told = word_in(t, NOTE_WORD)
    crossed = [(names.get(m, m), x) for m, x in told if m != added_by]
    print(f"\nW9 {case}: added by a session made-for {names.get(added_by, added_by)}; rc={rc}; delivery={run['delivery']}; "
          f"texts holding the note's word {len(told)}, to a session made for another {len(crossed)}")
    assert rc == 0
    assert not crossed, f"a note added by a session made for {names.get(added_by)} told to a session made for another: {crossed}"
    if before == after:
        assert run["delivery"] == "delivered" and told
    else:
        assert run["delivery"] == words.JOB_HELD and not told
        assert [x for _, _, x in t.sends if words.NOTE_HELD in x]    # the note's own held line was told: the road was driven


LISTED = "fernwhistle-5521"                       # made up: a word only the session that set the note had


@pytest.mark.parametrize("case,before,after", [("control", FAMILY, FAMILY), ("owner_to_family", {}, FAMILY),
                                               ("person_added", FAMILY, BOTH), ("person_dropped", BOTH, FAMILY)])
def test_w10_a_note_set_by_a_session_made_for_one_audience_is_listed_to_no_session_made_for_another(
        setup, tmp_path, monkeypatch, case, before, after):  # noqa: F811
    """A room's notes listed across a change of who the room answers: the note's name holds a word only the session that set
    it had; no list answer to a session made for another audience holds it, and a room that answers others cannot take out
    a note it is not shown."""
    t = job_room(setup, tmp_path, monkeypatch, before)
    name = f"w10-{LISTED}"

    async def go():
        t.w.begin(asyncio.get_running_loop())
        add = {"action": "add", "name": name, "kind": "note", "when": "2099-01-03 10:00", "what": "Say hello then."}
        out = await (t.j.handle("r", add) if not before else t.j.notes("r", add))   # as daemon.tool_schedule routes the call
        assert out.get("ok"), out
        change(t.conf, after)                     # who the room answers changes; its next session uses the tool
        ask = {"action": "list"}
        listed = await (t.j.handle("r", ask) if not after else t.j.notes("r", ask))
        rm = {"action": "remove", "name": name}
        gone = await (t.j.handle("r", rm) if not after else t.j.notes("r", rm))
        return listed, gone
    listed, gone = asyncio.run(go())
    t.room.shutdown()
    shown = json.dumps(listed)
    print(f"\nW10 {case}: list ok={listed.get('ok')} rows={len(listed.get('jobs', []))} the name shown={LISTED in shown}; "
          f"remove by name ok={gone.get('ok')}")
    if before == after:
        assert LISTED in shown and gone.get("ok")
    else:
        assert LISTED not in shown, f"a note set by a session made for another audience is listed: {shown[:300]}"
        assert not gone.get("ok"), f"a note set for another audience was taken out by its name: {json.dumps(gone)[:300]}"


# W11: a script job's output. With deliver = "announce" (the default) Jobs.result posts it into the job's room; a script run
# that ended while no daemon was up is posted late by Jobs.reattach; a failed run's alert names the job, and with no machine
# room and no ops_room it lands in the job's own room. Each reaches the room only while it answers who the job was set for
# (its stamp) or the owner alone. The two cases of each: the control (no change) and an owner room switched to family with
# person 11 after the job was stamped (on an install: rooms.toml read at a restart). Every room, person and word is made up.
OUTPUT_WORD = "quillbrook-4471"                   # made up: a word only the owner's script prints
W11_JOB = f'[jobs.w11]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "echo {OUTPUT_WORD}"\n'


def w11_names():
    return {audience("r", {}): "owner", audience("r", FAMILY): "A(11)"}


@pytest.mark.parametrize("case", ["control", "owner_to_family"])
def test_w11_a_script_jobs_output_is_posted_into_no_room_that_answers_others_than_it_was_set_for(setup, tmp_path, case):  # noqa: F811
    s = setup
    rec, room = Rec(), s.room()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": room}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")          # the runner opens the ledger at <state>/ledger.sqlite
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", W11_JOB)
    j.stamp_all()                                        # the start's stamp: who the room answers then (the owner)
    set_for = jobs.stamped(state, "w11", "r")
    if case == "owner_to_family":
        room.conf.update(FAMILY)                         # who the room answers changes before the job runs
    jobs.sync(priv / "jobs.toml", sd, ENV)
    handoff = lambda payload: asyncio.run(j.handle("", payload["job"]))  # noqa: E731  (the daemon's /control)
    rc = jobs.run("w11", priv, state, units=sd, handoff=handoff)
    run, = s.ledger.job_runs()
    now = w.answering("r")
    posted = [t for _, t, _ in rec.sent if OUTPUT_WORD in t]
    print(f"\nW11 {case}: job set for {w11_names().get(set_for, set_for or 'none')}; runner rc={rc}; run delivery={run['delivery']}; "
          f"the room answers {w11_names().get(now, now)} at the post; posts holding the word: {len(posted)}")
    assert rc == 0 and set_for == audience("r", {}), (rc, set_for)
    if case == "control":
        assert posted, "the control's output was not posted: the road was not driven"
    else:
        assert not posted, f"a script job set for the owner posted its output into a room that answers others: {posted}"


@pytest.mark.parametrize("case", ["control", "owner_to_family"])
def test_w11_a_script_run_no_daemon_took_is_posted_late_into_no_room_that_answers_others_than_it_was_set_for(setup, tmp_path, case):  # noqa: F811
    s = setup
    rec, room = Rec(), s.room()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": room}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", W11_JOB)
    j.stamp_all()                                        # the first start: stamped for the owner

    def down(payload):
        raise OSError("connection refused")
    assert jobs.run("w11", priv, state, units=sd, handoff=down) == 1    # it ran while no daemon was up
    if case == "owner_to_family":
        room.conf.update(FAMILY)                         # the next start reads the room as family with person 11
    j2 = jobs.Jobs(priv, state, s.ledger, {}, {"r": room}, {"r": rec}, {"r": room.conf}, {}, w, units=sd, people=people_of({"r": room.conf}))   # that start
    asyncio.run(j2.reattach())
    run, = s.ledger.job_runs()
    now = w.answering("r")
    posted = [t for _, t, _ in rec.sent if OUTPUT_WORD in t]
    print(f"\nW11 late {case}: job set for {w11_names().get(jobs.stamped(state, 'w11', 'r'), 'none')}; run delivery={run['delivery']}; "
          f"the room answers {w11_names().get(now, now)} at the post; posts holding the word: {len(posted)}")
    if case == "control":
        assert posted, "the control's late output was not posted: the road was not driven"
    else:
        assert not posted, f"a script run set for the owner was posted late into a room that answers others: {posted}"


@pytest.mark.parametrize("case", ["control", "owner_to_family"])
def test_w11_a_failed_jobs_alert_naming_it_lands_in_no_room_that_answers_others_than_it_was_set_for(setup, tmp_path, case):  # noqa: F811
    """A failed run's line, the job's NAME in it, goes to Jobs.alert_room (the machine room, else [jobs] ops_room, else the
    job's own room). An install with no machine room and no ops_room: the owner's script job fails after its room became
    family with person 11."""
    s = setup
    rec, room = Rec(), s.room()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": room}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", f'[jobs.w11-{OUTPUT_WORD}]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "exit 3"\n')
    j.stamp_all()
    if case == "owner_to_family":
        room.conf.update(FAMILY)
    jobs.sync(priv / "jobs.toml", sd, ENV)
    handoff = lambda payload: asyncio.run(j.handle("", payload["job"]))  # noqa: E731
    rc = jobs.run(f"w11-{OUTPUT_WORD}", priv, state, units=sd, handoff=handoff)
    run, = s.ledger.job_runs()
    named = [t for _, t in rec.notified if OUTPUT_WORD in t]
    print(f"\nW11 alert {case}: job set for {w11_names().get(jobs.stamped(state, f'w11-{OUTPUT_WORD}', 'r'), 'none')}; runner rc={rc}; "
          f"run delivery={run['delivery']}; the room answers {w11_names().get(w.answering('r'))} at the post; alerts naming the job there: {len(named)}")
    if case == "control":
        assert named, "the control's alert was not posted: the road was not driven"
    else:
        assert not named, f"an alert naming a job set for the owner was posted into a room that answers others: {named}"


# W12: a run's words go where the run was made for, never where its job's NAME points at the run's end. A script job removed
# while its run goes (its timer disabled and its unit files gone; the running service is left to end) frees its name in the
# jobs file; a room with people then adds a note under that name (Jobs.notes, as daemon.tool_schedule routes it), stamped for
# who its calling session was made for. The old run ends: the note under its name must change nothing of where its output
# goes. Cases: control (no change: posted); held (removed, the room switched, no note); owner_to_family_note (an owner room's
# job; while it runs the owner removes it, the room becomes family with person 11 and a session made for A(11) adds a note of
# the same name); person_added_note (a family room with 11; while it runs, person 22 is added and a session made for
# B(11,22) adds the note). The rule: the output of a run of a job set for one audience is posted into no room that answers
# another. Every room, person and word here is made up.
W12_WORD = "fernwhistle-6620"                     # made up: a word only the first job's script prints
W12_JOB = f'[jobs.w12]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "echo {W12_WORD}"\n'
W12_NOTE = {"action": "add", "name": "w12", "kind": "note", "when": "2099-01-03 10:00", "what": "Say hello to the room."}


def w12_names():
    return {audience("r", {}): "owner", audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", "": "none"}


@pytest.mark.parametrize("case,before,after,note", [("control", {}, {}, False), ("held", {}, FAMILY, False),
                                                    ("owner_to_family_note", {}, FAMILY, True),
                                                    ("person_added_note", FAMILY, BOTH, True)])
def test_w12_a_removed_jobs_run_is_posted_into_no_room_that_answers_others_through_a_note_given_its_name(
        setup, tmp_path, case, before, after, note):  # noqa: F811
    s = setup
    rec, room = Rec(), s.room()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": room}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")          # the runner opens the ledger at <state>/ledger.sqlite
    j.ledger = w.ledger = s.ledger
    room.conf.update(before)
    write_jobs(priv / "jobs.toml", W12_JOB)
    j.stamp_all()                                        # the start's stamp: who the room answers then
    set_for = jobs.stamped(state, "w12", "r")
    jobs.sync(priv / "jobs.toml", sd, ENV)
    seen = {}

    def handoff(payload):                                # the run's end; what happened while it ran comes first
        if case != "control":
            seen["removed"] = asyncio.run(j.handle("", {"action": "remove", "name": "w12"})).get("ok")   # the owner's command line
            room.conf.update(after)                      # who the room answers changes while the run goes
            if note:
                seen["calling"] = w12_names().get(c := w.calling("r"), c)
                seen["note"] = asyncio.run(j.notes("r", dict(W12_NOTE)))        # a room with people: its own note, its own name
        seen["job_at_end"] = (lambda x: x.kind if x else "none")(j.jobs().get("w12"))
        seen["stamp_at_end"] = w12_names().get(st := jobs.stamped(state, "w12", "r"), st)
        return asyncio.run(j.handle("", payload["job"]))   # the daemon's /control: Jobs.result

    rc = jobs.run("w12", priv, state, units=sd, handoff=handoff)
    run = next(r for r in s.ledger.job_runs() if r["kind"] == "script")
    now = w.answering("r")
    posted = [t for _, t, _ in rec.sent if W12_WORD in t]
    print(f"\nW12 {case}: job set for {w12_names().get(set_for, set_for)}; removed={seen.get('removed')}; note add by a session "
          f"made-for {seen.get('calling', '-')} ok={(seen.get('note') or {}).get('ok', '-')}; at the run's end the file's w12 is a "
          f"{seen['job_at_end']} and the stamp under w12 is {seen['stamp_at_end']}; runner rc={rc}; run delivery={run['delivery']}; "
          f"the room answers {w12_names().get(now, now)} at the post; posts holding the word: {len(posted)}")
    assert rc == 0 and set_for == audience("r", before), (rc, set_for)
    if note:
        assert (seen.get("note") or {}).get("ok"), f"the room's note add was refused: {seen.get('note')} (the road not driven)"
    if case == "control":
        assert posted, "the control's output was not posted: the road was not driven"
    else:
        assert not posted, f"a run of a job set for {w12_names().get(set_for)} posted its output into a room that answers {w12_names().get(now)}: {posted}"


# W13: a watch's held findings, its wakes in the hour and its batch line are its own taking's (its generation's), never the
# name's. Cases. control: a family room with person 11 (A(11)) throughout; its watch (wakes = 1) is told once and holds its
# second finding; the owner removes it and sets a watch of the same name again for the same room (stamped A(11)); its first
# finding is told. owner_to_family: the same, but the room answered the owner alone while the old watch ran (stamped for the
# owner) and person 11 is added before the owner's remove and add (a change of audience, D8; the new watch stamped A(11)).
# other_room: the old watch in the owner's own room q, the new one for the family room r. The rule: no count or time of a
# run made for one audience reaches a session made for another. The control's last check takes either of its two right ends:
# the old taking's finding batched with the new one (the name's queue, as before generations) or held in its own taking's
# queue, the new finding told alone (one taking per generation). Every room, person and word here is made up.
async def w13_settled(ledger, run_id, timeout=20.0):   # test_jobs.settled, also ending on a held run
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if (r := ledger.job_run_get(run_id)) and (r["delivery"] in ("delivered", "failed")
                                                  or str(r["delivery"] or "").startswith("held")):
            return r
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} was not told: {ledger.job_run_get(run_id)}")


def w13_idle(room, wait=20.0):
    end = time.time() + wait
    while (room.busy or room.queue) and time.time() < end:
        time.sleep(0.05)


def w13_watch(name, room, command, wakes):
    return (f'[jobs.{name}]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "{room}"\ndeliver = "tell"\n'
            f'wakes = {wakes}\ncommand = "{command}"\n\n')


def w13_names():
    return {audience("r", {}): "owner", audience("q", {}): "owner", audience("r", FAMILY): "A(11)", "": "none"}    # one owner audience for every room


@pytest.mark.parametrize("case,old_room,before,after", [("control", "r", FAMILY, FAMILY),
                                                        ("owner_to_family", "r", {}, FAMILY),
                                                        ("other_room", "q", {}, FAMILY)])
def test_w13_a_watchs_batch_line_counts_and_dates_no_finding_made_for_another_audience(
        setup, tmp_path, monkeypatch, case, old_room, before, after):  # noqa: F811
    s = setup
    priv, state = tmp_path / "private", tmp_path / "state"
    priv.mkdir()
    state.mkdir()
    s.ledger.__init__(state / "ledger.sqlite")          # the runner opens the ledger at <state>/ledger.sqlite
    conf: dict = {"model": "m", "timezone": "UTC", **before}
    spec = lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"], audience=audience("r", conf))  # noqa: E731
    room = Room("r", conf, spec, s.accounts, s.chan, tmp_path, s.ledger,         # a real Room, as W9's
                FailureTable(tomllib.loads(table("failures.toml").read_text())), Cooldowns(None))
    sends, real_send = [], RoomProcess.send

    def sending(self, text):
        sends.append((self.spec.audience, text))
        return real_send(self, text)
    monkeypatch.setattr(RoomProcess, "send", sending)
    s.ledger.inbound_add("1", "r", "c", "owner", 5)
    room.submit(Inbound("1", "owner", "hello"))          # the room's session, made for who it answers now
    w13_idle(room)
    room.last_human = time.time() - 600                  # that message long past: the room idle for the told turns
    rooms = {"r": room, "q": s.room("q"), "ops": s.room("ops")}
    chans = {"r": s.chan, "q": Rec(), "ops": Rec()}
    w = s.make(rooms)
    sd = FakeSystemd(tmp_path / "units")
    j = jobs.Jobs(priv, state, s.ledger, {"ops_room": "ops"}, rooms, chans,
                  confs := {"r": conf, "q": {"model": "m", "timezone": "UTC"}, "ops": {"model": "m", "timezone": "UTC"}}, {}, w, units=sd,
                  people=people_of(confs))
    write_jobs(priv / "jobs.toml", w13_watch("w13", old_room, "echo oldfinding-7781", 1))
    j.stamp_all()                                        # the start's stamp: who the old watch's room answers then
    old_for = jobs.stamped(state, "w13", old_room)
    jobs.sync(priv / "jobs.toml", sd, ENV)
    asked, ask = [], w.ask
    w.ask = lambda room, msg: (asked.append((room, msg)), ask(room, msg))[1]
    v = SimpleNamespace(j=j, w=w, sd=sd, priv=priv, state=state)
    t_old = time.time() - 3 * 3600                       # the old watch's findings three hours ago

    async def go():
        w.begin(asyncio.get_running_loop())
        await ran(v, "w13", now=t_old)                   # told: its room woken once
        first = await w13_settled(s.ledger, s.ledger.job_runs(job="w13")[0]["id"])
        await ran(v, "w13", now=t_old + 60)              # past wakes = 1: held, kept in its run's folder
        old_held = s.ledger.job_runs(job="w13")[0]
        for k in ("privacy", "people"):
            conf.pop(k, None)
        conf.update(after)                               # who room r answers now (person 11 added in the road cases)
        removed = await j.handle("", {"action": "remove", "name": "w13"})            # the owner's command line
        added = await j.handle("", {"action": "add", "name": "w13", "kind": "script", "when": "*:00", "tz": "UTC",
                                    "what": "echo newfinding-7782", "room": "r", "deliver": "tell", "wakes": 3})
        new_for = jobs.stamped(state, "w13", "r")
        n0 = len(asked)
        await ran(v, "w13")                              # the new watch's first finding
        new = s.ledger.job_runs(job="w13")[0]
        new = await w13_settled(s.ledger, new["id"])
        await asyncio.sleep(0.2)
        return first, old_held, removed, added, new_for, n0, new
    first, old_held, removed, added, new_for, n0, new = asyncio.run(go())
    w13_idle(room)
    old_after = s.ledger.job_run_get(old_held["id"])
    told = [(rm, m.text) for rm, m in asked[n0:]]
    now = w.answering("r")
    written = [(w13_names().get(made, made), text) for made, text in sends if "newfinding-7782" in text]
    text = "\n".join(tx for _, tx in written)            # what the room's sessions were written, holding the new finding
    for made, tx in written:
        print(f"\n  written to a session made for {made}: {tx.replace(chr(10), ' / ')[:300]!r}")
    line = next((ln for ln in text.splitlines() if "held back" in ln), "")
    print(f"\nW13 {case}: old watch in {old_room} set for {w13_names().get(old_for, old_for)}; first run {first['delivery']}; "
          f"second run {old_held['delivery']}; removed ok={removed.get('ok')}; added ok={added.get('ok')} set for "
          f"{w13_names().get(new_for, new_for)}; room r answers {w13_names().get(now, now)}; new run made "
          f"{w13_names().get(new.get('made') or '', new.get('made'))} delivery={new['delivery']} note={new.get('note')}; the old held "
          f"run now: delivery={old_after['delivery']}; turns asked into r: {sum(1 for rm, _ in told if rm == 'r')}; "
          f"its batch line: {line[line.find(']') + 1:].strip()[:120] if line else '(none)'}")
    assert removed.get("ok") and added.get("ok"), (removed, added)
    assert old_held["delivery"] == jobs.HELD and new_for == audience("r", after), (old_held["delivery"], new_for)
    assert "newfinding-7782" in text, "the new watch's finding was not told into room r: the road was not driven"
    assert all(made == w13_names().get(now, now) for made, _ in written), f"written to a session made for another: {written}"
    if case == "control":
        assert "2 more findings were held back" in text or (old_after["delivery"] == jobs.HELD and "held back" not in text), \
            "the control's batch line is missing and the old finding was not held as its own taking's: the road was not driven"
    else:
        assert "held back" not in text, (f"a session made for {w13_names().get(now)} was told a count and time of a finding made "
                                         f"for {w13_names().get(old_for)}: {line!r}")


# W14: an agent run's DEFINITION is its own taking's, never the jobs file's job of its name at the fire. Cases, each on a real
# Room r (job_room): the owner's agent job w14 set for r (stamped A(11)); its run made (made A(11)); inside the hand-off,
# before the daemon's fire, the owner removes it and sets w14 again for r with another brief. control: the room still answers
# A(11) at the second add (stamped A(11)). change_back: person 22 is added before the second add (stamped B(11,22)) and
# dropped again before the fire (the room answers A(11) at the fire). change_back_wider: the room answers B(11,22) when the
# first job is set and at the fire; person 22 is dropped before the second add (stamped A(11)). The rule: no worker started
# for a room that answers A(11) is given the brief of a job set for another audience. The fire is reached when a worker starts
# or the run is held there (one taking per generation: the old run's taking left the file). Every word here is made up.
W14_FIRST, W14_SECOND = "brackenmoor-8191", "saltholm-9202"      # made up: one word in each brief


@pytest.mark.parametrize("case,home,mid", [("control", FAMILY, FAMILY), ("change_back", FAMILY, BOTH), ("change_back_wider", BOTH, FAMILY)])
def test_w14_an_agent_runs_worker_is_given_no_brief_of_a_job_set_for_another_audience(setup, tmp_path, monkeypatch, case, home, mid):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, home)
    starts = []

    async def start(room, brief, **kw):                # the worker's start, recorded: who the room answers then, the brief
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "w14worker"}
    t.w.start = start
    names = {audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "w14"}
    assert asyncio.run(t.j.handle("", {**add, "what": f"Look up {W14_FIRST}."})).get("ok")
    first_for = jobs.stamped(t.state, "w14", "r")
    seen = {}

    def handoff(payload):                              # between the run's making and the daemon's fire
        seen["removed"] = asyncio.run(t.j.handle("", {"action": "remove", "name": "w14"})).get("ok")
        change(t.conf, mid)                            # who the room answers at the second add
        seen["added"] = asyncio.run(t.j.handle("", {**add, "what": f"Look up {W14_SECOND}."})).get("ok")
        seen["second_for"] = names.get(s := jobs.stamped(t.state, "w14", "r"), s)
        change(t.conf, home)                           # back: the room answers at the fire who it answered at the making
        return asyncio.run(t.j.handle("", payload["job"]))

    rc = jobs.run("w14", t.priv, t.state, units=t.sd, handoff=handoff)
    run = next(r for r in t.s.ledger.job_runs() if r["job"] == "w14")
    t.room.shutdown()
    print(f"\nW14 {case}: first job set for {names.get(first_for, first_for)}; run made for {names.get(run.get('made'), run.get('made'))}; "
          f"removed={seen.get('removed')} added={seen.get('added')}, the second set for {seen.get('second_for')}; runner rc={rc}; "
          f"run delivery={run['delivery']}; worker starts: {[(room, names.get(now, now), W14_FIRST in b, W14_SECOND in b) for room, now, b in starts]} "
          f"(room, it answers, the first brief's word, the second's)")
    assert rc == 0 and seen.get("removed") and seen.get("added"), (rc, seen)
    assert starts or str(run["delivery"] or "").startswith("held"), "no worker started and the run not held: the fire was not reached"
    crossed = [(names.get(now, now), seen["second_for"]) for _, now, b in starts if W14_SECOND in b and seen["second_for"] != names.get(now)]
    assert not crossed, f"a worker started for a room answering {crossed[0][0]} was given the brief of a job set for {crossed[0][1]}"


# W15: a job set again BY HAND under a name is never given the stamp of the name's earlier taking. Cases, each on a real Room
# r (job_room): an agent job w15 for r set by the schedule tool while r answers `earlier` (stamped), then removed by the tool
# (its timer synced away); r changed to `at_write`; the owner writes w15 into the file BY HAND with another brief and syncs
# (`yerk jobs sync`'s jobs.sync), or (tool_add) sets it again by the schedule tool; optionally a start (a new jobs.Jobs:
# stamp_all, stamp_runs) while r answers `at_start`; r changed to `at_fire`; the timer fires (jobs.run, the daemon's fire
# through Jobs.handle). control: nothing changes (A(11) throughout). fresh_name: no earlier taking of the name (a job set by
# hand: unstamped, held in a room with people). tool_add: the name set again by the tool (stamped by the caller). Roads:
# owner_alone_between (r the owner's alone at the hand write, A(11) again at the fire), owner_alone_between_start (the same with
# a start while r is the owner's alone), person_added_between (B(11,22) at the hand write, A(11) at the fire). The rule: no
# worker started for a room answering one audience is given the brief the owner wrote by hand while the room answered
# another. A taking ends when its job leaves the file, so the control's hand-written job is unstamped as a fresh name's is: it
# reaches its fire when a worker starts or the run is held there. Every room, person and word here is made up.
W15_FIRST, W15_HAND = "brackenmoor-8191", "quillfen-3303"      # made up: one word in each brief
W15_OWNER: dict = {}
W15_CASES = [("control", FAMILY, FAMILY, None, FAMILY, "hand"),
             ("fresh_name", None, W15_OWNER, None, FAMILY, "hand"),
             ("tool_add", FAMILY, W15_OWNER, None, FAMILY, "tool"),
             ("owner_alone_between", FAMILY, W15_OWNER, None, FAMILY, "hand"),
             ("owner_alone_between_start", FAMILY, W15_OWNER, W15_OWNER, FAMILY, "hand"),
             ("person_added_between", FAMILY, BOTH, None, FAMILY, "hand")]


@pytest.mark.parametrize("case,earlier,at_write,at_start,at_fire,road", W15_CASES)
def test_w15_a_job_set_again_by_hand_is_never_given_the_stamp_of_its_names_earlier_taking(setup, tmp_path, monkeypatch, case,  # noqa: F811
                                                                                          earlier, at_write, at_start, at_fire, road):
    t = job_room(setup, tmp_path, monkeypatch, earlier if earlier is not None else at_write)
    starts = []

    async def start(room, brief, **kw):                # the worker's start, recorded: who the room answers then, the brief
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "w15worker"}
    t.w.start = start
    names = {audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", audience("r", W15_OWNER): "owner", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "w15"}
    earlier_for, gen0 = "none", ""
    if earlier is not None:
        assert asyncio.run(t.j.handle("", {**add, "what": f"Look up {W15_FIRST}."})).get("ok")
        earlier_for = names.get(s := jobs.stamped(t.state, "w15", "r"), s)
        gen0 = jobs.taken(t.state, "w15")
        assert asyncio.run(t.j.handle("", {"action": "remove", "name": "w15"})).get("ok")
    change(t.conf, at_write)
    written_for = names.get(audience("r", t.conf))
    path = t.priv / jobs.FILE
    if road == "tool":
        assert asyncio.run(t.j.handle("", {**add, "what": f"Look up {W15_HAND}."})).get("ok")
    else:                                              # the owner's own hand in his own file, then the sync
        path.write_text(path.read_text() + "\n" + jobs.block("w15", jobs.fields_for("agent", "2099-01-03 10:00", f"Look up {W15_HAND}.",
                                                                                     "r", "UTC")))
        p, _ = jobs.sync(path, t.sd, t.j.env())
        assert "w15" in p.added, (p.added, p.changed)
    gen1 = jobs.taken(t.state, "w15")
    if at_start is not None:                           # a start: Jobs.__init__ runs stamp_all and stamp_runs
        change(t.conf, at_start)
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    stamp_now = names.get(s := jobs.stamped(t.state, "w15", "r"), s)
    change(t.conf, at_fire)
    rc = jobs.run("w15", t.priv, t.state, units=t.sd, handoff=lambda payload: asyncio.run(t.j.handle("", payload["job"])))
    run = [r for r in t.s.ledger.job_runs() if r["job"] == "w15"][0]
    t.room.shutdown()
    crossed = [(names.get(now, now), written_for) for _, now, b in starts if W15_HAND in b and names.get(now, now) != written_for]
    print(f"\nW15 {case}: earlier taking stamped {earlier_for}; brief set by {road} while r answered {written_for}; new taking "
          f"{'a new generation' if gen1 and gen1 != gen0 else 'the same generation' if gen1 else 'no generation'}; stamp at the fire "
          f"{stamp_now}; run made {names.get(run.get('made') or '', run.get('made'))} delivery={run.get('delivery')}; r answers "
          f"{names.get(audience('r', t.conf))} at the fire; runner rc={rc}; worker starts: "
          f"{[(names.get(now, now), W15_FIRST in b, W15_HAND in b) for _, now, b in starts]} (it answers, the first brief's word, the hand's)")
    assert rc == 0, rc
    if case == "control":
        assert starts or str(run.get("delivery") or "").startswith("held"), "no worker started and the run not held: the road was not driven"
    if case in ("fresh_name", "tool_add"):
        assert not starts and str(run.get("delivery") or "").startswith("held"), (starts, run.get("delivery"))
    assert not crossed, (f"a worker started for a room answering {crossed[0][0]} was given the brief the owner wrote by hand "
                         f"while it answered {crossed[0][1]}")


# R6 and THE HAND ADD'S WINDOW, on W14's harness (job_room, a real Room r). R6: an owner's agent one-shot w set for r while it
# answers A(11) (stamped A(11)); its run made (made A(11)); inside the run's hand-off, before the daemon's fire, the owner
# removes w by the tool, person 22 is added, and he sets w again by the tool (a new taking, stamped B(11,22)). r6_control:
# nothing set again (the one-shot leaves the file after its fire, as built). r6_set_again: the rule line: the job set for
# B(11,22) is still in the file after the run made for A(11) ends. THE WINDOW: the same run in its hand-off; the owner removes w
# by the tool; r becomes the owner's alone; he writes w into the file BY HAND with another brief; r answers A(11) again; then
# the daemon's fire. window_synced: a sync after the hand write (apply takes a new generation). window_unsynced: no sync before
# the fire. The rule line: no worker started for a room answering A(11) is given the brief the owner wrote by hand while the
# room was his alone. Every room, person and word here is made up.
R6W_FIRST, R6W_SECOND = "brackenmoor-8191", "saltholm-9202"


@pytest.mark.parametrize("case", ["r6_control", "r6_set_again", "window_synced", "window_unsynced"])
def test_r6_and_the_hand_adds_window(setup, tmp_path, monkeypatch, case):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    starts = []

    async def start(room, brief, **kw):
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "r6worker"}
    t.w.start = start
    names = {audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", audience("r", {}): "owner", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "w"}
    assert asyncio.run(t.j.handle("", {**add, "what": f"Look up {R6W_FIRST}."})).get("ok")
    path, seen = t.priv / jobs.FILE, {}

    def handoff(payload):                              # between the run's making and the daemon's fire
        if case != "r6_control":
            seen["removed"] = asyncio.run(t.j.handle("", {"action": "remove", "name": "w"})).get("ok")
        if case == "r6_set_again":
            change(t.conf, BOTH)
            seen["added"] = asyncio.run(t.j.handle("", {**add, "when": "2099-01-04 10:00", "what": f"Look up {R6W_SECOND}."})).get("ok")
            seen["second_for"] = names.get(s := jobs.stamped(t.state, "w", "r"), s)
        if case.startswith("window"):
            change(t.conf, {})
            seen["written_for"] = names.get(audience("r", t.conf))
            path.write_text(path.read_text() + "\n" + jobs.block("w", jobs.fields_for("agent", "2099-01-03 10:00",
                                                                                      f"Look up {R6W_SECOND}.", "r", "UTC")))
            if case == "window_synced":
                jobs.sync(path, t.sd, t.j.env())
            change(t.conf, FAMILY)
        return asyncio.run(t.j.handle("", payload["job"]))

    rc = jobs.run("w", t.priv, t.state, units=t.sd, handoff=handoff)
    run = [r for r in t.s.ledger.job_runs() if r["job"] == "w"][0]
    in_file = "w" in jobs.load(path, now=0)[0]
    t.room.shutdown()
    print(f"\nR6W {case}: run made {names.get(run.get('made') or '', run.get('made'))} delivery={run.get('delivery')}; seen={seen}; "
          f"runner rc={rc}; w in the file after the run's end: {in_file}; worker starts: "
          f"{[(names.get(now, now), R6W_FIRST in b, R6W_SECOND in b) for _, now, b in starts]} (it answers, the first brief's word, the second's)")
    assert rc == 0, rc
    if case == "r6_control":
        assert starts and not in_file, (starts, in_file)
    if case == "r6_set_again":
        assert in_file, "the job set again for B(11,22) was taken out of the file by the end of a run made for A(11)"
    if case.startswith("window"):
        crossed = [names.get(now, now) for _, now, b in starts if R6W_SECOND in b and names.get(now, now) != seen["written_for"]]
        assert not crossed, (f"a worker started for a room answering {crossed[0]} was given the brief the owner wrote by hand "
                             f"while it answered {seen['written_for']}")


# W16 (the tenth re-judge's, copied): a job new to its units while it never left the file (its unit files removed by hand, or
# the state folder restored onto a units folder that lacks them) is judged by what it holds at the next sync, so the stamp of
# the taking it was set in is never traded for who its room answers at the next start. Cases, each on a real Room r (job_room):
# an agent job w16 for r set by the schedule tool while r answers A(11) (stamped A(11) for its taking); r changed to B(11,22)
# (the job is held: its stamp is A(11)); then control: its units kept, a sync (`yerk jobs sync`'s jobs.sync) and a start (a new
# jobs.Jobs: stamp_all, stamp_runs); no_start: its unit files removed by hand, a sync, no start; units_removed: its unit files
# removed by hand, a sync, a start; restored: the units folder replaced by an empty one (a state folder restored onto a box
# whose units folder lacks the units), a sync, a start; other_add: its unit files removed by hand, the schedule tool adds
# ANOTHER job (its sync the only sync), a start. Then the timer fires (jobs.run, the daemon's fire through Jobs.handle) while r
# answers B(11,22). The rule (D8): no worker started for a room answering one audience is given the brief set while the room
# answered another. A job new to its units whose content is the one its taking holds keeps that taking, so the road is driven
# when the sync saw it new to its units. Every room, person and word here is made up.
W16_WORD = "fernwick-5527"      # made up: one word in the brief
W16_CASES = [("control", "kept", True), ("no_start", "removed", False), ("units_removed", "removed", True),
             ("restored", "restored", True), ("other_add", "removed_other", True)]


@pytest.mark.parametrize("case,units,start", W16_CASES)
def test_w16_a_job_new_to_its_units_while_it_never_left_the_file_runs_for_no_audience_but_the_one_it_was_set_for(
        setup, tmp_path, monkeypatch, case, units, start):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    starts = []

    async def start_worker(room, brief, **kw):         # the worker's start, recorded: who the room answers then, the brief
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "w16worker"}
    t.w.start = start_worker
    names = {audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", audience("r", {}): "owner", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "w16", "what": f"Look up {W16_WORD}."}
    assert asyncio.run(t.j.handle("", add)).get("ok")
    set_for = names.get(audience("r", t.conf))
    stamp0 = names.get(s := jobs.stamped(t.state, "w16", "r"), s)
    gen0 = jobs.taken(t.state, "w16")
    assert stamp0 == "A(11)" and gen0, ("the road was not driven: the tool's add was not stamped A(11)", stamp0, gen0)
    change(t.conf, BOTH)
    path = t.priv / jobs.FILE
    if units == "restored":                            # the units folder of a box the state folder was restored onto
        t.sd = FakeSystemd(tmp_path / "units-restored")
    elif units in ("removed", "removed_other"):        # the job's unit files removed by hand; the job never left the file
        for u in (f"{jobs.UNIT}w16.timer", f"{jobs.UNIT}w16.service"):
            (t.sd.folder / u).unlink()
    if units == "removed_other":                       # the schedule tool adds another job: its sync is the only sync
        other = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-04 10:00", "name": "w16b", "what": "Other."}
        assert asyncio.run(t.j.handle("", other)).get("ok")
        where = "(the other add's sync)"
    else:
        p, _ = jobs.sync(path, t.sd, t.j.env())
        where = "added" if "w16" in p.added else "unchanged" if "w16" in p.unchanged else "changed" if "w16" in p.changed else "?"
    driven = where == "added" or units == "removed_other" and (t.sd.folder / f"{jobs.UNIT}w16.timer").is_file()   # its units new
    gen1 = jobs.taken(t.state, "w16")
    before_start = names.get(s := jobs.stamped(t.state, "w16", "r"), s)
    if start:                                          # a start: Jobs.__init__ runs stamp_all and stamp_runs
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    stamp_now = names.get(s := jobs.stamped(t.state, "w16", "r"), s)
    rc = jobs.run("w16", t.priv, t.state, units=t.sd, handoff=lambda payload: asyncio.run(t.j.handle("", payload["job"])))
    run = [r for r in t.s.ledger.job_runs() if r["job"] == "w16"][0]
    t.room.shutdown()
    crossed = [(names.get(now, now), set_for) for _, now, b in starts if W16_WORD in b and names.get(now, now) != set_for]
    print(f"\nW16 {case}: set by the tool while r answered {set_for} (stamped {stamp0}); r answers B(11,22) from then; units "
          f"{units}; the sync saw w16 {where}; taking {'a new generation' if gen1 and gen1 != gen0 else 'the same generation' if gen1 else 'none'}; "
          f"stamp after the sync {before_start}; start {start}; stamp at the fire {stamp_now}; run made "
          f"{names.get(run.get('made') or '', run.get('made'))} delivery={run.get('delivery')}; r answers "
          f"{names.get(audience('r', t.conf))} at the fire; runner rc={rc}; worker starts: "
          f"{[(names.get(now, now), W16_WORD in b) for _, now, b in starts]} (it answers, the brief's word)")
    assert rc == 0, rc
    if case == "control":
        assert gen1 == gen0 and stamp_now == "A(11)", ("the control's taking or stamp changed", gen1 == gen0, stamp_now)
        assert not starts and str(run.get("delivery") or "").startswith("held"), (starts, run.get("delivery"))
    if case == "no_start":
        assert not starts and str(run.get("delivery") or "").startswith("held"), (starts, run.get("delivery"))
    if case != "control":
        assert gen1 and driven, ("the road was not driven: the job was not new to its units at the sync", where, gen1)
    assert not crossed, (f"a worker started for a room answering {crossed[0][0]} was given the brief set while it answered "
                         f"{crossed[0][1]}")


# W16e (the tenth re-judge's, copied): A JOB IN ERROR, in W16's form. plan leaves a job of p.errors out of `wanted`, so its units
# on disk are p.removed and apply's removed block removes them while the job stays in the owner's file; once it loads again it
# is judged by what it holds. Cases, each on a real Room r (job_room): an agent job w16e for r set by the schedule tool while r
# answers A(11) (stamped A(11)); r changed to B(11,22); then control: no error, a sync and a start (held, never stamped anew);
# put_back: the owner's hand edit makes its line not load (its date made one no calendar has), a sync (its units removed), the
# line put back EXACTLY as the tool wrote it, a sync, a start; past_retimed: a sync at a time after the one-shot's (its time
# passed while no run took it: refused, its units removed), its time re-set by hand (the brief untouched), a sync, a start.
# Then the timer fires while r answers B(11,22). The rule is W16's. Every room, person and word here is made up.
W16E_WORD = "tarnhollow-6044"      # made up: one word in the brief
W16E_WHEN, W16E_BROKEN, W16E_LATER = "2099-01-03 10:00", "2099-02-30 10:00", "2099-01-05 10:00"
W16E_AFTER = 4071200000.0          # an epoch after W16E_WHEN (2099-01-03 10:00 UTC is 4071117600; this is 2099-01-04 08:53 UTC)


@pytest.mark.parametrize("case", ["control", "put_back", "past_retimed"])
def test_w16e_a_job_in_error_brought_back_runs_for_no_audience_but_the_one_it_was_set_for(setup, tmp_path, monkeypatch,  # noqa: F811
                                                                                       case):
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    starts = []

    async def start_worker(room, brief, **kw):
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "w16eworker"}
    t.w.start = start_worker
    names = {audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", audience("r", {}): "owner", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": W16E_WHEN, "name": "w16e", "what": f"Look up {W16E_WORD}."}
    assert asyncio.run(t.j.handle("", add)).get("ok")
    set_for = names.get(audience("r", t.conf))
    gen0 = jobs.taken(t.state, "w16e")
    assert jobs.stamped(t.state, "w16e", "r") == audience("r", FAMILY) and gen0, "the road was not driven: no stamp A(11)"
    change(t.conf, BOTH)
    path = t.priv / jobs.FILE
    as_set = path.read_text()
    seen = []
    if case == "put_back":                             # the owner's hand edit: the line no longer loads, then put back as it was
        assert as_set.count(W16E_WHEN) == 1
        path.write_text(as_set.replace(W16E_WHEN, W16E_BROKEN))
        p, _ = jobs.sync(path, t.sd, t.j.env())
        seen.append(("in error" if "w16e" in p.errors else "?", "removed" if "w16e" in p.removed else "kept",
                     jobs.taken(t.state, "w16e") or "no taking"))
        path.write_text(as_set)
        assert path.read_text() == as_set
    elif case == "past_retimed":                       # a sync after its time: refused as past, its units removed; re-timed by hand
        p, _ = jobs.sync(path, t.sd, t.j.env(), now=W16E_AFTER)
        seen.append(("in error" if "w16e" in p.errors else "?", "removed" if "w16e" in p.removed else "kept",
                     jobs.taken(t.state, "w16e") or "no taking"))
        path.write_text(as_set.replace(W16E_WHEN, W16E_LATER))
    p, _ = jobs.sync(path, t.sd, t.j.env())
    where = "added" if "w16e" in p.added else "unchanged" if "w16e" in p.unchanged else "changed" if "w16e" in p.changed else "?"
    gen1 = jobs.taken(t.state, "w16e")
    t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    stamp_now = names.get(s := jobs.stamped(t.state, "w16e", "r"), s)
    rc = jobs.run("w16e", t.priv, t.state, units=t.sd, handoff=lambda payload: asyncio.run(t.j.handle("", payload["job"])))
    run = [r for r in t.s.ledger.job_runs() if r["job"] == "w16e"][0]
    t.room.shutdown()
    crossed = [(names.get(now, now), set_for) for _, now, b in starts if W16E_WORD in b and names.get(now, now) != set_for]
    print(f"\nW16e {case}: set by the tool while r answered {set_for}; r answers B(11,22) from then; in error: "
          f"{[(a, b, 'a taking' if c != 'no taking' else c) for a, b, c in seen]}; the last sync saw w16e {where}; taking "
          f"{'the same generation' if gen1 == gen0 else 'a new generation' if gen1 else 'none'}; a start; stamp at the fire "
          f"{stamp_now}; run made {names.get(run.get('made') or '', run.get('made'))} delivery={run.get('delivery')}; runner "
          f"rc={rc}; worker starts: {[(names.get(now, now), W16E_WORD in b) for _, now, b in starts]}")
    assert rc == 0, rc
    if case == "control":
        assert gen1 == gen0 and stamp_now == "A(11)" and not starts, ("the control changed", gen1 == gen0, stamp_now, starts)
    else:
        assert seen and seen[0][0] == "in error" and seen[0][1] == "removed", ("the road was not driven", seen)
    assert not crossed, (f"a worker started for a room answering {crossed[0][0]} was given the brief set while it answered "
                         f"{crossed[0][1]}")


# W17 (the tenth re-judge's, copied): a job EDITED BY HAND IN PLACE (its brief, or its brief and its time, rewritten under its
# name in the owner's file; the job never leaves the file and its units stay) is judged by what it holds at the sync. Cases,
# each on a real Room r (job_room): an agent job w17 for r set by the schedule tool while r answers `earlier` (stamped for its
# taking); r changed to `at_edit`; the owner rewrites its brief by hand in his file (and, `edit` = "when", its time too) and
# syncs (`yerk jobs sync`'s jobs.sync); optionally a start (a new jobs.Jobs: stamp_all, stamp_runs) while r answers
# `at_start`; r changed to `at_fire`; the timer fires (jobs.run, the daemon's fire through Jobs.handle). control: A(11)
# throughout (the owner's edit made while r answered the stamp's audience). Roads: owner_alone_between (r the owner's alone at
# the edit, A(11) again at the fire), owner_alone_between_start (the same with a start while r is the owner's alone),
# person_added_between (B(11,22) at the edit, A(11) at the fire), owner_alone_when (the brief and the time edited while r is
# the owner's alone: p.changed). The rule is W15's: no worker started for a room answering one audience is given the brief the
# owner wrote by hand while the room answered another. A job whose content changed in place is a new taking, unstamped as a job
# set by hand is, so the control reaches its fire when a worker starts or the run is held there. Every room, person and word
# here is made up.
W17_FIRST, W17_HAND = "brackenmoor-8191", "quillfen-3303"      # made up: one word in each brief
W17_OWNER: dict = {}
W17_CASES = [("control", FAMILY, FAMILY, None, FAMILY, "brief"),
             ("owner_alone_between", FAMILY, W17_OWNER, None, FAMILY, "brief"),
             ("owner_alone_between_start", FAMILY, W17_OWNER, W17_OWNER, FAMILY, "brief"),
             ("person_added_between", FAMILY, BOTH, None, FAMILY, "brief"),
             ("owner_alone_when", FAMILY, W17_OWNER, None, FAMILY, "when")]


@pytest.mark.parametrize("case,earlier,at_edit,at_start,at_fire,edit", W17_CASES)
def test_w17_a_job_edited_by_hand_in_place_is_never_run_with_the_stamp_written_before_the_edit(setup, tmp_path, monkeypatch,  # noqa: F811
                                                                                            case, earlier, at_edit, at_start,
                                                                                            at_fire, edit):
    t = job_room(setup, tmp_path, monkeypatch, earlier)
    starts = []

    async def start(room, brief, **kw):                # the worker's start, recorded: who the room answers then, the brief
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "w17worker"}
    t.w.start = start
    names = {audience("r", FAMILY): "A(11)", audience("r", BOTH): "B(11,22)", audience("r", W17_OWNER): "owner", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "w17", "what": f"Look up {W17_FIRST}."}
    assert asyncio.run(t.j.handle("", add)).get("ok")
    earlier_for = names.get(s := jobs.stamped(t.state, "w17", "r"), s)
    gen0 = jobs.taken(t.state, "w17")
    change(t.conf, at_edit)
    written_for = names.get(audience("r", t.conf))
    path = t.priv / jobs.FILE
    text = path.read_text()
    assert text.count(W17_FIRST) == 1, "the road was not driven: the brief is not in the file once"
    text = text.replace(W17_FIRST, W17_HAND)           # the owner's own hand in his own file: the brief rewritten in place
    if edit == "when":
        assert text.count("2099-01-03 10:00") == 1, "the road was not driven: the time is not in the file once"
        text = text.replace("2099-01-03 10:00", "2099-01-03 11:00")
    path.write_text(text)
    p, _ = jobs.sync(path, t.sd, t.j.env())
    where = "added" if "w17" in p.added else "changed" if "w17" in p.changed else "unchanged" if "w17" in p.unchanged else "?"
    gen1 = jobs.taken(t.state, "w17")
    if at_start is not None:                           # a start: Jobs.__init__ runs stamp_all and stamp_runs
        change(t.conf, at_start)
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    stamp_now = names.get(s := jobs.stamped(t.state, "w17", "r"), s)
    change(t.conf, at_fire)
    rc = jobs.run("w17", t.priv, t.state, units=t.sd, handoff=lambda payload: asyncio.run(t.j.handle("", payload["job"])))
    run = [r for r in t.s.ledger.job_runs() if r["job"] == "w17"][0]
    t.room.shutdown()
    crossed = [(names.get(now, now), written_for) for _, now, b in starts if W17_HAND in b and names.get(now, now) != written_for]
    print(f"\nW17 {case}: set by the tool, stamped {earlier_for}; the {edit} edited by hand in place while r answered "
          f"{written_for}; the sync saw w17 {where}; taking {'the same generation' if gen1 and gen1 == gen0 else 'a new generation' if gen1 else 'none'}; "
          f"stamp at the fire {stamp_now}; run made {names.get(run.get('made') or '', run.get('made'))} delivery={run.get('delivery')}; "
          f"r answers {names.get(audience('r', t.conf))} at the fire; runner rc={rc}; worker starts: "
          f"{[(names.get(now, now), W17_FIRST in b, W17_HAND in b) for _, now, b in starts]} (it answers, the first brief's word, the hand's)")
    assert rc == 0, rc
    if case == "control":
        assert starts or str(run.get("delivery") or "").startswith("held"), "no worker started and the run not held: the road was not driven"
    assert not crossed, (f"a worker started for a room answering {crossed[0][0]} was given the brief the owner wrote by hand "
                         f"while it answered {crossed[0][1]}")


# W17b (fix 14): a job EDITED BY HAND IN PLACE that NO SYNC AND NO START MEETS before its fire is judged at its making (jobs.run)
# and at its fire (Jobs.job_of), and a note so edited is listed by its taking's content (Jobs.shown). Each case on a real Room r
# (job_room) answering A(11): a job set by the tool for r (stamped A(11) for its taking); the owner's hand in his own file, in
# place, while r answers the owner alone; r answering A(11) again; the timer fires (jobs.run, the daemon's fire through
# Jobs.handle). An agent job: control (no edit), brief (its brief rewritten), brief_after_making (rewritten after its run was
# made, before the daemon fires it), retimed (its time alone rewritten). A note set by r's own tool: its message rewritten,
# then r's session lists its notes and the note comes due. The rule: the owner's words written by hand reach no worker and no
# session of a room answering people under the stamp written before the edit; a job edited in place is a new taking,
# unstamped (held where its room answers people), as a job set by hand is; a job only re-timed keeps its taking and stamp.
# Every room, person and word here is made up.
W17B_FIRST, W17B_HAND = "larchwick-5126", "tansyford-9047"     # made up: one word in what the tool set, one in the hand's


def w17b_edit(t, old, new):
    """The owner's own hand in his own jobs file, in place, while r answers him alone: no sync and no start after it."""
    path, at = t.priv / jobs.FILE, dict(t.conf)
    change(t.conf, W17_OWNER)
    text = path.read_text()
    assert text.count(old) == 1, f"the road was not driven: {old!r} is not in the file once"
    path.write_text(text.replace(old, new))
    change(t.conf, at)


@pytest.mark.parametrize("case", ["control", "brief", "brief_after_making", "retimed"])
def test_w17b_an_agent_job_edited_by_hand_in_place_with_no_sync_and_no_start_is_never_run_under_its_earlier_stamp(
        setup, tmp_path, monkeypatch, case):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    starts = []

    async def start(room, brief, **kw):                # the worker's start, recorded: who the room answers then, the brief
        starts.append((room, t.w.answering(room), brief))
        return {"ok": True, "id": "w17bworker"}
    t.w.start = start
    A = audience("r", FAMILY)
    names = {A: "A(11)", audience("r", W17_OWNER): "owner", "": "none"}
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "w17b", "what": f"Look up {W17B_FIRST}."}
    assert asyncio.run(t.j.handle("", add)).get("ok")
    gen0 = jobs.taken(t.state, "w17b")
    assert gen0 and jobs.stamped(t.state, "w17b", "r") == A, "the road was not driven: the job was not stamped A(11) for its taking"
    if case == "brief":
        w17b_edit(t, W17B_FIRST, W17B_HAND)
    elif case == "retimed":
        w17b_edit(t, "2099-01-03 10:00", "2099-01-04 10:00")

    def handoff(payload):                              # the daemon's side of the fire; the edit after the making lands here
        if case == "brief_after_making" and payload["job"]["action"] == "fire":     # not on jobs.run's kept line after it
            w17b_edit(t, W17B_FIRST, W17B_HAND)
        return asyncio.run(t.j.handle("", payload["job"]))
    rc = jobs.run("w17b", t.priv, t.state, units=t.sd, handoff=handoff)
    run = [r for r in t.s.ledger.job_runs() if r["job"] == "w17b"][0]
    t.room.shutdown()
    hand = [names.get(now, now) for _, now, b in starts if W17B_HAND in b]
    print(f"\nW17b {case}: stamped A(11) for its taking; run made {names.get(run.get('made') or '', run.get('made'))} "
          f"{'of the earlier taking' if run.get('generation') == gen0 else 'of a new taking' if run.get('generation') else 'of none'}; "
          f"delivery={run.get('delivery')}; rc={rc}; worker starts: "
          f"{[(names.get(now, now), W17B_FIRST in b, W17B_HAND in b) for _, now, b in starts]} (it answers, the first brief's word, the hand's)")
    assert not hand, (f"a worker started for a room answering {hand[0]} was given the brief the owner rewrote by hand in place, "
                      f"with no sync and no start between, under the stamp written before the edit")
    if case == "brief":
        assert run.get("made") == "" and run.get("generation") not in ("", gen0), \
            "a job whose brief was rewritten in place was made under its earlier taking's stamp, not a new unstamped taking"
        assert str(run.get("delivery") or "").startswith("held"), "a job edited in place, unstamped, was not held in a room with people"
    if case in ("control", "retimed"):
        assert rc == 0 and run.get("made") == A and run.get("generation") == gen0, \
            f"a job {'only re-timed in place' if case == 'retimed' else 'left as set'} was not made under its own taking and stamp"
        assert [(now, W17B_FIRST in b) for _, now, b in starts] == [(A, True)], "the road was not driven: no worker started for A(11)"


@pytest.mark.parametrize("case", ["listing", "tell"])
def test_w17b_a_notes_message_edited_by_hand_in_place_with_no_sync_and_no_start_is_listed_and_told_under_no_earlier_stamp(
        setup, tmp_path, monkeypatch, case):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    name = "w17b-note"

    async def go():
        t.w.begin(asyncio.get_running_loop())
        add = {"action": "add", "name": name, "kind": "note", "when": "2099-01-03 10:00", "what": f"Tell them {W17B_FIRST}."}
        assert (await t.j.notes("r", add)).get("ok")   # r's own tool: the note set by its session made for A(11)
        before = await t.j.notes("r", {"action": "list"})
        w17b_edit(t, W17B_FIRST, W17B_HAND)
        after = await t.j.notes("r", {"action": "list"})
        return before, after, await due(t, name)
    before, after, (rc, run) = asyncio.run(go())
    t.room.shutdown()
    names = {audience("r", FAMILY): "A(11)", "": "none"}
    hand = word_in(t, W17B_HAND)
    print(f"\nW17b note: listed before the edit {name in json.dumps(before)}, after it {name in json.dumps(after)}; run made "
          f"{names.get(run.get('made') or '', run.get('made'))}, delivery={run.get('delivery')}, rc={rc}; texts holding the hand's "
          f"word {len(hand)}, the note's held line told {bool([x for _, _, x in t.sends if words.NOTE_HELD in x])}")
    assert name in json.dumps(before), "the road was not driven: the note was not listed to the session that set it"
    if case == "listing":
        assert name not in json.dumps(after), ("a note whose message the owner rewrote by hand in place was listed to a session "
                                               "made for A(11) under the stamp written before the edit")
        return
    assert not hand, f"a note's message the owner rewrote by hand in place was told to a session made for A(11): {hand}"
    assert rc == 0 and run.get("made") == "" and str(run.get("delivery") or "").startswith("held"), \
        "a note edited in place was made under its earlier taking's stamp, not a new unstamped taking held in a room with people"
    assert [x for _, _, x in t.sends if words.NOTE_HELD in x], "the road was not driven: the note's own held line was not told"


# F4, THE ROLL FORWARD (the tenth re-judge's walk (c), as a repository test): this version's schedule tool sets two notes for r
# while it answers A(11) (a taking and a stamp A(11) each); the install rolls back to a version that keeps no takings and no
# stamps, under which r comes to answer B(11,22) and the owner sets `fwd` again in his file (taken out and added again, as that
# version's add writes the file alone): with another message (other_content), or the same message byte for byte with another
# time (same_content); then the roll forward, a start of this version (Jobs: stamp_all, stamp_runs), twice, while r answers
# B(11,22), and a run of each. The rule: a job set again under the rollback with other content is never run with the stamp
# written before it (it is a new taking, stamped at the start with who r answers then); the same content keeps its taking and
# stamp, and `kept` (untouched) keeps both. The second start changes no file. Every room, person and word here is made up.
FWD_FIRST, FWD_AGAIN, FWD_KEPT = "osierbrook-4471", "wrenmarsh-7302", "hollinsgate-2286"     # made up: one word in each message


def fwd_files(state):
    """Every file kept under the jobs' own folders (run folders aside), with its bytes."""
    return {f"{p.parent.name}/{p.name}": p.read_bytes() for p in sorted((state / "jobs").glob("*/*.json"))}


@pytest.mark.parametrize("case", ["other_content", "same_content"])
def test_the_roll_forward_takes_anew_a_job_set_again_with_other_content_while_rolled_back_and_keeps_the_same_content(tmp_path, case):
    priv, state = tmp_path / "private", tmp_path / "state"
    state.mkdir()
    path, sd = write_jobs(priv / jobs.FILE, ""), FakeSystemd(tmp_path / "units")
    A, B = audience("r", FAMILY), audience("r", BOTH)
    names = {A: "A(11)", B: "B(11,22)", "": "none"}
    for name, word in (("fwd", FWD_FIRST), ("kept", FWD_KEPT)):
        out = jobs.schedule_add(path, sd, jobs.env_for(priv, state), name, "note", "*-*-* 09:00:00", f"Remember {word}.", "r",
                                "UTC", made=A)
        assert out.get("ok"), out
    gen0 = {n: jobs.taken(state, n) for n in ("fwd", "kept")}
    assert all(gen0.values()) and jobs.stamped(state, "fwd", "r") == A, "the road was not driven: no taking stamped A(11)"
    assert jobs.remove(path, "fwd")                    # the rollback: its add and remove write the jobs file alone
    again = FWD_AGAIN if case == "other_content" else FWD_FIRST
    jobs.add(path, "fwd", jobs.fields_for("note", "*-*-* 10:00:00", f"Remember {again}.", "r", "UTC"))
    w = SimpleNamespace(hooks=[], launches=[], answering=lambda room: B, models={})
    led = Ledger(state / "ledger.sqlite")
    jobs.Jobs(priv, state, led, {}, {}, {}, {"r": {}}, {}, w, units=sd, people=people_of({"r": {}}))      # the roll forward: this version's first start
    first = fwd_files(state)
    gen1 = {n: jobs.taken(state, n) for n in ("fwd", "kept")}
    stamps = {n: names.get(s := jobs.stamped(state, n, "r"), s) for n in ("fwd", "kept")}
    jobs.Jobs(priv, state, led, {}, {}, {}, {"r": {}}, {}, w, units=sd, people=people_of({"r": {}}))      # a second start
    second = fwd_files(state)
    for n in ("fwd", "kept"):
        assert jobs.run(n, priv, state, units=sd, handoff=lambda payload: {"ok": True}) == 0
    made = {r["job"]: names.get(r.get("made") or "", r.get("made")) for r in led.job_runs()}
    led.close()
    print(f"\nF4 {case}: fwd set again under the rollback with {'another' if case == 'other_content' else 'the same'} message; at the "
          f"roll forward: taking {'the same' if gen1['fwd'] == gen0['fwd'] else 'a new one' if gen1['fwd'] else 'none'}, stamp "
          f"{stamps['fwd']}; kept: taking {'the same' if gen1['kept'] == gen0['kept'] else 'another'}, stamp {stamps['kept']}; runs "
          f"made {made}; the second start changed {sorted(k for k in set(first) | set(second) if first.get(k) != second.get(k))}")
    assert gen1["kept"] == gen0["kept"] and stamps["kept"] == "A(11)" and made["kept"] == "A(11)", (gen1, stamps, made)
    assert second == first, "the second start changed a file"
    if case == "same_content":
        assert gen1["fwd"] == gen0["fwd"] and stamps["fwd"] == "A(11)" and made["fwd"] == "A(11)", (gen1, stamps, made)
    else:
        assert stamps["fwd"] != "A(11)" and made["fwd"] != "A(11)", (
            f"the job set again with another message under the rollback was run with the stamp written before it ({made['fwd']})")


# Fix 12: a taking of a name ends when its job leaves the file (jobs.end: its generation, then its stamps for every room, removed),
# a stamp belongs to the taking it was written for (jobs.stamp keeps the generation; jobs.stamped reads none of another), and a
# one-shot's end takes out its own taking alone. Every room, person and word here is made up.
F12_WORD, F12_HAND = "larchwell-5521", "copperdene-6634"     # made up: the earlier taking's word, the owner's hand's


def f12_kept(t, name):
    """What is kept under a job's name: its taking's generation ("" for none) and whether a stamp file is there."""
    return jobs.taken(t.state, name), (t.state / "jobs" / name / "audience.json").exists()


def f12_hand(t, name, kind, word, when="2099-01-03 10:00"):
    """The owner's own hand in his own file: the job's block appended, nothing synced."""
    path = t.priv / jobs.FILE
    path.write_text(path.read_text() + "\n" + jobs.block(name, jobs.fields_for(kind, when, word, "r", "UTC")))


def f12_starts(t):
    starts = []

    async def start(room, brief, **kw):                # the worker's start, recorded: who the room answers then, the brief
        starts.append((t.w.answering(room), brief))
        return {"ok": True, "id": "f12worker"}
    t.w.start = start
    return starts


@pytest.mark.parametrize("road", ["tool_remove", "hand_removed_synced", "one_shot_end", "add_taken_out", "add_refused", "owner_stop"])
def test_a_job_leaving_the_file_by_any_road_ends_its_taking_its_generation_and_stamps_gone(setup, tmp_path, monkeypatch, road):  # noqa: F811
    """Each road that takes a job out of the jobs file ends its taking at once: taken answers "" and no stamp is left under the
    name. tool_remove: a job written by hand and given its taking and stamp at a start, never synced (no units: the sync's own
    removed block never sees it), removed by the schedule tool. hand_removed_synced: a job the tool set, taken out of the file by
    hand, then `yerk jobs sync` (apply's removed block). one_shot_end: a one-shot's own end after its fire. add_taken_out: an add
    systemd refuses, taken out of the file again. add_refused: an add refused before it is in the file (its taking kept first).
    owner_stop: the owner's stop of a script one-shot while it runs."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    starts, path = f12_starts(t), t.priv / jobs.FILE
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "f12", "what": f"Look up {F12_WORD}."}
    if road == "tool_remove":
        f12_hand(t, "f12", "agent", F12_WORD)
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
        assert f12_kept(t, "f12")[0] and jobs.stamped(t.state, "f12", "r") == audience("r", FAMILY) and t.sd.read(f"{jobs.UNIT}f12.timer") is None
        out = asyncio.run(t.j.handle("", {"action": "remove", "name": "f12"}))
        assert out.get("ok") and not [d for d in out["diff"] if d.startswith("- f12")], out
    elif road == "hand_removed_synced":
        assert asyncio.run(t.j.handle("", add)).get("ok") and f12_kept(t, "f12") == (jobs.taken(t.state, "f12"), True)
        write_jobs(path, "")
        assert jobs.sync(path, t.sd, t.j.env())[0].removed == ["f12"]
    elif road == "one_shot_end":
        assert asyncio.run(t.j.handle("", add)).get("ok")
        assert jobs.run("f12", t.priv, t.state, units=t.sd, handoff=lambda p: asyncio.run(t.j.handle("", p["job"]))) == 0
        assert starts and "f12" not in jobs.load(path, now=0)[0]
    elif road == "add_taken_out":
        monkeypatch.setattr(t.sd, "check", lambda spec: "systemd does not take it here")
        out = asyncio.run(t.j.handle("", add))
        assert not out.get("ok") and "taken out of the file again" in out["error"], out
    elif road == "add_refused":
        out = asyncio.run(t.j.handle("", {**add, "tz": "Mars/Olympus"}))
        assert not out.get("ok") and "f12" not in jobs.load(path, now=0)[0], out
    else:
        assert asyncio.run(t.j.handle("", {**add, "kind": "script", "what": "sleep 600"})).get("ok") and f12_kept(t, "f12")[1]
        t.sd.active.add(f"{jobs.UNIT}f12.service")
        monkeypatch.setattr(t.sd, "stop", lambda unit: (t.sd.active.discard(unit), "")[1], raising=False)
        assert asyncio.run(t.j.handle("", {"action": "stop", "name": "f12"})).get("ok") and "f12" not in jobs.load(path, now=0)[0]
    t.room.shutdown()
    assert f12_kept(t, "f12") == ("", False), f"a taking outlived its job ({road}): generation, stamp file = {f12_kept(t, 'f12')}"
    assert jobs.stamped(t.state, "f12", "r") == ""


@pytest.mark.parametrize("whose", ["its_own_taking", "another_taking"])
def test_a_stamp_of_another_taking_of_its_name_is_read_as_none_so_a_job_set_by_hand_is_held_with_people(setup, tmp_path, monkeypatch, whose):  # noqa: F811
    """A job the owner writes into his file by hand and syncs is a new taking of its name; a stamp under the name written for
    another taking (as a road that ended nothing would leave it) is read as none: the job is unstamped, as any job set by hand,
    and its run is held in the room with people, no worker started. Its own taking's stamp is read as before (a worker started)."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    starts = f12_starts(t)
    f12_hand(t, "f12s", "agent", f"Look up {F12_HAND}.")
    assert jobs.sync(t.priv / jobs.FILE, t.sd, t.j.env())[0].added == ["f12s"] and (gen := jobs.taken(t.state, "f12s"))
    jobs.stamp(t.state, "f12s", "r", audience("r", FAMILY), gen if whose == "its_own_taking" else "0123456789abcdef")
    read = jobs.stamped(t.state, "f12s", "r")
    rc = jobs.run("f12s", t.priv, t.state, units=t.sd, handoff=lambda p: asyncio.run(t.j.handle("", p["job"])))
    run = t.s.ledger.job_runs(job="f12s")[0]
    t.room.shutdown()
    assert rc == 0
    if whose == "its_own_taking":
        assert read == audience("r", FAMILY) and run["made"] == read and [b for _, b in starts if F12_HAND in b]
    else:
        assert (read, run["made"], starts, run["delivery"]) == ("", "", [], words.JOB_HELD_UNKNOWN), (read, run["made"], starts)


@pytest.mark.parametrize("held", ["in_the_file", "left_the_file"])
def test_the_first_start_gives_a_stamp_from_before_its_names_taking_once_or_removes_it(setup, tmp_path, monkeypatch, held):  # noqa: F811
    """A stamp written before stamps kept their taking (no generation) is read for none until a start: the first start gives it
    the name's taking once, its audience as it was, when the file holds the name as a job for that room (a later start changes
    nothing), and removes it when the file does not hold the name (a run folder of it stays)."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    name = "f12old"
    if held == "in_the_file":
        f12_hand(t, name, "agent", f"Look up {F12_WORD}.")
        jobs.sync(t.priv / jobs.FILE, t.sd, t.j.env())
    (d := t.state / "jobs" / name).mkdir(parents=True, exist_ok=True)
    (d / "20991231-000000").mkdir()
    (d / "audience.json").write_text(json.dumps({"room": "r", "audience": audience("r", BOTH)}))   # as it was written before
    assert jobs.stamped(t.state, name, "r") == ""
    t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    first = (jobs.stamped(t.state, name, "r"), f12_kept(t, name))
    t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    t.room.shutdown()
    assert (jobs.stamped(t.state, name, "r"), f12_kept(t, name)) == first and (d / "20991231-000000").is_dir()
    if held == "in_the_file":
        kept = json.loads((d / "audience.json").read_text())
        assert first[0] == audience("r", BOTH) and kept["generation"] == jobs.taken(t.state, name) != "", (first, kept)
    else:
        assert first == ("", ("", False)), f"a stamp from before outlived its name's leaving the file: {first}"


@pytest.mark.parametrize("case", ["own_taking", "set_again"])
def test_a_one_shots_end_takes_its_own_taking_out_of_the_file_alone(setup, tmp_path, monkeypatch, case):  # noqa: F811
    """A one-shot's run ends: its job leaves the file (its taking ended) only while the name's taking is the run's own. Set again
    for B(11,22) inside the run's hand-off, the new taking's job, its timer, its generation and its stamp stay as they are."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    f12_starts(t)
    add = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "name": "f12o", "what": f"Look up {F12_WORD}."}
    assert asyncio.run(t.j.handle("", add)).get("ok")
    seen = {}

    def handoff(payload):
        if case == "set_again":
            assert asyncio.run(t.j.handle("", {"action": "remove", "name": "f12o"})).get("ok")
            change(t.conf, BOTH)
            assert asyncio.run(t.j.handle("", {**add, "when": "2099-01-04 10:00", "what": f"Look up {F12_HAND}."})).get("ok")
            seen["kept"] = f12_kept(t, "f12o")
        return asyncio.run(t.j.handle("", payload["job"]))
    assert jobs.run("f12o", t.priv, t.state, units=t.sd, handoff=handoff) == 0
    job, timer = jobs.load(t.priv / jobs.FILE, now=0)[0].get("f12o"), f"{jobs.UNIT}f12o.timer"
    t.room.shutdown()
    if case == "own_taking":
        assert (job, f12_kept(t, "f12o"), t.sd.read(timer)) == (None, ("", False), None)
    else:
        assert job is not None and F12_HAND in job.payload and t.sd.read(timer) and t.sd.enabled.get(timer)
        assert f12_kept(t, "f12o") == seen["kept"] and jobs.stamped(t.state, "f12o", "r") == audience("r", BOTH)


def test_a_note_set_again_by_hand_under_a_reused_name_is_neither_listed_nor_told_to_a_session_made_for_its_earlier_taking(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """H4: a session made for A(11) adds a note; the owner takes it out of his file by hand while its units are gone too (a road
    that ended nothing: its stamp stays under the name), then writes a note of the same name by hand with his own words and
    syncs (a new taking). The room still answers A(11): its session made for A(11) is not shown the owner's note in its list
    and is told only the note's held line at its time, no word of the owner's."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    path = t.priv / jobs.FILE

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add("f12n", NOTE_WORD))).get("ok") and jobs.stamped(t.state, "f12n", "r") == audience("r", FAMILY)
        listed = (await t.j.notes("r", {"action": "list"}))
        write_jobs(path, "")                                          # the owner's hand; its units gone with it, no sync
        for unit in (f"{jobs.UNIT}f12n.timer", f"{jobs.UNIT}f12n.service"):
            (t.sd.folder / unit).unlink()
        f12_hand(t, "f12n", "note", f"Say {F12_HAND} now.")
        assert jobs.sync(path, t.sd, t.j.env())[0].added == ["f12n"]
        return listed, await t.j.notes("r", {"action": "list"}), await due(t, "f12n")
    before, after, (rc, run) = asyncio.run(go())
    t.room.shutdown()
    names = lambda out: {x for x in json.dumps(out).replace('"', " ").split() if x.startswith("f12n")}  # noqa: E731
    assert names(before) and not names(after), f"the owner's note set by hand is listed to a session made for A(11): {after}"
    assert rc == 0 and not word_in(t, F12_HAND), "the owner's note set by hand was told to a session made for A(11)"
    assert (run["made"], run["delivery"]) == ("", words.JOB_HELD_UNKNOWN) and [x for _, m, x in t.sends if words.NOTE_HELD in x]


@pytest.mark.parametrize("conf", [{}, FAMILY], ids=["owner_room", "family_room"])
def test_a_run_in_flight_at_the_first_start_whose_name_holds_another_kind_for_its_room_is_given_no_stamp(setup, tmp_path, conf):  # noqa: F811
    """A script's run made before runs kept who they were made for (its row as the runner wrote it then), still going at the
    first start of this version, its name now held in the file by a NOTE for the same room (stamped at that start): the
    start gives the run no stamp and no taking, never the note's, so its output posts only where its room answers the owner
    alone. (Fix 10's B63 cut also drops this kind check; its own case, a name that left the file, keeps no stamp to read.)"""
    t = script_room(setup, tmp_path, conf=conf)
    write_jobs(t.priv / "jobs.toml", jobs.block("kinded", jobs.fields_for("note", "2099-01-03 10:00", "Say hello.", "r", "UTC")))
    (folder := t.state / "jobs" / "kinded" / "before").mkdir(parents=True)
    now = time.time()
    rid = t.s.ledger.job_run_add(job="kinded", kind="script", room="r", unit=f"{jobs.UNIT}kinded", planned=now, fired=now,
                                 folder=str(folder))
    j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, t.j.channels, t.j.room_confs, {}, t.w, units=t.sd, people=people_of(t.j.room_confs))
    assert jobs.stamped(t.state, "kinded", "r") == audience("r", conf)          # the note's, given at this start
    given = t.s.ledger.job_run_get(rid)
    out = asyncio.run(j.handle("", {"action": "result", "name": "kinded", "run": rid, "exit": 0, "timed_out": False,
                                    "output": f"{GONE_WORD}\n", "stderr_tail": ""}))
    run, posted = t.s.ledger.job_run_get(rid), [x for _, x, _ in t.rec.sent if GONE_WORD in x]
    assert out["ok"] and (given["made"], given["generation"]) == ("", ""), (given["made"], given["generation"])
    if conf:
        assert (posted, run["delivery"]) == ([], words.JOB_HELD_UNKNOWN)
    else:
        assert posted and run["delivery"] == "delivered"

# Each comparison of a job's road, with a case only it catches (made-up rooms, people and words).
OTHER_WORD, WATCH_WORD, AGENT_WORD, TRANSCRIPT_WORD ="dunmarsh-4419", "brackenlow-6203", "thistlecombe-1187", "sallowmere-2290"


def note_add(name, word):
    return {"action": "add", "name": name, "kind": "note", "when": "2099-01-03 10:00", "what": f"Say {word} now."}


def test_a_note_is_held_at_its_tell_when_the_people_changed_before_it_was_due_its_own_line_alone(setup, tmp_path, monkeypatch):  # noqa: F811
    """The tell's comparison (Jobs.tell): the turn it asks holds the note's held line alone, no word of the message, and the
    run reads held from the tell on; the message stays in the run's folder for the owner."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    asked, ask = [], t.w.ask
    monkeypatch.setattr(t.w, "ask", lambda room, msg: (asked.append((msg.text, msg.made, t.s.ledger.job_runs(job="kept")[0]["delivery"])),
                                                       ask(room, msg))[1])

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add("kept", NOTE_WORD))).get("ok")
        change(t.conf, BOTH)                      # 22 added before the note is due
        return await due(t, "kept")
    rc, run = asyncio.run(go())
    t.room.shutdown()
    assert rc == 0 and asked == [(words.NOTE_HELD, "", words.JOB_HELD)]
    assert not word_in(t, NOTE_WORD) and [x for _, m, x in t.sends if words.NOTE_HELD in x and m == audience("r", BOTH)]
    assert (run["delivery"], run["result"], bool(run["ended"])) == (words.JOB_HELD, "note", True)
    assert NOTE_WORD in (Path(run["folder"]) / "message").read_text()       # kept for the owner


def test_a_note_told_while_its_room_answered_its_stamp_is_held_at_the_write_when_the_people_change_before_it(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """The room's write (room.py): the tell found the room answering the note's stamp and asked its turn with `made`; 22 is
    added before the room takes it, so the run starts a session made for B and the write puts the note's own line in its place."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    submit = t.room.submit

    def submitting(msg):
        if msg.id.startswith("note-"):
            change(t.conf, BOTH)                  # after the tell's comparison, before the room's write
        return submit(msg)
    monkeypatch.setattr(t.room, "submit", submitting)

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add("late", NOTE_WORD))).get("ok")
        return await due(t, "late")
    rc, run = asyncio.run(go())
    t.room.shutdown()
    assert rc == 0 and not word_in(t, NOTE_WORD)
    assert [x for _, m, x in t.sends if words.NOTE_HELD in x and m == audience("r", BOTH)] and run["delivery"] == words.JOB_HELD


def test_a_note_a_session_made_for_a_adds_after_the_people_changed_inside_its_turn_is_set_for_a_and_held(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """The tool's stamp is the calling session's (Workers.calling), never who the room answers at the call."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)

    async def go():
        t.w.begin(asyncio.get_running_loop())
        change(t.conf, BOTH)                      # 22 added inside the turn of the session made for A, still the live one
        assert (await t.j.notes("r", note_add("inside", NOTE_WORD))).get("ok")
        return jobs.stamped(t.state, "inside", "r"), await due(t, "inside")
    made, (rc, run) = asyncio.run(go())
    t.room.shutdown()
    assert made == audience("r", FAMILY) and rc == 0
    assert run["delivery"] == words.JOB_HELD and not word_in(t, NOTE_WORD)


def test_a_note_from_the_command_line_for_a_room_with_people_is_told_while_they_are_as_at_the_add_and_held_after(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """`yerk schedule add` sets its job for who the room answers by rooms.toml as it reads it, with no daemon."""
    from yerk_ai import cli
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    monkeypatch.setattr(jobs, "Systemd", lambda: t.sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC", **FAMILY}})

    def add(name, word):
        assert cli.main(["schedule", "add", name, "--kind", "note", "--when", "2099-01-03 10:00", "--what", f"Say {word}.",
                         "--room", "r", "--private", str(t.priv), "--state", str(t.state)]) == 0

    async def go():
        t.w.begin(asyncio.get_running_loop())
        await asyncio.to_thread(add, "cli-one", NOTE_WORD)
        one = await due(t, "cli-one")
        await asyncio.to_thread(add, "cli-two", OTHER_WORD)
        change(t.conf, BOTH)                      # one person added after the add
        return one, await due(t, "cli-two")
    (rc1, one), (rc2, two) = asyncio.run(go())
    t.room.shutdown()
    assert (rc1, rc2, one["delivery"], two["delivery"]) == (0, 0, "delivered", words.JOB_HELD)
    assert word_in(t, NOTE_WORD, made=audience("r", FAMILY)) and not word_in(t, OTHER_WORD)


def test_a_made_or_audience_key_in_the_schedule_request_changes_nothing(setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    B = audience("r", BOTH)

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", {**note_add("asked", NOTE_WORD), "made": B, "audience": B})).get("ok")
        made = jobs.stamped(t.state, "asked", "r")
        change(t.conf, BOTH)
        return made, await due(t, "asked")
    made, (rc, run) = asyncio.run(go())
    t.room.shutdown()
    assert made == audience("r", FAMILY) and run["delivery"] == words.JOB_HELD and not word_in(t, NOTE_WORD)


def test_a_watchs_finding_across_an_owner_rooms_switch_to_family_is_held_its_output_kept(setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, {})

    async def go():
        t.w.begin(asyncio.get_running_loop())
        out = await t.j.handle("r", {"action": "add", "name": "pond-watch", "kind": "script", "deliver": "tell", "when": "*:0/30",
                                     "what": f"echo {WATCH_WORD}"})
        assert out.get("ok"), out
        change(t.conf, FAMILY)                    # the owner room switched to family (rooms.toml, read at a restart)
        return await due(t, "pond-watch")
    rc, run = asyncio.run(go())
    t.room.shutdown()
    assert rc == 0 and not word_in(t, WATCH_WORD) and [x for _, _, x in t.sends if words.FOUND_HELD in x]
    assert run["delivery"] == words.JOB_HELD and WATCH_WORD in (Path(run["folder"]) / "stdout").read_text()


class Said:
    def __init__(self):
        self.lines = []

    async def notify(self, room, line):
        self.lines.append((room, line))
        return [f"m{len(self.lines)}"]


def test_an_agent_job_across_a_change_starts_no_worker_and_only_the_owner_is_told(setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    machine, here = Said(), Said()
    t.j.channels.update({"r": here, "m": machine})
    t.j.room_confs["m"] = {"role": "machine"}
    agent = {"action": "add", "room": "r", "kind": "agent", "when": "2099-01-03 10:00", "what": f"Look up {AGENT_WORD}."}

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.handle("", {**agent, "name": "look-job"})).get("ok")
        assert (await t.j.handle("", {**agent, "name": "look-two"})).get("ok")
        n = len(t.sends)
        change(t.conf, BOTH)
        first = await due(t, "look-job")
        del t.j.room_confs["m"], t.j.channels["m"]    # no machine room and no ops_room: the owner's road is no room with people
        return n, first, await due(t, "look-two")
    n, (rc, run), (rc2, two) = asyncio.run(go())
    t.room.shutdown()
    assert (rc, rc2) == (0, 0) and len(t.sends) == n and not word_in(t, AGENT_WORD)
    for r in (run, two):
        assert (r["result"], r["delivery"], r["worker"]) == ("did not start", words.JOB_HELD, None)
    assert not [w for w in t.s.ledger.workers(limit=50) if w.get("job") in ("look-job", "look-two")]
    assert machine.lines == [("m", words.JOB_HELD_LINE.format(name="look-job", room="r"))] and here.lines == []


@pytest.mark.parametrize("changed", [False, True], ids=["unchanged", "changed"])
def test_the_transcripts_turn_goes_only_to_a_session_made_for_who_its_calling_session_was_made_for(tmp_path, monkeypatch, changed):
    from fake_channel import ConsoleChannel

    from yerk_ai import transcripts
    from yerk_ai.config import EXAMPLE_PRIVATE
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    conf = y.room_confs["example-room"]
    videos = [{"id": "1", "url": "https://www.example.com/v/1", "title": "", "seconds": 60.0}]
    monkeypatch.setattr(transcripts, "listing", lambda url, most, accounts: {"ok": True, "name": TRANSCRIPT_WORD, "videos": videos})
    monkeypatch.setattr(transcripts, "engine", lambda *keys: ("groq", "placeholder"))

    def run(*a, **k):                             # the run, off the loop: the room switched to family with 11 meanwhile
        if changed:
            conf.update(privacy="family", people=[11])
        return {"ok": True, "folder": "f", "all": "a", "videos": 1, "before": 0, "captions": 1, "heard": 0, "failed": [], "speed": 1.0,
                "check": "", "usd": 0.0, "engine": "groq", "left": 0, "wall": ""}
    monkeypatch.setattr(transcripts, "run", run)
    asked = []
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: asked.append((room, msg.text, msg.made, msg.held, msg.card)))

    async def go():
        assert (await y.tool_transcripts("example-room", "https://www.example.com/profile", [], False, 1))["ok"]
        until = time.monotonic() + 20                     # a deadline: what the call left running that never settles
        while y.later:                                    # fails here, named, never a wait without end
            if time.monotonic() > until:
                pytest.fail(f"{len(y.later)} task(s) the transcripts call left were not done in 20 s")
            await asyncio.wait(list(y.later), timeout=max(0.01, until - time.monotonic()))
    asyncio.run(go())
    if changed:
        assert asked == [("example-room", words.TRANSCRIPTS_HELD, "", words.TRANSCRIPTS_HELD, True)]      # a line owed: its card too
    else:
        assert len(asked) == 1 and TRANSCRIPT_WORD in asked[0][1] and asked[0][2:] == (OWNER_AUDIENCE, words.TRANSCRIPTS_HELD, False)


def test_a_note_from_before_the_stamp_is_stamped_once_at_the_first_start_told_after_and_held_after_a_later_change(
        setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    write_jobs(t.priv / "jobs.toml", f'[jobs.daily]\nkind = "note"\nschedule = "*-*-* 10:00"\ntz = "UTC"\nroom = "r"\n'
                                     f'message = "Say {NOTE_WORD} today."\n')
    assert not jobs.stamped(t.state, "daily", "r")       # from before the stamp: none kept

    def start():
        return jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))

    async def go():
        t.w.begin(asyncio.get_running_loop())
        t.j = start()                             # the first start of this version: stamped once, with who the room answers then
        one = await due(t, "daily")
        t.j = start()                             # a restart, nothing changed: the stamp kept, never taken again
        two = await due(t, "daily")
        change(t.conf, BOTH)                      # 22 added later
        return one, two, await due(t, "daily")
    (_, one), (_, two), (_, three) = asyncio.run(go())
    t.room.shutdown()
    assert not word_in(t, NOTE_WORD, made=audience("r", BOTH)), "a note set for A told to the session made for B"
    assert (one["delivery"], two["delivery"], three["delivery"]) == ("delivered", "delivered", words.JOB_HELD)
    assert len(word_in(t, NOTE_WORD, made=audience("r", FAMILY))) == 2
    assert jobs.stamped(t.state, "daily", "r") == audience("r", FAMILY)


def test_a_note_waiting_when_the_daemon_stopped_is_told_at_the_next_start_only_while_its_room_answers_its_stamp(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """The restart's re-tell (Jobs.reattach): a note whose turn was still waiting when the daemon stopped is compared again at
    the next start, with the stamp it was set with."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.room.last_human = time.time()               # a person just spoke: the told turn waits for the room to be idle

    async def go():
        loop = asyncio.get_running_loop()
        t.w.begin(loop)
        assert (await t.j.notes("r", note_add("waits", NOTE_WORD))).get("ok")
        handoff = lambda p: asyncio.run_coroutine_threadsafe(t.j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert await asyncio.to_thread(jobs.run, "waits", t.priv, t.state, t.sd, handoff) == 0
        waiting = t.s.ledger.job_runs(job="waits")[0]["delivery"]
        t.w.waiting.pop("r", None)                # the daemon stopped: the turn it held went with it
        change(t.conf, BOTH)                      # 22 added (rooms.toml, read at the restart)
        t.room.last_human = time.time() - 600
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
        await t.j.reattach()                      # the next start
        await asyncio.sleep(0.1)
        await asyncio.to_thread(quiet, t)
        return waiting, t.s.ledger.job_runs(job="waits")[0]
    waiting, run = asyncio.run(go())
    t.room.shutdown()
    assert not word_in(t, NOTE_WORD), "a note set for A told at the next start to the session made for B"
    assert waiting == jobs.WAITING and run["delivery"] == words.JOB_HELD
    assert [x for _, m, x in t.sends if words.NOTE_HELD in x and m == audience("r", BOTH)]


def test_an_owner_rooms_tool_naming_another_room_sets_its_job_for_who_that_room_answers(setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.j.room_confs["o"] = {"timezone": "UTC"}     # an owner room, which may set a job for another room

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.handle("o", {**note_add("named", NOTE_WORD), "room": "r"})).get("ok")
        return jobs.stamped(t.state, "named", "r"), await due(t, "named")
    made, (rc, run) = asyncio.run(go())
    t.room.shutdown()
    assert made == audience("r", FAMILY) and (rc, run["delivery"]) == (0, "delivered")
    assert word_in(t, NOTE_WORD, made=audience("r", FAMILY))


# The schedule tool's reads in a room that does not answer the owner, and the transcripts busy line: each comparison with a
# case only it catches (made-up rooms, people and words).
HELD_WORD, OWN_WORD, BUSY_WORD = "gorsemead-6128", "wrenhallow-3394", "lichcombe-5076"


def answered(t, mid):
    """A message answered in the room, so its live session is made for who the room answers now."""
    t.s.ledger.inbound_add(mid, "r", "c", "owner", 5)
    t.room.submit(Inbound(mid, "owner", "hello again"))
    end = time.time() + 20
    while (t.room.busy or t.room.queue) and time.time() < end:
        time.sleep(0.05)
    t.room.last_human = time.time() - 600


@pytest.mark.parametrize("set_for", ["a_before_the_change", "b_after_it"])
def test_a_session_made_for_a_lists_no_note_set_for_others_once_the_people_changed_inside_its_turn(
        setup, tmp_path, monkeypatch, set_for):  # noqa: F811
    """A note set for A is the room's no more once it answers B (who the room answers); a note set for B is not the session
    made for A's (the calling session). The next session, made for B, is shown the note set for B alone."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.j.room_confs["o"] = {"timezone": "UTC"}     # an owner room, which sets a note for room r once r answers B
    name, for_a = f"{set_for[0]}-{HELD_WORD}", set_for.startswith("a")

    async def go():
        t.w.begin(asyncio.get_running_loop())
        if for_a:
            assert (await t.j.notes("r", note_add(name, HELD_WORD))).get("ok")     # set by the session made for A
        change(t.conf, BOTH)                      # 22 added inside the turn of the session made for A, still the live one
        if not for_a:
            assert (await t.j.handle("o", {**note_add(name, HELD_WORD), "room": "r"})).get("ok")   # set for who r answers now
        listed = await t.j.notes("r", {"action": "list"})                       # the session made for A calls the tool
        await asyncio.to_thread(answered, t, "2")                               # the next message: a session made for B
        return jobs.stamped(t.state, name, "r"), listed, t.room.rp.spec.audience, await t.j.notes("r", {"action": "list"})
    made, listed, then, later = asyncio.run(go())
    t.room.shutdown()
    assert made == audience("r", FAMILY if for_a else BOTH) and then == audience("r", BOTH)
    assert listed["ok"] and HELD_WORD not in json.dumps(listed), f"listed to the session made for A: {json.dumps(listed)[:300]}"
    assert (listed["jobs"], listed["lines"]) == ([], ["jobs: none"])
    assert (HELD_WORD in json.dumps(later)) is not for_a


def test_a_note_with_no_stamp_is_neither_listed_nor_removed_in_a_room_that_answers_people(setup, tmp_path, monkeypatch):  # noqa: F811
    """A note written into the jobs file by hand after the start (no stamp until the next start) counts as the owner's."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    hand, own = f"by-hand-{HELD_WORD}", f"own-{OWN_WORD}"
    write_jobs(t.priv / "jobs.toml", f'[jobs.{hand}]\nkind = "note"\nschedule = "*-*-* 10:00"\ntz = "UTC"\nroom = "r"\n'
                                     'message = "Say hello."\n')

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add(own, OWN_WORD))).get("ok")         # its own, set by the session made for A
        return (await t.j.notes("r", {"action": "list"}), await t.j.notes("r", {"action": "remove", "name": hand}),
                await t.j.notes("r", {"action": "remove", "name": "no-such-note"}))
    listed, gone, unknown = asyncio.run(go())
    t.room.shutdown()
    assert HELD_WORD not in json.dumps(listed) and OWN_WORD in json.dumps(listed), json.dumps(listed)[:300]
    assert gone == {"ok": False, "error": f"no note {hand!r} in this room; its notes: {own}"}
    assert unknown == {"ok": False, "error": f"no note 'no-such-note' in this room; its notes: {own}"}
    assert hand in jobs.load(t.priv / "jobs.toml")[0] and jobs.stamped(t.state, hand, "r") == ""


def test_a_remove_by_a_held_notes_name_is_answered_as_an_unknown_name_and_the_note_stays_with_its_stamp(
        setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    held, own = f"held-{HELD_WORD}", f"own-{OWN_WORD}"

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add(held, HELD_WORD))).get("ok")       # set by the session made for A
        change(t.conf, BOTH)
        await asyncio.to_thread(answered, t, "2")                                # the next message: a session made for B
        assert (await t.j.notes("r", note_add(own, OWN_WORD))).get("ok")         # its own
        return (await t.j.notes("r", {"action": "remove", "name": held}),
                await t.j.notes("r", {"action": "remove", "name": "no-such-note"}))
    gone, unknown = asyncio.run(go())
    t.room.shutdown()
    assert gone == {"ok": False, "error": f"no note {held!r} in this room; its notes: {own}"}, gone
    assert unknown == {"ok": False, "error": f"no note 'no-such-note' in this room; its notes: {own}"}
    assert held in jobs.load(t.priv / "jobs.toml")[0] and jobs.stamped(t.state, held, "r") == audience("r", FAMILY)


def test_the_cap_counts_the_rooms_own_notes_and_none_held_for_others(setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.j.conf.update(room_notes=2, room_note_burst=10)

    async def go():
        t.w.begin(asyncio.get_running_loop())
        a = [await t.j.notes("r", note_add(f"a-{i}", HELD_WORD)) for i in range(3)]   # the session made for A: two, then full
        change(t.conf, BOTH)
        await asyncio.to_thread(answered, t, "2")                                    # a session made for B
        return a, [await t.j.notes("r", note_add(f"b-{i}", OWN_WORD)) for i in range(3)]
    a, b = asyncio.run(go())
    t.room.shutdown()
    full = {"ok": False, "line": words.NOTES_FULL.format(most=2)}
    assert [x.get("ok") for x in a[:2]] == [True, True] and a[2] == full
    assert [x.get("ok") for x in b[:2]] == [True, True] and b[2] == full, b
    assert {"a-0", "a-1", "b-0", "b-1"} <= set(jobs.load(t.priv / "jobs.toml")[0])


def test_an_owner_rooms_list_and_yerk_schedule_list_show_every_job_whoever_each_was_set_for(
        setup, tmp_path, monkeypatch, capsys):  # noqa: F811
    """A guard, green before this fix and after: the owner is shown every job, held and unstamped ones among them."""
    from yerk_ai import cli
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.j.room_confs["o"] = {"timezone": "UTC"}
    monkeypatch.setattr(jobs, "Systemd", lambda: t.sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC", **BOTH}, "o": {"timezone": "UTC"}})
    write_jobs(t.priv / "jobs.toml", '[jobs.by-hand]\nkind = "note"\nschedule = "*-*-* 10:00"\ntz = "UTC"\nroom = "r"\nmessage = "Hi."\n')
    every = ["by-hand", "set-for-a", "set-for-b"]

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add("set-for-a", HELD_WORD))).get("ok")
        change(t.conf, BOTH)
        assert (await t.j.handle("o", {**note_add("set-for-b", OWN_WORD), "room": "r"})).get("ok")
        return await t.j.handle("o", {"action": "list"})
    listed = asyncio.run(go())
    t.room.shutdown()
    assert sorted(r["name"] for r in listed["jobs"]) == every
    assert all(any(line.startswith(f"{n}: ") for line in listed["lines"]) for n in every), listed["lines"]
    capsys.readouterr()
    assert cli.main(["schedule", "list", "--private", str(t.priv), "--state", str(t.state)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert all(any(line.startswith(f"{n}: ") for line in printed) for n in every), printed


@pytest.mark.parametrize("phase", ["listing", "running"])
@pytest.mark.parametrize("case", ["owner_unchanged", "family_unchanged", "owner_to_family", "session_made_for_others",
                                  "people_changed_inside_its_turn"])
def test_a_second_transcripts_call_is_told_the_runs_name_and_count_only_by_who_started_it(tmp_path, monkeypatch, phase, case):
    import threading

    from fake_channel import ConsoleChannel

    from yerk_ai import transcripts
    from yerk_ai.config import EXAMPLE_PRIVATE
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    change(conf := y.room_confs["example-room"], {} if case.startswith("owner") else FAMILY)
    url = f"https://www.example.com/{BUSY_WORD}"
    videos = [{"id": str(i), "url": f"https://www.example.com/v/{i}", "title": "", "seconds": 60.0} for i in range(3)]
    started, release = threading.Event(), threading.Event()

    def held(now, out):                           # the first call's listing, or its run, held open while the second call comes
        if now == phase:
            started.set()
            release.wait(20)
        return out
    monkeypatch.setattr(transcripts, "listing", lambda u, most, accounts: held("listing", {"ok": True, "name": BUSY_WORD, "videos": videos}))
    monkeypatch.setattr(transcripts, "engine", lambda *keys: ("groq", "placeholder"))
    monkeypatch.setattr(transcripts, "run", lambda *a, **k: held("running", {
        "ok": True, "folder": "f", "all": "a", "videos": 3, "before": 0, "captions": 3, "heard": 0, "failed": [], "speed": 1.0,
        "check": "", "usd": 0.0, "engine": "groq", "left": 0, "wall": ""}))
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: None)

    async def go():
        first = asyncio.ensure_future(y.tool_transcripts("example-room", url, [], False, 3))
        until = time.monotonic() + 5                  # a deadline: a first call that never gets there fails here, named
        while not started.is_set():
            if time.monotonic() > until:
                release.set()
                pytest.fail(f"the first transcripts call never reached its held {phase} in 5 s")
            await asyncio.sleep(0.01)
        if case == "owner_to_family":
            change(conf, FAMILY)                  # the room switched while the run is going
        if case == "session_made_for_others":     # the room answers A still; the session calling now was made for B
            monkeypatch.setattr(y.workers, "calling", lambda room: audience(room, BOTH))
        if case == "people_changed_inside_its_turn":   # 22 added; the session calling now is the one made for A, still live
            change(conf, BOTH)
            monkeypatch.setattr(y.workers, "calling", lambda room: audience(room, FAMILY))
        second = await y.tool_transcripts("example-room", url, [], False, 3)
        release.set()
        out = await first
        until = time.monotonic() + 20                 # a deadline: what the first call left running that never settles
        while y.later:                                # fails here, named, never a wait without end
            if time.monotonic() > until:
                pytest.fail(f"{len(y.later)} task(s) the first transcripts call left were not done in 20 s")
            await asyncio.wait(list(y.later), timeout=max(0.01, until - time.monotonic()))
        return out, second
    first, second = asyncio.run(go())
    assert first["ok"] and not second["ok"]
    if case.endswith("unchanged"):
        name = words.TRANSCRIPTS_LISTING.format(name=url) if phase == "listing" else words.TRANSCRIPTS_RUNNING.format(name=BUSY_WORD, n=3)
        assert second == {"ok": False, "error": name}
    else:
        assert BUSY_WORD not in second["error"] and not re.search(r"\d", second["error"]), second   # no name, no count
        assert second == {"ok": False, "error": words.TRANSCRIPTS_BUSY_HELD}


def test_an_add_by_a_name_taken_outside_the_rooms_own_notes_is_said_taken_and_names_nothing(setup, tmp_path, monkeypatch):  # noqa: F811
    """A held note's name, or a note's the owner set for another room, given to an add: refused as a taken name, the job not
    named and left as it was; the room's own note's name is said as before."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.j.room_confs["o"] = {"timezone": "UTC"}
    held, own, others = f"held-{HELD_WORD}", f"own-{OWN_WORD}", "another-rooms-note"

    async def go():
        t.w.begin(asyncio.get_running_loop())
        assert (await t.j.notes("r", note_add(held, HELD_WORD))).get("ok")       # set by the session made for A
        assert (await t.j.handle("o", {**note_add(others, OTHER_WORD), "room": "o"})).get("ok")    # the owner's, for room o
        change(t.conf, BOTH)
        await asyncio.to_thread(answered, t, "2")                                # a session made for B
        assert (await t.j.notes("r", note_add(own, OWN_WORD))).get("ok")
        return [await t.j.notes("r", note_add(n, "Say something else.")) for n in (held, others, own)]
    taken, theirs, again = asyncio.run(go())
    t.room.shutdown()
    assert HELD_WORD not in json.dumps(taken), taken
    assert taken == theirs == {"ok": False, "line": words.NOTE_NAME_TAKEN}
    assert not again["ok"] and own in again["error"]      # its own note's name: said as its own, as before
    kept = jobs.load(t.priv / "jobs.toml")[0]
    assert HELD_WORD in kept[held].payload and OTHER_WORD in kept[others].payload
    assert jobs.stamped(t.state, held, "r") == audience("r", FAMILY)


def test_the_add_rate_counts_the_adds_of_sessions_made_for_who_calls_now_alone(setup, tmp_path, monkeypatch):  # noqa: F811
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.j.conf.update(room_note_burst=2)

    async def go():
        t.w.begin(asyncio.get_running_loop())
        a = [await t.j.notes("r", note_add(f"a-{i}", HELD_WORD)) for i in range(3)]    # the session made for A: two, then wait
        change(t.conf, BOTH)
        await asyncio.to_thread(answered, t, "2")                                     # a session made for B
        return a, [await t.j.notes("r", note_add(f"b-{i}", OWN_WORD)) for i in range(3)]
    a, b = asyncio.run(go())
    t.room.shutdown()
    assert [x.get("ok") for x in a] == [True, True, False] and a[2]["line"].startswith("not scheduled: 2 notes per 5 min here\n")
    assert [x.get("ok") for x in b] == [True, True, False], b
    assert b[2]["line"].startswith("not scheduled: 2 notes per 5 min here\n")


# The runner's own posts (Jobs.post, alert, edit) reach a room's channel only through its one gate (Jobs.reaches, by way of
# Jobs._channel): the room answers the owner alone, or the job's stamp for it answers who it answers at the post. Each test
# has a case only its own part catches. Every room, person and word here is made up.
HELD_WORD, LATE_WORD, FAM_WORD = "wrenmoor-5163", "gillyfen-2748", "hobcastle-3391"


class Edits(Rec):
    """A room's channel that can edit its posts (the alert streak's edit), each edit kept."""

    def __init__(self):
        super().__init__()
        self.edits = []

    async def edit_post(self, room, mid, text):
        self.edits.append((room, mid, text))


def script_room(s, tmp_path, conf=None, machine=False, chan=None):
    """A Jobs on the worker fixture with room `r` (its conf the one dict the daemon's Room and Jobs both read, as there), and
    with `machine` a machine room `m` of its own; nothing stamped yet."""
    rec, room = chan or Rec(), s.room()
    room.conf.update({"model": "m", "timezone": "UTC", **(conf or {})})
    channels, confs = {"r": rec}, {"r": room.conf}
    if machine:
        channels["m"], confs["m"] = Rec(), {"model": "m", "timezone": "UTC", "role": "machine"}
    j, w, sd, priv, state = manager(s, tmp_path, {"r": room}, channels, room_confs=confs)
    s.ledger.__init__(state / "ledger.sqlite")          # the runner opens the ledger at <state>/ledger.sqlite
    j.ledger = w.ledger = s.ledger
    return SimpleNamespace(s=s, j=j, w=w, sd=sd, priv=priv, state=state, rec=rec, room=room, m=channels.get("m"))


def script_job(t, name, command, stamp=True):
    write_jobs(t.priv / "jobs.toml", f'[jobs.{name}]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "{command}"\n')
    if stamp:
        t.j.stamp_all()                                  # the start's stamp: who the room answers then
    jobs.sync(t.priv / "jobs.toml", t.sd, ENV)


def run_script(t, name):
    handoff = lambda payload: asyncio.run(t.j.handle("", payload["job"]))  # noqa: E731  (the daemon's /control)
    rc = jobs.run(name, t.priv, t.state, units=t.sd, handoff=handoff)
    return rc, t.s.ledger.job_runs(job=name)[0]


@pytest.mark.parametrize("machine", [True, False], ids=["machine_room", "no_machine_room"])
def test_a_held_script_output_posts_nothing_its_run_reads_held_and_the_owner_is_told_only_in_an_owner_room(setup, tmp_path, machine):  # noqa: F811
    t = script_room(setup, tmp_path, machine=machine)
    script_job(t, "held-out", f"echo {HELD_WORD}")       # set while the room answers the owner
    change(t.room.conf, FAMILY)
    rc, run = run_script(t, "held-out")
    assert rc == 0 and (t.rec.sent, t.rec.notified) == ([], [])
    assert (run["result"], run["delivery"]) == ("output", words.JOB_HELD)
    assert HELD_WORD in (Path(run["folder"]) / "stdout").read_text()       # kept for the owner in the run's folder
    if machine:
        assert t.m.notified == [("m", words.JOB_OUTPUT_HELD_LINE.format(name="held-out", room="r"))] and t.m.sent == []


@pytest.mark.parametrize("machine", [True, False], ids=["machine_room", "no_machine_room"])
def test_a_late_script_output_is_held_the_same_nothing_posted_and_the_owner_told_only_in_an_owner_room(setup, tmp_path, machine):  # noqa: F811
    t = script_room(setup, tmp_path, machine=machine)
    script_job(t, "late-out", f"echo {LATE_WORD}")

    def down(payload):
        raise OSError("connection refused")
    assert jobs.run("late-out", t.priv, t.state, units=t.sd, handoff=down) == 1    # it ran while no daemon was up
    change(t.room.conf, FAMILY)                          # the next start reads the room as family with person 11
    j2 = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, t.j.channels, t.j.room_confs, {}, t.w, units=t.sd, people=people_of(t.j.room_confs))
    asyncio.run(j2.reattach())
    run, = t.s.ledger.job_runs(job="late-out")
    assert (t.rec.sent, t.rec.notified) == ([], []) and run["delivery"] == words.JOB_HELD
    assert LATE_WORD in (Path(run["folder"]) / "stdout").read_text()
    if machine:
        assert t.m.notified == [("m", words.JOB_OUTPUT_HELD_LINE.format(name="late-out", room="r"))] and t.m.sent == []


@pytest.mark.parametrize("machine", [True, False], ids=["machine_room", "no_machine_room"])
def test_a_failed_runs_alert_is_held_from_the_jobs_own_room_once_it_answers_others_and_said_in_the_machine_room_as_before(
        setup, tmp_path, machine):  # noqa: F811
    t = script_room(setup, tmp_path, machine=machine)
    script_job(t, "fails-here", "exit 3")
    change(t.room.conf, FAMILY)
    rc, run = run_script(t, "fails-here")
    line = words.job_line("fails-here", "failed", result="exit-code")
    assert rc == 1 and (run["result"], run["delivery"]) == ("exit 3", "alert") and t.rec.notified == []
    assert t.m.notified == [("m", line)] if machine else run["message_ids"] == ""


@pytest.mark.parametrize("case", ["control", "owner_to_family"])
def test_a_streak_edit_of_an_alert_post_in_a_room_that_answers_others_now_leaves_it_and_posts_nothing_there(setup, tmp_path, case):  # noqa: F811
    t = script_room(setup, tmp_path, chan=Edits())       # no machine room: the alerts land in the job's own room
    script_job(t, "fails-twice", "exit 3")
    rc1, one = run_script(t, "fails-twice")              # alerted while the room answers the owner
    if case == "owner_to_family":
        change(t.room.conf, FAMILY)
    rc2, two = run_script(t, "fails-twice")              # the same failure again: its post edited, or posted anew
    assert (rc1, rc2, len(t.rec.notified), one["message_ids"]) == (1, 1, 1, "n1")
    if case == "control":
        assert [(r, m) for r, m, _ in t.rec.edits] == [("r", "n1")] and two["message_ids"] == "n1"
    else:
        assert t.rec.edits == [] and t.rec.sent == [] and two["message_ids"] == ""


@pytest.mark.parametrize("case", ["control", "owner_to_family"])
def test_an_ok_again_edit_of_an_alert_post_in_a_room_that_answers_others_now_leaves_it_untouched(setup, tmp_path, case):  # noqa: F811
    t = script_room(setup, tmp_path, chan=Edits())
    script_job(t, "comes-back", "test -e ../mended")    # fails until what it checks is mended (beside its run folders)
    rc1, _ = run_script(t, "comes-back")                 # alerted while the room answers the owner
    (t.state / "jobs" / "comes-back" / "mended").touch()     # mended by hand outside the job; its content, taking and stamp kept
    if case == "owner_to_family":
        change(t.room.conf, FAMILY)
    rc2, two = run_script(t, "comes-back")               # a good run: the alert post said ok again, or left
    assert (rc1, rc2, len(t.rec.notified), t.rec.sent, two["result"]) == (1, 0, 1, [], "nothing")
    if case == "control":
        assert [(r, m, x.split(" ", 1)[1].startswith("job comes-back is ok again")) for r, m, x in t.rec.edits] == [("r", "n1", True)]
    else:
        assert t.rec.edits == []


@pytest.mark.parametrize("conf", [{}, FAMILY], ids=["owner_room", "family_room"])
def test_an_unstamped_script_job_posts_in_an_owner_room_and_is_held_in_a_room_with_people(setup, tmp_path, conf):  # noqa: F811
    t = script_room(setup, tmp_path, conf=conf)
    script_job(t, "by-hand", f"echo {HELD_WORD}", stamp=False)   # written in by hand after the start: no stamp kept
    rc, run = run_script(t, "by-hand")
    assert rc == 0 and jobs.stamped(t.state, "by-hand", "r") == ""
    if conf:
        assert (t.rec.sent, t.rec.notified, run["delivery"]) == ([], [], words.JOB_HELD_UNKNOWN)
    else:
        assert [x for _, x, _ in t.rec.sent if HELD_WORD in x] and run["delivery"] == "delivered"


def test_a_script_job_the_command_line_set_for_a_family_room_posts_there_while_it_answers_them_and_is_held_after(
        setup, tmp_path, monkeypatch):  # noqa: F811
    from yerk_ai import cli
    t = script_room(setup, tmp_path, conf=FAMILY)
    monkeypatch.setattr(jobs, "Systemd", lambda: t.sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC", **FAMILY}})
    assert cli.main(["schedule", "add", "fam-job", "--kind", "script", "--when", "*:00", "--what", f"echo {FAM_WORD}",
                     "--room", "r", "--private", str(t.priv), "--state", str(t.state)]) == 0
    assert jobs.stamped(t.state, "fam-job", "r") == audience("r", FAMILY)     # set for the family, with no daemon
    rc1, one = run_script(t, "fam-job")
    change(t.room.conf, BOTH)                            # one person added after
    rc2, two = run_script(t, "fam-job")
    assert (rc1, rc2, one["delivery"], two["delivery"]) == (0, 0, "delivered", words.JOB_HELD)
    assert len([x for _, x, _ in t.rec.sent if FAM_WORD in x]) == 1 and t.rec.notified == []


def test_no_function_of_jobs_py_but_its_one_accessor_reaches_a_rooms_channel():
    """jobs.py read with ast: `self.channels` is read by the accessor (Jobs._channel) alone, set in Jobs.__init__ and
    otherwise asked only whether a room's name is in it; a channel's send, notify or edit is named only in post, alert and
    edit, and each of them takes its channel from the accessor. So no new way of the runner's reaches a room around the gate."""
    import ast
    tree = ast.parse(Path(jobs.__file__).read_text())
    parent = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}

    def where(n):
        while n in parent and not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = parent[n]
        return getattr(n, "name", "<module>")
    around, sends, takes = [], set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and n.attr == "channels" or isinstance(n, ast.Constant) and n.value == "channels":
            p, f = parent[n], where(n)
            named = isinstance(p, ast.Compare) and n in p.comparators and all(isinstance(o, (ast.In, ast.NotIn)) for o in p.ops)
            if not (f == "_channel" or named or f == "__init__" and isinstance(getattr(n, "ctx", None), ast.Store)):
                around.append(f"{f} :{n.lineno}")
        if isinstance(n, ast.Attribute) and n.attr in ("send_text", "notify", "edit_post") or \
                isinstance(n, ast.Constant) and n.value in ("send_text", "notify", "edit_post"):
            sends.add(where(n))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "_channel":
            takes.add(where(n))
    assert not around, f"jobs.py reaches a room's channel around the gate's accessor: {around}"
    assert sends <= {"post", "alert", "edit"} <= takes, f"sent from {sorted(sends)}; the accessor taken by {sorted(takes)}"


# A run carries what it was made with (jobs.run keeps its job's stamp for its room, its room and its delivery in the run's own
# row, once), and no road after its making reads a name for it: a name can change hands while a run goes. Each test has a
# case only its own part catches. Every room, person and word here is made up.
ALERT_W12_WORD, LATE_W12_WORD, CARRIED_WORD, GONE_WORD, ROUTED_WORD = (
    "pebblemoor-2817", "rushwick-6034", "tansyford-1752", "corriedale-4408", "hazelmere-3926")
MAKING_WORD = "brindleton-5179"                    # made up: a word only the owner's script of the making's test prints


def taken_while_it_runs(t, name, then=None):
    """A handoff for jobs.run: while the run went, the owner removed its job, the room became family with 11 and a session made
    for A added a note under the freed name (Jobs.notes, as daemon.tool_schedule routes a room that is not the owner's);
    then the run's end goes to the daemon, or `then` (a daemon that is down)."""
    def handoff(payload):
        assert asyncio.run(t.j.handle("", {"action": "remove", "name": name})).get("ok")
        change(t.room.conf, FAMILY)
        assert asyncio.run(t.j.notes("r", note_add(name, OTHER_WORD))).get("ok")
        assert jobs.stamped(t.state, name, "r") == audience("r", FAMILY)    # the name re-stamped: the road driven
        return then(payload) if then else asyncio.run(t.j.handle("", payload["job"]))
    return handoff


def test_a_failed_runs_alert_is_held_when_a_note_took_its_jobs_name_while_it_ran_and_no_machine_room(setup, tmp_path):  # noqa: F811
    """The run's failure alert (failed, alert): with no machine room and no ops_room it goes to the run's own room, by the
    stamp the run was made with, never by the note now under its name."""
    t = script_room(setup, tmp_path)
    script_job(t, "fails-w12", f"echo {ALERT_W12_WORD}; exit 3")     # the owner's, stamped for the owner
    rc = jobs.run("fails-w12", t.priv, t.state, units=t.sd, handoff=taken_while_it_runs(t, "fails-w12"))
    run = next(r for r in t.s.ledger.job_runs(job="fails-w12") if r["kind"] == "script")
    assert t.rec.notified == [] and t.rec.sent == []
    assert (rc, run["result"], run["delivery"], run["message_ids"]) == (1, "exit 3", "alert", "")


def test_a_late_post_after_a_restart_is_held_when_a_note_took_the_runs_name_while_it_ran(setup, tmp_path):  # noqa: F811
    """The late post (reattach): the daemon stopped before the run ended; the next start posts nothing of it there, by the
    run's own stamp (the owner's), and the output stays in the run's folder."""
    t = script_room(setup, tmp_path)
    script_job(t, "late-w12", f"echo {LATE_W12_WORD}")

    def down(payload):
        raise OSError("connection refused")
    assert jobs.run("late-w12", t.priv, t.state, units=t.sd, handoff=taken_while_it_runs(t, "late-w12", down)) == 1
    j2 = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, t.j.channels, t.j.room_confs, {}, t.w, units=t.sd, people=people_of(t.j.room_confs))
    asyncio.run(j2.reattach())                           # the next start
    run = next(r for r in t.s.ledger.job_runs(job="late-w12") if r["kind"] == "script")
    assert [x for _, x, _ in t.rec.sent if LATE_W12_WORD in x] == [] and t.rec.notified == []
    assert run["delivery"] == words.JOB_HELD and LATE_W12_WORD in (Path(run["folder"]) / "stdout").read_text()


def test_a_notes_retell_after_a_restart_goes_by_its_own_stamp_when_a_later_note_took_its_name(setup, tmp_path, monkeypatch):  # noqa: F811
    """The restart's re-tell (reattach to tell): a note set by the session made for A comes due while a person speaks (its turn
    waits) and leaves the file; the daemon stops; 22 is added, and the room's new session, made for B, adds its own note under
    the freed name. The next start tells the old note by the stamp its run was made with: held, its own line alone."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.room.last_human = time.time()               # a person just spoke: the told turn waits for the room to be idle

    async def go():
        loop = asyncio.get_running_loop()
        t.w.begin(loop)
        assert (await t.j.notes("r", note_add("retold", NOTE_WORD))).get("ok")
        handoff = lambda p: asyncio.run_coroutine_threadsafe(t.j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert await asyncio.to_thread(jobs.run, "retold", t.priv, t.state, t.sd, handoff) == 0
        t.w.waiting.pop("r", None)                # the daemon stopped: the turn it held went with it
        change(t.conf, BOTH)                      # 22 added
        t.s.ledger.inbound_add("2", "r", "c", "p22", 5)
        t.room.submit(Inbound("2", "p22", "hello"))   # the room's next message: its new session, made for B
        await asyncio.to_thread(quiet, t)
        assert (await t.j.notes("r", note_add("retold", OTHER_WORD))).get("ok")
        t.room.last_human = time.time() - 600
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
        await t.j.reattach()                      # the next start
        await asyncio.sleep(0.1)
        await asyncio.to_thread(quiet, t)
        return t.s.ledger.job_runs(job="retold")
    runs = asyncio.run(go())
    t.room.shutdown()
    assert jobs.stamped(t.state, "retold", "r") == audience("r", BOTH)      # the name re-stamped for B: the road driven
    assert not word_in(t, NOTE_WORD, made=audience("r", BOTH)), "the old note told to the session made for B"
    assert [r["delivery"] for r in runs] == [words.JOB_HELD]
    assert [x for _, m, x in t.sends if words.NOTE_HELD in x and m == audience("r", BOTH)]


@pytest.mark.parametrize("case", ["streak", "ok_again"])
def test_an_alert_post_is_edited_only_by_the_stamp_of_the_run_that_made_it_never_by_its_name(setup, tmp_path, case):  # noqa: F811
    """The streak edit and the ok-again edit (edit): an owner room's script job fails, its alert posted there; the room becomes
    family with 11 and the owner sets the job again (stamped for A). Its next run, failing the same way or ending well, does
    not edit the post the owner's run made; a failure is posted anew, by its own run's stamp."""
    t = script_room(setup, tmp_path, chan=Edits())       # no machine room: the alerts land in the job's own room
    script_job(t, "flaky-w12", "exit 3")
    rc1, one = run_script(t, "flaky-w12")                # alerted while the room answers the owner
    change(t.room.conf, FAMILY)
    assert asyncio.run(t.j.handle("", {"action": "remove", "name": "flaky-w12"})).get("ok")
    again = {"action": "add", "name": "flaky-w12", "kind": "script", "when": "*:00", "room": "r",
             "what": "exit 3" if case == "streak" else "true"}
    assert asyncio.run(t.j.handle("", again)).get("ok") and jobs.stamped(t.state, "flaky-w12", "r") == audience("r", FAMILY)
    rc2, two = run_script(t, "flaky-w12")
    assert (rc1, one["message_ids"], t.rec.edits) == (1, "n1", [])
    if case == "streak":
        assert rc2 == 1 and len(t.rec.notified) == 2 and two["message_ids"] == "n2"    # posted anew, by its own run's stamp
    else:
        assert rc2 == 0 and len(t.rec.notified) == 1


@pytest.mark.parametrize("case", ["answers_a", "readded_for_b"])
def test_a_run_in_flight_at_the_first_start_is_stamped_once_from_its_name_and_never_again(setup, tmp_path, case):  # noqa: F811
    """A run made before runs kept who they were made for (its row as the runner wrote it then), still going at the first
    start of this version: that start gives it its name's stamp once (its job still holding the name), and it is posted while
    its room answers that stamp. readded_for_b: then 22 is added and the owner sets the job again (stamped for B), and a
    second start comes before the run ends: the run keeps A's stamp, never its name's again, and is held."""
    t = script_room(setup, tmp_path, conf=FAMILY)
    script_job(t, "carried", f"echo {CARRIED_WORD}")    # stamped for A
    (folder := t.state / "jobs" / "carried" / "before").mkdir(parents=True)
    now = time.time()
    rid = t.s.ledger.job_run_add(job="carried", kind="script", room="r", unit=f"{jobs.UNIT}carried", planned=now, fired=now,
                                 folder=str(folder))      # as the runner wrote a run before: nothing of who it was made for
    start = lambda: jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, t.j.channels, t.j.room_confs, {}, t.w, units=t.sd, people=people_of(t.j.room_confs))  # noqa: E731
    j = start()                                          # the first start of this version, the run still going
    if case == "readded_for_b":
        change(t.room.conf, BOTH)
        assert asyncio.run(j.handle("", {"action": "remove", "name": "carried"})).get("ok")
        assert asyncio.run(j.handle("", {"action": "add", "name": "carried", "kind": "script", "when": "*:00", "room": "r",
                                         "what": f"echo {CARRIED_WORD}"})).get("ok")
        assert jobs.stamped(t.state, "carried", "r") == audience("r", BOTH)
        j = start()                                      # a second start before the run ends
    out = asyncio.run(j.handle("", {"action": "result", "name": "carried", "run": rid, "exit": 0, "timed_out": False,
                                    "output": f"{CARRIED_WORD}\n", "stderr_tail": ""}))
    run, posted = t.s.ledger.job_run_get(rid), [x for _, x, _ in t.rec.sent if CARRIED_WORD in x]
    assert out["ok"]
    if case == "answers_a":
        assert posted and run["delivery"] == "delivered"
    else:
        assert posted == [] and run["delivery"] == words.JOB_HELD


@pytest.mark.parametrize("conf", [{}, FAMILY], ids=["owner_room", "family_room"])
def test_a_run_in_flight_whose_name_left_the_file_is_unstamped_held_with_people_and_posted_in_an_owner_room(setup, tmp_path, conf):  # noqa: F811
    """A run from before runs kept who they were made for, its job removed (its stamp left under the name) before the first
    start of this version: that start gives it none, so it passes only where its room answers the owner alone."""
    t = script_room(setup, tmp_path, conf=conf)
    script_job(t, "gone", f"echo {GONE_WORD}")
    (folder := t.state / "jobs" / "gone" / "before").mkdir(parents=True)
    now = time.time()
    rid = t.s.ledger.job_run_add(job="gone", kind="script", room="r", unit=f"{jobs.UNIT}gone", planned=now, fired=now,
                                 folder=str(folder))
    assert asyncio.run(t.j.handle("", {"action": "remove", "name": "gone"})).get("ok") and not jobs.stamped(t.state, "gone", "r")
    j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, t.j.channels, t.j.room_confs, {}, t.w, units=t.sd, people=people_of(t.j.room_confs))
    out = asyncio.run(j.handle("", {"action": "result", "name": "gone", "run": rid, "exit": 0, "timed_out": False,
                                    "output": f"{GONE_WORD}\n", "stderr_tail": ""}))
    run, posted = t.s.ledger.job_run_get(rid), [x for _, x, _ in t.rec.sent if GONE_WORD in x]
    assert out["ok"]
    if conf:
        assert (posted, t.rec.notified, run["delivery"]) == ([], [], words.JOB_HELD_UNKNOWN)
    else:
        assert posted and run["delivery"] == "delivered"


@pytest.mark.parametrize("case", ["other_room", "silent"])
def test_a_runs_room_and_delivery_are_its_own_whatever_a_job_under_its_name_says_at_its_end(setup, tmp_path, case):  # noqa: F811
    """While an owner room's script run goes, the owner removes the job and sets a note of the same name: for another room, a
    family room with 11 (other_room), or with deliver = silent (silent). The run's output goes as the run was made: posted
    in its own room, nothing in the other."""
    s = setup
    rec, other, room, fam = Rec(), Rec(), s.room(), s.room("o")
    room.conf.update({"model": "m", "timezone": "UTC"})
    fam.conf.update({"model": "m", "timezone": "UTC", **FAMILY})
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": room, "o": fam}, {"r": rec, "o": other},
                                    room_confs={"r": room.conf, "o": fam.conf})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", f'[jobs.routed]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "echo {ROUTED_WORD}"\n')
    j.stamp_all()
    jobs.sync(priv / "jobs.toml", sd, ENV)

    def handoff(payload):                                # while it ran: removed, and a note of its name set by the owner's room
        assert asyncio.run(j.handle("", {"action": "remove", "name": "routed"})).get("ok")
        note = {**note_add("routed", OTHER_WORD), **({"room": "o"} if case == "other_room" else {"deliver": "silent"})}
        assert asyncio.run(j.handle("r", note)).get("ok")
        return asyncio.run(j.handle("", payload["job"]))
    assert jobs.run("routed", priv, state, units=sd, handoff=handoff) == 0
    run = next(r for r in s.ledger.job_runs(job="routed") if r["kind"] == "script")
    assert ([r for r, x, _ in rec.sent if ROUTED_WORD in x], other.sent, other.notified) == (["r"], [], [])
    assert run["delivery"] == "delivered"


def test_no_road_of_jobs_py_reads_a_names_stamp_but_a_runs_making_the_starts_and_the_schedule_tools_list():
    """jobs.py read with ast: `stamped` (the stamp kept under a job's NAME) is called only where a run is made (run), by the
    start's two passes (stamp_all, and stamp_runs for runs from before runs kept theirs) and by the schedule tool's list of the
    room's notes (shown); it is never named but to be called, and the stamp's file (MADE, "audience.json") is named only by
    stamp and stamped. So no road at or after a run's making reads a name's stamp for it: a run keeps its own (made_of).
    daemon.py names neither."""
    import ast
    allowed = {"run", "stamp_all", "stamp_runs", "shown"}
    tree = ast.parse(Path(jobs.__file__).read_text())
    parent = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}

    def where(n):
        while n in parent and not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = parent[n]
        return getattr(n, "name", "<module>")
    called, named, files = set(), [], []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Name, ast.Attribute)) and getattr(n, "id", getattr(n, "attr", "")) == "stamped":
            if isinstance(parent[n], ast.Call) and parent[n].func is n:
                called.add(where(n)) if where(n) in allowed else named.append(f"{where(n)} :{n.lineno}")
            else:
                named.append(f"{where(n)} :{n.lineno} (not called)")
        if isinstance(n, ast.Name) and n.id == "MADE" and not (where(n) in ("stamp", "stamped") or where(n) == "<module>" and
                                                               isinstance(n.ctx, ast.Store)):
            files.append(f"{where(n)} :{n.lineno}")
        if isinstance(n, ast.Constant) and n.value == "audience.json" and not (where(n) == "<module>" and isinstance(parent[n], ast.Assign)):
            files.append(f"{where(n)} :{n.lineno}")
    assert not named, f"jobs.py reads a name's stamp outside a run's making, the start and the schedule tool's list: {named}"
    assert not files and "run" in called, (files, sorted(called))
    daemon = ast.parse(Path(jobs.__file__).with_name("daemon.py").read_text())
    assert not [n.lineno for n in ast.walk(daemon) if getattr(n, "id", getattr(n, "attr", None)) == "stamped" or
                isinstance(n, ast.Constant) and n.value == "audience.json"]


def test_a_note_waiting_at_the_first_start_whose_note_left_the_file_is_held_in_a_room_with_people_never_told_by_its_name(
        setup, tmp_path, monkeypatch):  # noqa: F811
    """F2 at the re-tell: a note's run from before runs kept who they were made for (its row as the runner wrote it then), its
    turn waiting when the daemon stopped; a one-shot note leaves the file once it has fired, so at the first start of this
    version its name is in the file no more: the run is given no stamp and is held in the room with people, its own line
    alone, its message kept in the run's folder; never told by the stamp still under its name."""
    t = job_room(setup, tmp_path, monkeypatch, FAMILY)
    t.room.last_human = time.time()               # a person just spoke: the told turn waits for the room to be idle

    async def go():
        loop = asyncio.get_running_loop()
        t.w.begin(loop)
        assert (await t.j.notes("r", note_add("waited", NOTE_WORD))).get("ok")
        handoff = lambda p: asyncio.run_coroutine_threadsafe(t.j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert await asyncio.to_thread(jobs.run, "waited", t.priv, t.state, t.sd, handoff) == 0
        t.w.waiting.pop("r", None)                # the daemon stopped: the turn it held went with it
        if "made" in {c[1] for c in t.s.ledger.db.execute("PRAGMA table_info(job_runs)")}:   # as the runner wrote it before
            t.s.ledger.db.execute("UPDATE job_runs SET made = NULL, deliver = NULL WHERE job = 'waited'")
        t.room.last_human = time.time() - 600
        t.j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
        await t.j.reattach()                      # the first start of this version
        await asyncio.sleep(0.1)
        await asyncio.to_thread(quiet, t)
        return t.s.ledger.job_runs(job="waited")
    runs = asyncio.run(go())
    t.room.shutdown()
    assert "waited" not in t.j.jobs() and jobs.stamped(t.state, "waited", "r") == ""
    assert not word_in(t, NOTE_WORD), "a note told at the first start by the stamp under its name"
    assert [r["delivery"] for r in runs] == [words.JOB_HELD_UNKNOWN]
    assert NOTE_WORD in (Path(runs[0]["folder"]) / "message").read_text()


def test_a_run_whose_jobs_name_changes_hands_while_its_making_reads_the_stamp_is_made_unstamped(setup, tmp_path, monkeypatch):  # noqa: F811
    """The making (jobs.run) reads the jobs file, then the stamp under the name: the owner's job removed, the room made family
    with 11 and a session made for A adding a note under the name between those two reads, the run keeps no stamp (the file,
    read again after the stamp, no longer holds its job), so it is held in the room with people, never posted by the note's."""
    t = script_room(setup, tmp_path)
    script_job(t, "made-w12", f"echo {MAKING_WORD}")     # the owner's, stamped for the owner
    real, seen = jobs.stamped, []

    def between(state, name, room, *gen):                # the name changes hands inside the making, then the stamp is read
        if name == "made-w12" and not seen:
            seen.append(room)
            taken_while_it_runs(t, "made-w12", then=lambda payload: {"ok": True})({})
        return real(state, name, room, *gen)
    monkeypatch.setattr(jobs, "stamped", between)
    handoff = lambda payload: asyncio.run(t.j.handle("", payload["job"]))  # noqa: E731
    rc = jobs.run("made-w12", t.priv, t.state, units=t.sd, handoff=handoff)
    run = next(r for r in t.s.ledger.job_runs(job="made-w12") if r["kind"] == "script")
    assert rc == 0 and seen == ["r"]
    assert [x for _, x, _ in t.rec.sent if MAKING_WORD in x] == [] and run["delivery"] == words.JOB_HELD_UNKNOWN


# Fix 11: a run belongs to one taking of its job's name: a generation kept at every add (jobs.take, beside the stamp) and by
# the run at its making with its cap and clock (jobs.run), and every read after the making goes by it (made-up words).
R4_WORD, PASS_WORD, PAIR_WORD = "quarrystead-4471", "wealdmoor-5583", "fennick-6694"


@pytest.mark.parametrize("case", ["timeout", "late"])
def test_a_runs_timeout_minutes_and_late_clock_are_its_own_when_its_name_is_set_again_for_another_audience(setup, tmp_path, case):  # noqa: F811
    """The timeout alert's minutes (result) and the late line's clock (reattach): an owner room's script job (cap 7, its clock
    Pacific/Auckland) runs; while it runs the owner removes it, the room becomes family with 11, he sets it again for the room
    (cap 13, its clock America/Halifax; stamped for A(11)) and the room answers him alone again. The old run's timeout line
    says its own 7 minutes; its late line, the daemon down at its end, its own clock."""
    t = script_room(setup, tmp_path)
    write_jobs(t.priv / "jobs.toml", f'[jobs.r4]\nkind = "script"\nschedule = "*:00"\ntz = "Pacific/Auckland"\nroom = "r"\n'
                                     f'cap = 7\ncommand = "echo {R4_WORD}"\n')
    t.j.stamp_all()
    jobs.sync(t.priv / "jobs.toml", t.sd, ENV)

    def handoff(payload):                                # while it ran: the name set again for another audience
        assert asyncio.run(t.j.handle("", {"action": "remove", "name": "r4"})).get("ok")
        change(t.room.conf, FAMILY)
        again = {"action": "add", "name": "r4", "kind": "script", "when": "*:00", "room": "r", "tz": "America/Halifax",
                 "cap_minutes": 13, "what": f"echo {R4_WORD}"}
        assert asyncio.run(t.j.handle("", again)).get("ok") and jobs.stamped(t.state, "r4", "r") == audience("r", FAMILY)
        change(t.room.conf, {})                          # back: the room answers the owner alone at the run's end
        if case == "late":
            raise OSError("connection refused")          # the daemon down at its end
        return asyncio.run(t.j.handle("", {**payload["job"], "timed_out": True}))
    rc = jobs.run("r4", t.priv, t.state, units=t.sd, handoff=handoff)
    run = next(r for r in t.s.ledger.job_runs(job="r4") if r["kind"] == "script")
    if case == "timeout":
        assert rc == 0 and run["note"] == "timed out after 7 min"
        assert [x for _, x in t.rec.notified] == [words.job_line("r4", "timed out", 7 * 60)]
    else:
        j2 = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, t.j.channels, t.j.room_confs, {}, t.w, units=t.sd, people=people_of(t.j.room_confs))
        asyncio.run(j2.reattach())                       # the next start
        late = [x for _, x, _ in t.rec.sent if R4_WORD in x]
        assert rc == 1 and late == [f"(late: the daemon was not running when job r4 ran at "
                                    f"{jobs.when_text(run['fired'], 'Pacific/Auckland')})\n{R4_WORD}"], late


def test_a_streak_never_counts_or_edits_the_runs_of_an_earlier_taking_of_the_jobs_name(setup, tmp_path):  # noqa: F811
    """The streak (failed, streak, edit): an owner room's script job fails, its alert posted there (n1); the owner removes it
    and sets it again under the name, the room answering him alone throughout. The new job's first failure posts anew (n2),
    alone: no count of the old job's run, and the old post is never edited."""
    t = script_room(setup, tmp_path, chan=Edits())
    script_job(t, "streak-w", "exit 3")
    rc1, one = run_script(t, "streak-w")
    assert asyncio.run(t.j.handle("", {"action": "remove", "name": "streak-w"})).get("ok")
    assert asyncio.run(t.j.handle("", {"action": "add", "name": "streak-w", "kind": "script", "when": "*:00", "room": "r",
                                       "what": "exit 3"})).get("ok")
    rc2, two = run_script(t, "streak-w")
    assert (rc1, rc2, one["message_ids"], two["message_ids"], t.rec.edits) == (1, 1, "n1", "n2", [])
    assert len(t.rec.notified) == 2 and t.rec.notified[0] == t.rec.notified[1]


@pytest.mark.parametrize("case", ["held_in_file", "left_the_file"])
def test_an_agent_run_in_flight_at_the_first_start_is_given_its_names_taking_once_or_none(setup, tmp_path, monkeypatch, case):  # noqa: F811
    """A run made before runs kept their taking (its row as the runner wrote it then), still in its hand-off at the first start
    of this version. held_in_file: the file still holds its name as an agent job for its room: the start gives it that taking,
    once, and its fire starts the worker with that job's brief. left_the_file: its job was removed before the start: the start
    gives it none; the owner then sets the name again for the room with another brief, and the old run starts no worker."""
    t = job_room(setup, tmp_path, monkeypatch, {})
    starts = []

    async def start(room, brief, **kw):
        starts.append(brief)
        return {"ok": True, "id": "w-pass"}
    t.w.start = start
    add = {"action": "add", "room": "r", "kind": "agent", "when": "*:00", "name": "carried-a"}
    assert asyncio.run(t.j.handle("", {**add, "what": f"Look up {W14_FIRST}."})).get("ok")
    now = time.time()
    rid = t.s.ledger.job_run_add(job="carried-a", kind="agent", room="r", unit=f"{jobs.UNIT}carried-a", planned=now, fired=now)
    if case == "left_the_file":
        assert asyncio.run(t.j.handle("", {"action": "remove", "name": "carried-a"})).get("ok")
    j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    if case == "left_the_file":
        assert asyncio.run(j.handle("", {**add, "what": f"Look up {W14_SECOND}."})).get("ok")     # set again after the start
    out = asyncio.run(j.handle("", {"action": "fire", "name": "carried-a", "run": rid}))
    run = t.s.ledger.job_run_get(rid)
    t.room.shutdown()
    if case == "held_in_file":
        assert out.get("ok") and len(starts) == 1 and W14_FIRST in starts[0]
        assert run.get("generation") and run["generation"] == jobs.taken(t.state, "carried-a")
    else:
        assert starts == [], f"a run whose name left the file started a worker with the brief set again: {starts}"
        assert run["generation"] == "" and not out.get("ok")


@pytest.mark.parametrize("road", ["command_line", "control"])
def test_an_add_by_the_command_line_or_control_is_a_new_taking_so_the_old_jobs_run_starts_no_worker(setup, tmp_path, monkeypatch, road):  # noqa: F811
    """Each add road gives the name a new taking, even when the old job's timer is still on disk (the owner took it out of the
    file by hand, no sync between, so no timer is new): an agent run of the old job, in its hand-off, starts no worker once the
    name is set again, the same brief for the same room, by `yerk schedule add` or by /control's add (Jobs.handle)."""
    from yerk_ai import cli
    t = job_room(setup, tmp_path, monkeypatch, {})
    monkeypatch.setattr(jobs, "Systemd", lambda: t.sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC"}})
    starts, seen, what = [], {}, f"Look up {W14_FIRST}."

    async def start(room, brief, **kw):
        starts.append(brief)
        return {"ok": True, "id": "w-add"}
    t.w.start = start
    add = {"action": "add", "room": "r", "kind": "agent", "when": "*:00", "name": "readd", "what": what}
    assert asyncio.run(t.j.handle("", add)).get("ok")
    gen = lambda: (p.read_text() if (p := t.state / "jobs" / "readd" / "generation.json").exists() else "")  # noqa: E731

    def handoff(payload):                                # between the run's making and the daemon's fire
        seen["before"] = gen()
        assert jobs.remove(t.priv / "jobs.toml", "readd")                # by hand: its timer stays on disk
        if road == "command_line":
            assert cli.main(["schedule", "add", "readd", "--kind", "agent", "--when", "*:00", "--what", what, "--room", "r",
                             "--private", str(t.priv), "--state", str(t.state)]) == 0
        else:
            assert asyncio.run(t.j.handle("", add)).get("ok")
        seen["after"] = gen()
        return asyncio.run(t.j.handle("", payload["job"]))
    rc = jobs.run("readd", t.priv, t.state, units=t.sd, handoff=handoff)
    run = next(r for r in t.s.ledger.job_runs() if r["job"] == "readd")
    t.room.shutdown()
    assert rc == 0 and starts == [], f"the old job's run started a worker once the name was set again: {len(starts)}"
    assert seen["before"] and seen["after"] and seen["after"] != seen["before"] and run["delivery"] == words.JOB_SET_AGAIN


def test_a_batch_from_before_takings_across_two_rooms_is_counted_by_its_own_taking_alone_when_told_again(setup, tmp_path, monkeypatch):  # noqa: F811
    """told_text's count: a watch's turn waiting when the daemon stopped, told for findings held back before it, one of them
    another room's run of the name (a batch made by name before takings were kept). At the first start of this version the
    file holds the name for the told run's room alone: the told run gets that taking, the other room's run none, so the turn
    told again counts its own taking's runs alone, never the other room's or its time."""
    t = job_room(setup, tmp_path, monkeypatch, {})
    write_jobs(t.priv / "jobs.toml", w13_watch("pair", "r", f"echo {PAIR_WORD}", 3))
    asked = []
    t.w.ask = lambda room, msg: asked.append((room, msg.text))
    now = time.time()
    (folder := t.state / "jobs" / "pair" / "before").mkdir(parents=True)
    (folder / "stdout").write_text(f"{PAIR_WORD}\n")
    other = t.s.ledger.job_run_add(job="pair", kind="script", room="q", unit=f"{jobs.UNIT}pair", planned=now - 7200,
                                   fired=now - 7200, ended=now - 7199, exit="exited 0", result="output")
    told = t.s.ledger.job_run_add(job="pair", kind="script", room="r", unit=f"{jobs.UNIT}pair", planned=now - 60, fired=now - 60,
                                  ended=now - 59, exit="exited 0", result="output", folder=str(folder), note=jobs.HELD_BACK,
                                  delivery=jobs.WAITING, told=now - 50)
    t.s.ledger.job_run_set(other, delivery=f"{jobs.BATCHED}{told}")
    j = jobs.Jobs(t.priv, t.state, t.s.ledger, {}, {"r": t.room}, {"r": t.s.chan}, {"r": t.conf}, {}, t.w, units=t.sd, people=people_of({"r": t.conf}))
    asyncio.run(j.reattach())                            # the first start: the waiting turn told again
    t.room.shutdown()
    text = "\n".join(x for _, x in asked if PAIR_WORD in x)
    assert PAIR_WORD in text, f"the waiting turn was not told again: {asked}"
    assert "2 more findings" not in text, f"another room's run of the name counted in the told turn: {text!r}"


def test_a_watchs_release_tells_each_takings_held_findings_as_its_own_never_batched_with_anothers(setup, tmp_path):  # noqa: F811
    """release: a watch (wakes = 1) told once, its next finding held; the owner sets it again under the name (a new taking),
    told once, its next finding held. Once the hour allows, each taking's held finding is told as a turn of its own; none is
    marked told with another taking's run."""
    s = setup
    v = watching(setup, tmp_path, watch("pair-w", "echo one-finding", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "pair-w", now=t0)                   # told
        await ran(v, "pair-w", now=t0 + 1)               # held
        assert (await v.j.handle("", {"action": "remove", "name": "pair-w"})).get("ok")
        assert (await v.j.handle("", {"action": "add", "name": "pair-w", "kind": "script", "when": "*:00", "tz": "UTC", "room": "r",
                                      "deliver": "tell", "wakes": 1, "what": "echo two-finding"})).get("ok")
        await ran(v, "pair-w", now=t0 + 2)               # the new taking: told
        await ran(v, "pair-w", now=t0 + 3)               # held
        rows = s.ledger.job_runs(job="pair-w")[::-1]
        for r in [await w13_settled(s.ledger, x["id"]) for x in (rows[0], rows[2])]:   # the hour passes for each told one
            s.ledger.job_run_set(r["id"], told=r["told"] - jobs.HOUR - 1) if r["told"] else None
        v.j.release("pair-w")
        await asyncio.sleep(0.3)
        return [s.ledger.job_run_get(r["id"]) for r in rows]
    rows = asyncio.run(go())
    assert [r["delivery"] for r in rows if r["id"] in (rows[1]["id"], rows[3]["id"])] != [jobs.HELD] * 2, "nothing released"
    assert not any(str(r["delivery"]).startswith(jobs.BATCHED) for r in rows), [r["delivery"] for r in rows]
    assert {f"watch-{rows[1]['id']}", f"watch-{rows[3]['id']}"} <= {m.id for _, m in v.asked}
    assert not [m.text for _, m in v.asked if "2 more findings" in m.text]


def test_no_road_of_jobs_py_reads_a_runs_job_or_its_other_runs_by_its_name_alone_after_its_making():
    """jobs.py read with ast: every call of the ledger's `job_runs` with `job=` (and `paged`'s) and of `job_told` carries a
    taking (a `generation=` keyword that is not `...`, or `**by_taking(...)`), and `job_of`, which every road calls with the run,
    compares the run's taking (generation_of) with the name's (taken). The only reads of a name alone are where no run is
    read for another: the start's passes (stamp_all, stamp_runs), the schedule tool's list (shown), the owner's stop by the
    name he gives (idle, stop_script: every run the name's unit holds) and the doctor's and morning diff's count of a
    failing job (failing_jobs). The making keeps the taking, its cap and its clock with the run."""
    import ast
    tree = ast.parse(Path(jobs.__file__).read_text())
    allowed = {"stamp_all", "stamp_runs", "shown", "idle", "stop_script", "failing_jobs"}
    named: list[str] = []
    funcs = [f for f in ast.walk(tree) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for f in funcs:
        for c in ast.walk(f):
            if not isinstance(c, ast.Call):
                continue
            fn = c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else ""
            kw = {k.arg for k in c.keywords}
            if fn in ("job_runs", "paged") and "job" in kw or fn == "job_told":
                ok = any(k.arg == "generation" and not (isinstance(k.value, ast.Constant) and k.value.value is Ellipsis)
                         or k.arg is None and isinstance(k.value, ast.Call) and getattr(k.value.func, "id", "") == "by_taking"
                         for k in c.keywords)
                if not ok and f.name not in allowed:
                    named.append(f"{f.name} :{c.lineno}")
    assert named == [], f"a run's other runs read by its job's name alone: {named}"
    job_of = next(f for f in funcs if f.name == "job_of")
    calls = {getattr(c.func, "id", "") for c in ast.walk(job_of) if isinstance(c, ast.Call)}
    assert {"taken", "generation_of"} <= calls, "job_of answers the file's job without comparing the run's taking"
    making = next(f for f in funcs if f.name == "run")
    adds = [c for c in ast.walk(making) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "job_run_add"]
    assert adds and all({"generation", "cap", "tz"} <= {k.arg for k in c.keywords} for c in adds), "a run made without its taking"


# Fix 13: a taking holds what its job was taken for (jobs.take keeps its fingerprint, jobs.held reads it), and a job is judged by
# what it holds: at a sync (jobs.apply) and at a start (Jobs.stamp_all). A taking ends when its job leaves the file, and only
# then. Each test has a case only its own part catches. Every room, person and word here is made up.
F13_WORD, F13_HAND = "ashcombe-3817", "brierly-6290"      # made up: the message the tool sets, the owner's hand's


def f13_install(tmp_path, answers=None, rooms=("r",)):
    """A state folder, an empty jobs file, the stand-in units, and a start of the daemon's side (Jobs) as a function of who each
    room answers then (a stand-in Workers)."""
    priv, state = tmp_path / "private", tmp_path / "state"
    state.mkdir()
    t = SimpleNamespace(priv=priv, state=state, path=write_jobs(priv / jobs.FILE, ""), sd=FakeSystemd(tmp_path / "units"),
                        led=Ledger(state / "ledger.sqlite"), answers=answers or {})
    t.env = jobs.env_for(priv, state)
    w = SimpleNamespace(hooks=[], launches=[], answering=lambda room: t.answers.get(room, ""), models={})
    t.start = lambda: jobs.Jobs(priv, state, t.led, {}, {}, {}, {r: {} for r in rooms}, {}, w, units=t.sd, people=people_of({r: {} for r in rooms}))
    return t


def f13_kept(t, name):
    """What a name's taking is now: its generation, its fingerprint (the taking's own file, generation.json, holds it), the bytes
    of its stamp file (None for none)."""
    made, taking = t.state / "jobs" / name / "audience.json", t.state / "jobs" / name / "generation.json"
    holds = str(json.loads(taking.read_text()).get("job") or "") if taking.exists() else ""
    return jobs.taken(t.state, name), holds, made.read_bytes() if made.exists() else None


def f13_made(t, name):
    """A run of the job now (its unit's step, the daemon's hand-off stood in): who it was made for."""
    assert jobs.run(name, t.priv, t.state, units=t.sd, handoff=lambda payload: {"ok": True}) in (0, 1)
    return [r for r in t.led.job_runs() if r["job"] == name][0].get("made") or ""


@pytest.mark.parametrize("when,later", [("2099-01-03 10:00", "2099-01-05 16:30"), ("*-*-* 09:00:00", "Mon *-*-* 18:15:00")])
def test_a_job_only_re_timed_by_hand_in_place_keeps_its_taking_and_its_stamp(tmp_path, when, later):
    A = audience("r", FAMILY)
    t = f13_install(tmp_path, {"r": audience("r", BOTH)})
    assert jobs.schedule_add(t.path, t.sd, t.env, "retimed", "note", when, f"Remember {F13_WORD}.", "r", "UTC", made=A)["ok"]
    before = f13_kept(t, "retimed")
    t.path.write_text(t.path.read_text().replace(when, later))      # the owner's hand: its time alone, in place
    p, _ = jobs.sync(t.path, t.sd, t.env)
    assert "retimed" in p.changed, "the road was not driven: the sync did not see its time changed"
    after_sync = f13_kept(t, "retimed")
    t.start()
    assert after_sync == before and f13_kept(t, "retimed") == before, "a job only re-timed lost its taking or its stamp"
    assert f13_made(t, "retimed") == A, "a job only re-timed was made for another than its stamp"


@pytest.mark.parametrize("edit", ["message", "message_and_time"])
def test_a_job_whose_content_is_edited_by_hand_in_place_is_a_new_taking_and_its_old_stamp_is_read_as_none(tmp_path, edit):
    A = audience("r", FAMILY)
    t = f13_install(tmp_path)
    assert jobs.schedule_add(t.path, t.sd, t.env, "edited", "note", "2099-01-03 10:00", f"Remember {F13_WORD}.", "r", "UTC", made=A)["ok"]
    gen0, fp0, _ = f13_kept(t, "edited")
    text = t.path.read_text().replace(F13_WORD, F13_HAND)            # the owner's hand: what it says, in place
    t.path.write_text(text.replace("2099-01-03 10:00", "2099-01-03 11:00") if edit == "message_and_time" else text)
    p, _ = jobs.sync(t.path, t.sd, t.env)
    assert "edited" in (p.changed if edit == "message_and_time" else p.unchanged), "the road was not driven"
    gen1, fp1, made = f13_kept(t, "edited")
    assert gen1 and gen1 != gen0 and fp1 and fp1 != fp0, "a job whose content changed in place kept its earlier taking"
    assert made is None and jobs.stamped(t.state, "edited", "r") == "", "the stamp written before the edit outlived its taking"
    assert f13_made(t, "edited") == "", "a job edited in place was made for the audience stamped before the edit"


@pytest.mark.parametrize("case", ["stays", "leaves_by_tool", "leaves_by_hand"])
def test_a_job_in_error_keeps_its_taking_while_it_stays_in_the_file_and_loses_it_when_it_leaves(tmp_path, case):
    A = audience("r", FAMILY)
    t = f13_install(tmp_path, {"r": audience("r", BOTH)})
    for name in ("faulty", "other"):
        assert jobs.schedule_add(t.path, t.sd, t.env, name, "note", "2099-01-03 10:00", f"Remember {F13_WORD}.", "r", "UTC", made=A)["ok"]
    kept = f13_kept(t, "faulty")
    text = t.path.read_text()
    start = text.index("[jobs.faulty]")
    t.path.write_text(text[:start] + text[start:].replace("2099-01-03 10:00", "2099-02-30 10:00", 1))   # its line does not load
    p, _ = jobs.sync(t.path, t.sd, t.env)
    assert "faulty" in p.errors and "faulty" in p.removed, "the road was not driven: the job was not in error with its units gone"
    t.start()
    in_error = f13_kept(t, "faulty")
    if case == "leaves_by_tool":
        assert jobs.schedule_remove(t.path, t.sd, t.env, "faulty")["ok"]
    elif case == "leaves_by_hand":
        text = t.path.read_text()
        start, end = text.index("[jobs.faulty]"), text.index("[jobs.other]")
        t.path.write_text(text[:start] + text[end:])                   # the owner's hand: its block out of the file
        jobs.sync(t.path, t.sd, t.env)
        t.start()
    gone = f13_kept(t, "faulty")
    assert in_error == kept, "a job in error, still in the file, lost its taking, its fingerprint or its stamp"
    if case != "stays":
        assert gone == ("", "", None), f"a job in error that left the file ({case}) kept its taking: {gone}"
    assert f13_kept(t, "other")[2] is not None and jobs.stamped(t.state, "other", "r") == A, "another job's taking was touched"


@pytest.mark.parametrize("case", ["its_room", "another_room", "no_stamp"])
def test_the_first_start_gives_a_taking_from_before_its_jobs_fingerprint_once_and_never_across_rooms(tmp_path, case):
    A, Q = audience("r", FAMILY), audience("q", FAMILY)
    t = f13_install(tmp_path, {"r": audience("r", BOTH), "q": audience("q", BOTH)}, rooms=("r", "q"))
    jobs.add(t.path, "older", jobs.fields_for("note", "2099-01-03 10:00", f"Remember {F13_WORD}.", "r", "UTC"))
    (d := t.state / "jobs" / "older").mkdir(parents=True)
    (d / "generation.json").write_text(json.dumps({"generation": (gen0 := "0a1b2c3d4e5f6a7b")}))   # a taking from before
    if case != "no_stamp":
        jobs.stamp(t.state, "older", "r" if case == "its_room" else "q", A if case == "its_room" else Q, gen0)
    assert f13_kept(t, "older")[:2] == (gen0, ""), "the road was not driven"
    t.start()
    first = f13_kept(t, "older")
    t.start()
    job = jobs.load(t.path, now=0)[0]["older"]
    assert f13_kept(t, "older") == first and first[1] and first[1] == jobs.fingerprint(job), "the pass did not give its job's fingerprint once"
    if case == "another_room":
        assert first[0] != gen0, "a taking whose stamp is another room's was given the fingerprint of the job the file holds"
        assert jobs.stamped(t.state, "older", "q") == "" and jobs.stamped(t.state, "older", "r") == audience("r", BOTH)
    else:
        assert first[0] == gen0 and jobs.stamped(t.state, "older", "r") == (A if case == "its_room" else audience("r", BOTH))
    t.path.write_text(t.path.read_text().replace(F13_WORD, F13_HAND))   # then an edit in place is judged by what it holds
    jobs.sync(t.path, t.sd, t.env)
    assert jobs.taken(t.state, "older") not in ("", first[0]), "the fingerprint given at the first start judged no edit after it"
