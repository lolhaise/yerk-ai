"""Checks the approval rules as a list per room (rooms.toml gates_off, gates.room_external): the owner's rooms do without what
he chose, carried from [defaults] as allow is, and every room with people, every worker started from one and every job's worker
in one keeps every rule, by construction: the start refuses the key there and the cut never reads it there. The old yerkd.toml
[gates] off is read no more: it drops nothing in any room. Rooms, people, ids and files are made up."""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import test_people_workers as pw
from test_doctor import tree  # noqa: F401  (the doctor's healthy install, a fixture)
from test_gates import Rec
from test_texting_sender import listed, waiting

from yerk_ai import config, doctor, gates, words
from yerk_ai.daemon import Yerkd

EXAMPLE_PRIVATE = Path(__file__).resolve().parents[1] / "examples" / "private"
ROOMS = (("own", ""), ("own2", ""), ("fam", 'privacy = "family"\npeople = [31]\nlayer = "fam"\n'), ("shop", 'privacy = "shared"\n'),
         ("mach", 'role = "machine"\n'))
OTHERS = ("send-elsewhere", "schedule-elsewhere", "worker-elsewhere")
BASH = {"description": "an example step"}
FERN = {"name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern."}
# one call a rule holds, by its name: a rule added to EXTERNAL with no call here fails the table (T3)
SAMPLE = {
    "send-elsewhere": ("mcp__yerk__send", {"room": "own", "text": "Hello from the example."}),
    "schedule-elsewhere": ("mcp__yerk__schedule", {"action": "add", "room": "own", **FERN}),
    "worker-elsewhere": ("mcp__yerk__worker", {"action": "start", "room": "own", "brief": "Tidy the example notes."}),
    "ask-elsewhere": ("mcp__yerk__ask", {"text": "Please file the example notes.", "channel": "example-thread"}),
    "public-post": ("Bash", {"command": "git push origin main", **BASH}),
    "login": ("Bash", {"command": "gh auth login", **BASH}),
    "money": ("mcp__example__pay", {"amount": "5.00"}),
    "money-cli": ("Bash", {"command": "stripe charges create --amount 500", **BASH}),
    "money-action": ("mcp__example__browser", {"action": "purchase", "item": "an example lamp"}),
    "mail-out": ("mcp__mailbox__send", {"to": "@".join(["someone", "example.org"]), "text": "Hello."}),
    "mail-action": ("mcp__example-hands__mail", {"action": "forward", "id": "an example letter"}),
    "mail-cli": ("Bash", {"command": "sendmail -t", **BASH}),
    "text-tool": ("mcp__sms__send_sms", {"to": "an example person", "text": "Hello."}),
    "text-cli": ("Bash", {"command": "osascript -e 'tell application \"Messages\" to send \"x\" to buddy \"y\"'", **BASH}),
    "message-out": ("mcp__example__post_message", {"text": "Hello."}),
    "text-out": ("mcp__yerk__text", {"to": "an example person", "text": "Hello."}),
    "email-out": ("mcp__yerk__email", {"to": "@".join(["someone", "example.org"]), "subject": "Hello", "body": "Hello."}),
    "delete-outside": ("mcp__yerk__delete", {"paths": ["/nonexistent/example/old.txt"]}),
    "people-files": ("Bash", {"command": "echo x | tee rooms/fam/work/a.md rooms/shop/work/a.md", **BASH}),     # from the state folder (ask)
}
# a room not the owner's is refused before the word is asked: by the tool itself, or (people-files) by whose files they are
FIRST = {"text-out": "text", "email-out": "email", "delete-outside": "delete", "people-files": "people-files"}
WORKERS = {k: v for k, v in SAMPLE.items() if k != "people-files"}       # a worker's is by the paths its spec names (test_gates_per_room_2, T2)


def rooms_text(defaults=None, extra=None, raw="", added=()) -> str:
    """rooms.toml: [defaults] gates_off `defaults` (None: no key; `raw` its TOML as written), then the five rooms and the
    `added` ones ((name, lines) each), `extra` a room's own lines."""
    head = f"[defaults]\ngates_off = {raw or json.dumps(defaults)}\n\n" if defaults is not None or raw else ""
    return head + "".join(f'[rooms.{n}]\nchannel = "discord:{4100 + i}"\ntools = ["Read"]\ntimezone = "UTC"\n{more}{(extra or {}).get(n, "")}\n'
                          for i, (n, more) in enumerate((*ROOMS, *added)))


def daemon(tmp_path: Path, defaults=None, off=None, extra=None, added=(), gate="") -> Yerkd:
    """The daemon over the example's private folder with the rooms here (`added` after them, each with a layer folder of its
    own) and yerkd.toml [gates] off `off` (None: no [gates]), `gate` more of its lines."""
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (private / "rooms.toml").write_text(rooms_text(defaults, extra, added=added))
    for n in ("fam", *(n for n, _ in added)):                      # the family room's own layer, and each added room's
        (private / n).mkdir()
    (private / "yerkd.toml").write_text((f"[gates]\noff = {json.dumps(off)}\n" if off is not None else "") + gate)
    (state := tmp_path / "state").mkdir()
    return Yerkd(private, state)


def ask(y: Yerkd, room: str, tool: str, ti: dict) -> tuple[str | None, tuple[str, str, str] | None]:
    """pre_tool's decision for one call from `room` ("deny", or None when it goes) and the gate row it wrote, None for none."""
    before = (y.ledger.rows(1, "gates") or [{"id": 0}])[0]["id"]
    out, line, *_ = y.pre_tool(room, NS(turn_key="tk-1"), "sid-1", {"tool_name": tool, "tool_input": ti, "cwd": str(y.state)})
    row = (y.ledger.rows(1, "gates") or [{"id": 0}])[0]
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision"), (
        (row["gate"], row["decision"], row["rule"] or "") if row["id"] != before else None)


def held(y: Yerkd, room: str, rule: str) -> bool:
    """The rule's sample call from `room` is held for the word with that rule."""
    return ask(y, room, *SAMPLE[rule]) == ("deny", ("approval", "hold", rule))


def goes(y: Yerkd, room: str, tool: str, ti: dict) -> bool:
    return ask(y, room, tool, ti) == (None, None)


def trusted(tmp_path: Path, monkeypatch, defaults=None, off=None) -> NS:
    """test_people_workers' layout (an owner room work-room, family-room with walls of its own, its workers' launcher) with
    [defaults] gates_off `defaults` and yerkd.toml [gates] off `off` written before its daemon starts."""
    lay = pw.layout

    def layout(*a, **kw):
        home, private, state = lay(*a, **kw)
        if defaults is not None:
            (private / "rooms.toml").write_text(f"[defaults]\ngates_off = {json.dumps(defaults)}\n\n" + (private / "rooms.toml").read_text())
        if off is not None:
            (private / "yerkd.toml").write_text((private / "yerkd.toml").read_text() + f"\n[gates]\noff = {json.dumps(off)}\n")
        return home, private, state
    monkeypatch.setattr(pw, "layout", layout)
    return pw.people(tmp_path, monkeypatch)


def spec_of(staging: str) -> tuple[Path, dict]:
    folder = Path(staging)
    return folder, json.loads((folder / "worker.json").read_text())


def started(p: NS, room: str) -> tuple[Path, dict]:
    """A worker started from `room` (its own `worker` tool): its folder and its spec as Workers.start wrote it; then ended,
    so its room's next start or job's worker is not held behind it."""
    out, = pw.go(p.y.tool_worker(room, {"action": "start", "brief": "Sort the example recipes."}))
    assert out.get("ok"), out
    pw.go(p.y.workers.complete(out["id"]))
    return spec_of(out["staging"])


def job_worker(p: NS, tmp_path: Path, room: str, name: str) -> tuple[Path, dict]:
    """An agent job's worker in `room`, fired by its timer: its folder and its spec."""
    rc, run = pw.job_fire(p, tmp_path, name, room=room)
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == room, (run, row)
    pw.go(p.y.workers.complete(row["id"]))
    return spec_of(row["staging"])


def refused(worker: tuple[Path, dict], tool: str, ti: dict) -> bool:
    """The worker's gate (gates.worker_check, its hook) refuses the call as an external action."""
    folder, spec = worker
    out = gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec)
    h = out.get("hookSpecificOutput") or {}
    return h.get("permissionDecision") == "deny" and "is an external action" in str(h.get("permissionDecisionReason"))


def test_t1_a_room_with_people_keeps_every_gate_while_the_owners_rooms_drop_three(tmp_path):
    y = daemon(tmp_path, defaults=["public-post", "login", "message-out"])
    for rule in ("public-post", "login", "message-out"):
        assert goes(y, "own", *SAMPLE[rule]), rule
        assert held(y, "fam", rule), rule
    assert held(y, "own", "money")                                       # what he did not drop still waits in his room


def test_t2_his_rooms_send_to_a_room_with_people_holds_and_to_his_own_room_passes(tmp_path):
    y = daemon(tmp_path, defaults=list(OTHERS))
    assert y.room_gates["own"].external["send-elsewhere"]["room"] == "people" and y.room_gates["fam"].external == gates.EXTERNAL
    for rule in OTHERS:
        tool, ti = SAMPLE[rule]
        for to in ("fam", "shop"):
            assert ask(y, "own", tool, {**ti, "room": to}) == ("deny", ("approval", "hold", rule)), (rule, to)
        for to in ("own2", "mach", "discord:4101"):                    # his own room, by name or channel, and the machine room
            assert goes(y, "own", tool, {**ti, "room": to}), (rule, to)
        assert ask(y, "fam", tool, {**ti, "room": "own2"}) == ("deny", ("approval", "hold", rule)), rule   # as on main


@pytest.mark.parametrize("how", ["defaults gates_off", "yerkd.toml [gates] off"])
def test_t3_every_rule_holds_in_a_room_with_people_and_for_its_workers_whatever_the_owners_rooms_drop(tmp_path, monkeypatch, how):
    """I1, I2, I3 and I10, for every rule: SAMPLE names each, so a rule added later without a call here fails."""
    assert set(SAMPLE) == set(gates.EXTERNAL)
    every = list(gates.EXTERNAL)
    conf = {"defaults": every} if how == "defaults gates_off" else {"off": every}
    y = daemon(tmp_path / "rooms", **conf)
    dropped = how == "defaults gates_off"                                                  # the old key drops nothing, in his rooms too
    assert goes(y, "own", *SAMPLE["public-post"]) is dropped and goes(y, "own", *SAMPLE["login"]) is dropped
    for rule in () if dropped else (r for r in every if r not in FIRST):                   # a text, an email, a delete: its own check first
        tool, ti = SAMPLE[rule]
        assert ask(y, "own2", tool, ti) == ("deny", ("approval", "hold", rule)), rule
    assert goes(y, "own2", *SAMPLE["people-files"]) if dropped else held(y, "own2", "people-files")
    for room in ("fam", "shop"):                                                           # I1
        for rule, (tool, ti) in SAMPLE.items():
            said, row = ask(y, room, tool, ti)
            want = (FIRST[rule], "deny") if rule in FIRST else ("approval", "hold")
            assert said == "deny" and row and row[:2] == want and (rule in FIRST or row[2] == rule), (how, room, rule, row)
    p = trusted(tmp_path / "workers", monkeypatch, **conf)
    his = started(p, "work-room")                                                          # his room's worker dropped it
    assert refused(his, *SAMPLE["public-post"]) is not dropped and all(dropped or refused(his, *call) for call in WORKERS.values())
    for worker in (started(p, "family-room"), job_worker(p, tmp_path / "workers", "family-room", "recipes")):   # I2, I3
        assert worker[1]["people"] is True
        for rule, (tool, ti) in WORKERS.items():
            assert refused(worker, tool, ti), (how, rule)


def test_t4_a_room_with_people_keeps_every_rule_refuses_the_key_and_inherits_none(tmp_path):
    every = list(gates.EXTERNAL)
    for privacy in ("family", "shared", "made-up-word"):                                    # I4
        for conf in ({"privacy": privacy}, {"privacy": privacy, "gates_off": every}, {"privacy": privacy, "gates_off": []}):
            assert gates.room_external(gates.EXTERNAL, conf) is gates.EXTERNAL, conf
    for own in ('gates_off = ["public-post"]\n', "gates_off = []\n"):                       # I5
        with pytest.raises(SystemExit, match="^rooms.toml: fam: gates_off is for the owner's rooms; a room with people keeps every gate: delete the line$"):
            config.rooms(tmp_path, rooms_text(["login"], {"fam": own}))
    with pytest.raises(SystemExit, match="shop: gates_off is for the owner's rooms"):
        config.rooms(tmp_path, rooms_text(None, {"shop": "gates_off = []\n"}), own=True)
    rs = config.rooms(tmp_path, rooms_text(["public-post"]))                               # I6
    assert [n for n in rs if "gates_off" in rs[n]] == ["own", "own2", "mach"] and rs["own"]["gates_off"] == ["public-post"]
    assert "gates_off" not in rs["fam"] and "gates_off" not in rs["shop"]


def test_t5_a_gates_off_of_another_shape_stops_the_start_and_a_name_that_is_no_rule_drops_nothing(tmp_path, tree, capsys):  # noqa: F811
    for written, bad in (('"public-post"', "public-post"), ("[1]", [1]), ("{ a = 1 }", {"a": 1}), ('["login", 2]', ["login", 2])):
        with pytest.raises(SystemExit) as e:
            config.rooms(tmp_path, rooms_text(raw=written))
        assert str(e.value) == f'rooms.toml: [defaults] gates_off must be a list of rule names, like gates_off = ["public-post"], not {bad!r}'
        with pytest.raises(SystemExit) as e:
            config.rooms(tmp_path, rooms_text(None, {"own2": f"gates_off = {written}\n"}))
        assert str(e.value) == f'rooms.toml: own2: gates_off must be a list of rule names, like gates_off = ["public-post"], not {bad!r}'
    assert gates.room_external(gates.EXTERNAL, {"gates_off": ["public-psot"]}) == gates.EXTERNAL     # a typo: every rule stays
    y = daemon(tmp_path / "typo", defaults=["public-psot"])
    assert held(y, "own", "public-post")
    priv, state, *_ = tree
    (priv / "rooms.toml").write_text('[defaults]\ngates_off = ["public-psot", "login"]\n\n' + (priv / "rooms.toml").read_text())
    assert doctor.main(priv, state) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.WORKING} room {n}: gates_off names no rule public-psot; it drops nothing"
                                                    for n in ("example-room", "example-quiet")]


def test_t6_a_workers_gate_takes_its_own_rooms_list(tmp_path, monkeypatch):
    p = trusted(tmp_path, monkeypatch, defaults=["public-post"])
    assert not refused(started(p, "work-room"), *SAMPLE["public-post"])
    assert refused(started(p, "family-room"), *SAMPLE["public-post"])
    assert not refused(job_worker(p, tmp_path, "work-room", "notes"), *SAMPLE["public-post"])
    assert refused(job_worker(p, tmp_path, "family-room", "recipes"), *SAMPLE["public-post"])
    _, spec = started(p, "work-room")
    assert spec["gate"]["external"] == gates.room_external(gates.EXTERNAL, {"gates_off": ["public-post"]})


def test_t7_the_old_key_is_read_no_more_and_the_start_and_the_doctor_say_so(tmp_path, monkeypatch, caplog, tree, capsys):  # noqa: F811
    every = list(gates.EXTERNAL)
    s = gates.settings({"off": every})
    assert s == gates.settings({}) and s.external == gates.EXTERNAL
    said = ("[gates] off is read no more: every rule it named holds again; put its names in rooms.toml [defaults] gates_off and "
            "delete it")
    priv, state, *_ = tree                                                                  # the doctor names the old key
    (priv / "yerkd.toml").write_text(f"[gates]\noff = {json.dumps(every)}\n")
    assert doctor.main(priv, state) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.WORKING} {said}"]
    with caplog.at_level(logging.WARNING, logger="yerk.daemon"):
        y = daemon(tmp_path / "old", off=every)
    assert caplog.text.count(f"yerkd.toml {said}") == 1
    assert all(y.room_gates[n].external == gates.EXTERNAL for n in y.room_confs)             # an owner room with no gates_off too
    assert held(y, "own", "public-post") and held(y, "fam", "public-post") and held(y, "shop", "public-post")
    p = trusted(tmp_path / "workers", monkeypatch, off=every)
    for room in ("work-room", "family-room"):
        worker = started(p, room)
        assert refused(worker, *SAMPLE["public-post"]) and worker[1]["gate"]["external"] == gates.EXTERNAL, room
    y = daemon(tmp_path / "both", defaults=["login"], off=["public-post"])                 # gates_off alone is read
    assert held(y, "own", "public-post") and goes(y, "own", *SAMPLE["login"]) and held(y, "fam", "login")
    y = daemon(tmp_path / "own-empty", off=["public-post"], extra={"own2": "gates_off = []\n"})
    assert held(y, "own", "public-post") and held(y, "own2", "public-post")
    caplog.clear()
    daemon(tmp_path / "none", defaults=["login"])                                          # no key, nothing said
    assert "[gates] off" not in caplog.text


@pytest.mark.parametrize(("rooms", "gate", "out"), [
    ('[defaults]\ngates_off = ["text-out"]\n\n', "", False),                     # his rooms drop it: its report room too
    ("", '\n[gates]\noff = ["text-out"]\n', True),                               # the old key drops nothing
    ('[defaults]\ngates_off = []\n\n', '\n[gates]\noff = ["text-out"]\n', True),
    ("", "", True)])
def test_t8_the_texting_writer_follows_its_report_rooms_list(tmp_path, rooms, gate, out):
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (private / "texting").mkdir()
    listed(private / "texting")
    (private / "rooms.toml").write_text(rooms + (private / "rooms.toml").read_text().replace(
        "recall_days = 1\n", 'recall_days = 1\ngates_off = ["text-out"]\n'))   # another owner room's own list reaches nothing here
    (private / "yerkd.toml").write_text('[texting]\nmode = "live"\nreport = "example-room"\noutbox = "/Users/someone/outbox"\n'
                                        '\n[imessage]\nhost = "mac"\nsocket = "/Users/someone/bridge.sock"\n' + gate)
    (state := tmp_path / "state").mkdir()
    y = Yerkd(private, state)
    assert "text-out" not in y.room_gates["example-quiet"].external
    rid = waiting(y.ledger, "t-1")
    got = y.texting()
    send = got[-1].cr_frame.f_locals["self"]             # the sender, from its own task
    asyncio.run(send.start())
    for c in got:
        c.close()
    assert y.holds.out is out and send.hands.argv[-1:] == (["mac"] if out else [])
    assert y.ledger.texting_get(rid)["state"] == ("queued" if out else "dropped")


def test_t9_an_owner_rooms_own_list_replaces_the_default_whole(tmp_path):
    y = daemon(tmp_path / "empty", defaults=["public-post"], extra={"own2": "gates_off = []\n"})
    assert goes(y, "own", *SAMPLE["public-post"]) and held(y, "own2", "public-post")
    assert y.room_gates["own2"].external == gates.EXTERNAL
    y = daemon(tmp_path / "own", defaults=["public-post"], extra={"own2": 'gates_off = ["login"]\n'})
    assert held(y, "own2", "public-post") and goes(y, "own2", *SAMPLE["login"])
    assert held(y, "own", "login") and goes(y, "own", *SAMPLE["public-post"])


def test_t10_a_send_naming_no_room_holds_and_one_to_the_machine_room_passes(tmp_path):
    y = daemon(tmp_path, defaults=list(OTHERS))
    for rule in OTHERS:
        tool, ti = SAMPLE[rule]
        for to in ("nowhere", "discord:9999"):     # a send there refused before any hold (need 204): after the word it said no room
            want = ("send", "deny", "") if rule == "send-elsewhere" else ("approval", "hold", rule)
            assert ask(y, "own", tool, {**ti, "room": to}) == ("deny", want), (rule, to)
        assert goes(y, "own", tool, {**ti, "room": "mach"}) and goes(y, "own", tool, {k: v for k, v in ti.items() if k != "room"}), rule
    worker = (Path(tmp_path), {"room": "own", "gate": {"external": gates.room_external(gates.EXTERNAL, {"gates_off": list(OTHERS)})}})
    assert refused(worker, "mcp__yerk__send", {"room": "own2", "text": "Hello."})          # a worker reads no room: held, so refused
    assert not refused(worker, "mcp__yerk__send", {"room": "own", "text": "Hello."})       # its own room


FALSY = ('""', "false", "0", "[]")      # a privacy written empty or false: every reader takes a room with people all the same
FLY = ("Bash", {"command": "fly deploy --now", **BASH})
OWN_RULE = "\n[gates.external.{}]\ntool = \"^Bash$\"\ncommand = '^fly\\s+deploy\\b'\nwhat = \"an example deploy\"\n"   # an install's own rule
LIVE = ('[texting]\nmode = "live"\nreport = "example-room"\noutbox = "/Users/someone/outbox"\n'
        '\n[imessage]\nhost = "mac"\nsocket = "/Users/someone/bridge.sock"\n')


class Heard(Rec):
    """A room's channel that keeps what was posted to it."""

    def __init__(self) -> None:
        super().__init__()
        self.posted: list[tuple[str, str]] = []

    async def send_text(self, room: str, text: str, key: str | None = None, inbound: str = "") -> list[str]:
        self.posted.append((room, text))
        return ["m-1"]


def odd(tmp_path: Path, written: str) -> Yerkd:
    """The daemon with one more room, "odd", with people and its privacy written `written` (TOML as written), the owner's
    rooms doing without the three rules for another room."""
    return daemon(tmp_path, defaults=list(OTHERS), added=(("odd", f'privacy = {written}\npeople = [32]\nlayer = "odd"\n'),))


@pytest.mark.parametrize("rule", OTHERS)
@pytest.mark.parametrize("written", FALSY)
def test_t11_his_send_job_and_worker_toward_a_room_with_people_whose_privacy_is_written_empty_or_false_hold(tmp_path, written, rule):
    y = odd(tmp_path, written)
    assert not y.owner("odd") and "gates_off" not in y.room_confs["odd"] and y.room_gates["odd"].external == gates.EXTERNAL  # the load
    tool, ti = SAMPLE[rule]
    assert ask(y, "own", tool, {**ti, "room": "odd"}) == ("deny", ("approval", "hold", rule)), (written, rule)
    assert ask(y, "own", tool, {**ti, "room": "discord:4105"}) == ("deny", ("approval", "hold", rule)), (written, rule)   # by its channel


@pytest.mark.parametrize("written", FALSY)
def test_t12_his_words_never_reach_that_rooms_channel_with_no_word(tmp_path, written):
    y = odd(tmp_path, written)
    y.add_room("own", Heard())
    y.add_room("odd", there := Heard())
    text = "The example owner's own words."
    if goes(y, "own", "mcp__yerk__send", {"room": "odd", "text": text}):           # the hook passed it: the tool runs
        out = asyncio.run(y.tool_send("odd", text, "", "own", made=config.audience("own", y.room_confs["own"])))
        assert out.get("ok"), out
    assert there.posted == [], (written, "the owner's words were posted in a room with people, and nobody said the word")


@pytest.mark.parametrize("key", ["gates_off", "yerkd.toml [gates] off"])                  # the old key: read no more, so every rule is
def test_t13_an_installs_own_rule_under_a_built_ins_name_is_kept_in_his_rooms(tmp_path, key):
    conf = {"defaults": ["public-post"]} if key == "gates_off" else {"off": ["public-post"]}
    y = daemon(tmp_path, gate=OWN_RULE.format("public-post"), **conf)
    assert y.gates.external["public-post"]["command"] == r"^fly\s+deploy\b"        # the install's own, in the built-in's place
    for room in ("own", "fam"):
        assert ask(y, room, *FLY) == ("deny", ("approval", "hold", "public-post")), (key, room)


@pytest.mark.parametrize("key", ["gates_off", "yerkd.toml [gates] off"])
def test_t14_an_installs_own_rule_under_its_own_name_is_never_dropped_in_his_rooms(tmp_path, key):
    conf = {"defaults": ["deploy", "public-post"]} if key == "gates_off" else {"off": ["deploy", "public-post"]}
    y = daemon(tmp_path, gate=OWN_RULE.format("deploy"), **conf)
    assert ask(y, "own", *FLY) == ("deny", ("approval", "hold", "deploy")), key
    assert goes(y, "own", *SAMPLE["public-post"]) is (key == "gates_off"), key        # the built-in named beside it is dropped


@pytest.mark.parametrize(("rooms", "gate", "red", "orange"), [
    ("", "", False, False),                                                                    # neither key
    ('[defaults]\ngates_off = ["text-out"]\n\n', "", True, False),                             # its report room's gates_off
    ("", '\n[gates]\noff = ["text-out"]\n', False, True),                                      # the old key: it drops nothing
    ('[defaults]\ngates_off = []\n\n', '\n[gates]\noff = ["text-out"]\n', False, True),
    ('[defaults]\ngates_off = ["text-out"]\n\n', '\n[gates]\noff = ["login"]\n', True, True)])  # its gates_off alone, the old key beside it
def test_t15_the_doctors_texting_line_reads_its_report_rooms_gates_off_alone(tmp_path, rooms, gate, red, orange):
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (state := tmp_path / "state").mkdir()
    (private / "rooms.toml").write_text(rooms + (private / "rooms.toml").read_text())
    (private / "yerkd.toml").write_text(LIVE + gate)
    said = doctor.run(private, state, dry=True)
    assert any("[texting] live with text-out off for its report room" in x for x in said) is red, said
    assert any("[gates] off is read no more" in x for x in said) is orange, said


@pytest.mark.parametrize("dropped", [None, list(OTHERS)], ids=["no-gates-off", "three-dropped"])
@pytest.mark.parametrize("rule", OTHERS)
@pytest.mark.parametrize("written", FALSY)
def test_t16_a_send_job_or_worker_toward_the_machine_room_from_a_room_with_people_whose_privacy_is_written_empty_or_false_holds(
        tmp_path, written, rule, dropped):
    y = daemon(tmp_path, defaults=dropped, added=(("odd", f'privacy = {written}\npeople = [32]\nlayer = "odd"\n'),))
    assert not y.owner("odd") and y.room_gates["odd"].external == gates.EXTERNAL     # the load: a room with people, every rule
    tool, ti = SAMPLE[rule]
    for to in ("mach", "discord:4104"):                                             # the machine room, by name and by its channel
        call = {**ti, "room": to}
        assert ask(y, "odd", tool, call) == ("deny", ("approval", "hold", rule)), (written, rule, to)
        assert ask(y, "fam", tool, call) == ("deny", ("approval", "hold", rule)), (rule, to)    # a family room's, written out: held
        assert goes(y, "own", tool, call), (rule, to)                               # the owner's own line there: no word
