"""Checks a deploy that meets a settings file yerkd would not start from (setup.unfit): no restart, the old yerkd goes on, the card and the row say which file
and which line, and the need whose deploy it was goes again once the file is mended. The file breaks while the deploy waits, while its checks run, or before it
begins; it does not read, or it reads and a start refuses it. And a yerkd.toml that does not read leaves /status answering, so whatever waits on that answer
ends at once and says the line. What a start asks once its Yerkd is made and before its first task is asked by the same look, held to that start itself: an
emptied rooms.toml, a [discord] table that is not whole. And a setting's restart asks all of it as a deploy does. The rooms, their turns, the unit and the
clock are stand-ins; git is a real repository."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tomllib
from types import SimpleNamespace

import pytest
from fake_channel import ConsoleChannel
from test_deploy import Fake, layer, repo, rows, where
from test_observe import FAKE
from test_deploy_hold import GUEST, box, no_unit, seed  # noqa: F401  (no_unit: no test here reaches a real unit)
from test_jobs import FakeSystemd
from test_needs_pipeline import OWN_UNIT, host_tmp, pipe, row, shipping  # noqa: F401
from test_restart_waits import BROKEN, FILES, OWN, WORD, install  # noqa: F401
from test_texting_link import listed

from yerk_ai import cli, config, deploy, doctor, erase, jobs, memory, scope, setup, status, texting, words
from yerk_ai.channels import discord as dmod
from yerk_ai.accounts import load_accounts
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, rooms as rooms_of
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger

NO_LIST = f'\n[rooms.{WORD}]\nchannel = "discord:7"\nprivacy = "family"\npeople = "{WORD}"\n'       # it reads, and a start refuses it: at its fifth line
SHUT = f"{words.PLAIN} yerkd would not start on it"


def breaks(b, file, how="not-toml"):
    """`file` broken in the way `how`: the line the card has for it."""
    p = b.priv / file
    if how == "no-list":
        whole = p.read_text() if p.is_file() else ""
        p.write_text(whole + NO_LIST)
        return f"{words.PLAIN} {file} stops a start at line {whole.count(chr(10)) + 5}"
    p.write_bytes(BROKEN[how][0].encode("utf-8", "surrogateescape"))
    return f"{words.PLAIN} {file} does not read at line {BROKEN[how][1]}"


@pytest.mark.parametrize(("file", "how"), [(f, "not-toml") for f in FILES] + [("yerkd.toml", "cut-off"), ("rooms.toml", "no-text"), ("rooms.toml", "no-list")])
def test_a_file_that_breaks_while_a_deploy_waits_restarts_nothing_and_its_line_is_said(box, file, how):  # noqa: F811
    """The new yerkd met the file, did not come up, and the way back started the old one on the same file: every room was down. Now the old one goes on where it
    is, the checkout too, and nothing the file holds is on the card or in the row."""
    b, said = box({GUEST: True}, wait_rooms=[GUEST]), []
    b.clock.then = [(600.0, lambda: said.append(breaks(b, file, how))), (900.0, b.turn(GUEST, False))]
    assert b.deploy() == 1 and (b.went, b.restarts, where(b.tree)) == ([], [], ("main", b.ids[0]))
    assert b.posts[-1] == [f"{words.NOT_DONE} not deployed", said[0], SHUT, f"{words.PLAIN} fast tests skipped", f"{words.PLAIN} waited 15 min for guest-a"]
    got = Ledger(b.state / "ledger.sqlite").rows(10, "deploys")
    assert [(r["kind"], r["outcome"], r["after"], r["cut"]) for r in got] == [("deploy", "gave up", b.ids[1], 0)] and got[0]["note"].startswith(f"{said[0]}; {SHUT}; ")
    assert WORD not in str(b.posts) + str(got)


@pytest.mark.parametrize(("file", "how"), [(f, "not-toml") for f in FILES] + [("rooms.toml", "no-list")])
def test_a_deploy_asked_on_a_broken_file_is_refused_before_its_checks_run(box, file, how):  # noqa: F811
    b, ran = box({GUEST: False}), []
    said = breaks(b, file, how)
    assert b.deploy(tests=True, wall=lambda argv, **k: ran.append(argv)) == 1 and ran == b.went == []
    assert b.posts == [[f"{words.NOT_DONE} not deployed", said, SHUT]] and where(b.tree) == ("main", b.ids[0])
    assert [(r["outcome"], r["before"], r["note"]) for r in Ledger(b.state / "ledger.sqlite").rows(10, "deploys")] == [("gave up", b.ids[0], f"{said}; {SHUT}")]


def test_a_file_that_breaks_while_the_checks_run_is_what_the_deploy_gave_up_on(box):  # noqa: F811
    """The checks read the private folder too, so they fail on such a file: no fault of the change they were run for."""
    b, said = box({GUEST: False}), []

    def wall(argv, **k):
        said[:] = [breaks(b, "rooms.toml")]
        return deploy.subprocess.CompletedProcess(argv, 1, "/a/tests/test_budget.py:9: AssertionError: no such room\n", "")
    assert b.deploy(tests=True, wall=wall) == 1 and b.went == []
    assert b.posts[-1][:3] == [f"{words.NOT_DONE} not deployed", said[0], SHUT] and [r[3] for r in rows(b.state)] == ["gave up"]
    shutil.copy(EXAMPLE_PRIVATE / "rooms.toml", b.priv / "rooms.toml")                     # and with every file whole they fail as ever
    assert b.deploy(tests=True, wall=lambda argv, **k: deploy.subprocess.CompletedProcess(argv, 1, "", "")) == 1
    assert [r[3] for r in rows(b.state)] == ["gave up", "tests failed"]


@pytest.mark.parametrize("when", ["at-the-start", "in-the-wait"])
def test_a_jobs_file_that_does_not_read_refuses_no_deploy_and_nor_does_a_file_mended_in_time(box, when):  # noqa: F811
    """yerkd starts with a jobs.toml it cannot read, and says so itself."""
    b = box({GUEST: True}, wait_rooms=[GUEST])
    whole = (b.priv / "rooms.toml").read_text()
    b.clock.then = [(300.0, lambda: breaks(b, "rooms.toml")), (600.0, lambda: (b.priv / "rooms.toml").write_text(whole)), (900.0, b.turn(GUEST, False))]
    if when == "in-the-wait":
        b.clock.then.insert(0, (60.0, lambda: breaks(b, "jobs.toml", "no-text")))
    else:
        breaks(b, "jobs.toml", "no-text")
    assert b.deploy() == 0 and b.went == [900.0] and rows(b.state) == [("deploy", b.ids[0], b.ids[1], "proven", 0)]
    assert not [x for x in b.posts[-1] if ".toml" in x or x == SHUT]


@pytest.mark.parametrize(("nth", "back"), [(1, True), (1, False), (2, False)], ids=["the-old-one-comes-up", "neither-does", "it-breaks-behind-the-proof"])
def test_a_rollback_runs_on_a_broken_file_and_its_card_names_it(box, nth, back):  # noqa: F811
    """The file breaks as the new yerkd starts, or as the old one does, so the look before the restart could not see it: yerkd is down by then, and the way back
    runs whatever the file says."""
    b, said = box({GUEST: False}, proof_seconds=0), []
    b.connected = lambda commit: commit == b.ids[0] and back
    real = b.restart

    def restart():
        if len(b.restarts) + 1 == nth:
            said.append(breaks(b, "rooms.toml"))
        return real()
    b.restart = restart
    looks, real_look = [], setup.unfit

    def look(*a):                                        # none stands between the failed proof and the restart of the old one, whatever it would come to
        looks.append(len(b.restarts))
        return real_look(*a)
    setattr(setup, "unfit", look)
    try:
        assert b.deploy() == (1 if back else 2) and b.restarts == [b.ids[1], b.ids[0]]
    finally:
        setattr(setup, "unfit", real_look)
    assert looks == [0, 0, 2]
    card = b.posts[-1]
    assert card[0] == f"{words.NOT_DONE} {b.ids[1][:7]} failed its proof" and card.count(said[0]) == 1 and card.index(SHUT) == card.index(said[0]) + 1
    assert [r[3] for r in rows(b.state)] == ["proof failed", "proven" if back else "proof failed"]


def test_a_need_whose_deploy_met_a_broken_file_waits_unblamed_and_goes_again_once_it_is_whole(pipe, tmp_path, monkeypatch):  # noqa: F811
    """The deploy itself, on a scratch tree with a stand-in unit, writes the row the pipeline reads. The need was held for it and every need behind it: now it is
    merged again, no deploy is asked for while the file is broken, which is said once, and the first tick after asks for one."""
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["at_once"] = 2                       # above 1 a failed deploy pauses the land line too
    monkeypatch.setattr(deploy.scope, "group", lambda pid="self": f"/app.slice/{OWN_UNIT}.service")      # run in the need's own unit
    (y.state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    (sub := tmp_path / "deploys").mkdir()
    tree, ids = repo(sub)
    y.private, _ = layer(sub, tree)
    whole = (y.private / "rooms.toml").read_text()
    (y.private / "rooms.toml").write_text(BROKEN["not-toml"][0])
    day, f = shipping(y, "e" * 40, 30.0), Fake(tree)
    assert deploy.run(y.private, y.state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=lambda s: None) == 1
    lines = len(rec.lines)
    for _ in range(4):
        asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["unit"], units.argv, y.pipeline.paused()) == ("merged", "", [], False)
    assert rec.lines[lines:] == [f"{words.WORKING} need 1: PR 7 is not deployed yet: rooms.toml does not read at line 3, and yerkd would not start on it; it goes once "
                                 "that is mended"]
    (y.private / "rooms.toml").write_text(whole)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and len(units.argv) == 1 and rec.lines[lines + 1:] == [words.NEED_DEPLOYING.format(n=1, pr=7)]
    # broken once more behind the next one: said again
    asyncio.run(y.pipeline.set(row(y, day), {"state": "merged", "unit": ""}))
    (y.private / "accounts.toml").write_text("[accounts.one]\n")
    looked, real = [], setup.brings
    monkeypatch.setattr(setup, "brings", lambda *a: looked.append(1) or real(*a))
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert len(units.argv) == 1 and rec.lines[lines + 2:] == [words.NEED_DEPLOY_WAITS.format(n=1, pr=7, why="accounts.toml stops a start at line 1")]
    assert len(looked) == 1, "the line is looked for as it is said, not on every tick"


def test_a_card_reaches_the_machine_room_while_rooms_toml_does_not_read(pipe, tmp_path):  # noqa: F811
    """The deploy cannot read which room that is, and yerkd runs with it: it posts there and nowhere else."""
    y, rec, *_ = pipe
    (tmp_path / "rooms.toml").write_text(BROKEN["not-toml"][0])
    sent = []

    async def send_text(room, text, key=None):
        sent.append((room, text, key))
        return ["m-1"]
    rec.send_text = y.channels["example-room"].send_text = send_text
    assert deploy.say(tmp_path, y.state, ["a", "b"], lambda p: asyncio.run(y.control(p)), key="k") == 1
    assert sent == [("ops-room", "a\nb", "k")]
    assert asyncio.run(y.control({"machine": {"room": "example-room", "text": "c"}}))["ok"] is False and len(sent) == 1


ROOMS = """[defaults]
allow = []

[rooms.one]
channel = "discord:1"
privacy = "owner"

# the room of a family
[rooms.two]
channel = "discord:2"
privacy = "family"
layer = "two"
people = [
  "11",
  "12",
]

[rooms.three]
channel = "discord:3"
privacy = "owner"
"""
ACCOUNTS = '[accounts.one]\n# its folder\nconfig_dir = "/a/one"\n\n[accounts.two]\nconfig_dir = "/a/two"\norder = 2\n\n[accounts.three]\nconfig_dir = "/a/three"\n'
YERKD = '[deploy]\nwait_rooms = []\n\n[location]\nfile = "fixes.jsonl"\nstale_after = "3h"\n\n[memory]\ntimezone = "UTC"\n'


@pytest.mark.parametrize(("file", "old", "new", "line"), [
    ("rooms.toml", 'privacy = "family"', 'privacy = "owner"', 13),                     # people in an owner's room: the line that lets them in
    ("rooms.toml", '  "12",', '  "a name",', 13),                                       # inside a list of lines: the one it begins at
    ("rooms.toml", 'channel = "discord:3"', 'channel = "discord:3"\nwatch = "discord:1"', 20),
    ("rooms.toml", "allow = []", 'allow = "web"', 2),
    ("rooms.toml", 'layer = "two"\n', "", 12),                                          # a room with people and no folder of its own
    ("rooms.toml", 'channel = "discord:3"', 'channel = "discord:3"\nread = "~/notes"', 20),
    ("rooms.toml", 'channel = "discord:3"', 'channel = "discord:3"\nread = ["/"]', 20),
    ("rooms.toml", 'channel = "discord:3"', 'channel = "discord:3"\nalso = ["~/nowhere"]', 20),
    ("rooms.toml", 'privacy = "owner"\n\n# the room', 'privacy = "owner"\n[rooms.one.mcp.yerk-web]\ncommand = "node"\n\n# the room', 7),
    ("accounts.toml", 'config_dir = "/a/two"', 'config_dri = "/a/two"', 5),             # nothing on a line of its own: the table it is missing from
    ("accounts.toml", "order = 2", 'order = "last"', 7),
    ("yerkd.toml", '"3h"', '"soon"', 6), ("yerkd.toml", '"UTC"', '"Mars/Base"', 9), ("yerkd.toml", "\n[location]", '\n[workers]\nhome = "shut"\n[location]', 5)])
def test_a_file_a_start_refuses_is_named_with_the_line_that_makes_it(tmp_path, file, old, new, line):
    """Read as a start reads them, with every other file whole; and nothing the start says of it, which quotes the file, is passed on."""
    whole = {"rooms.toml": ROOMS, "accounts.toml": ACCOUNTS, "yerkd.toml": YERKD}
    (tmp_path / "state").mkdir()
    for f, text in whole.items():
        (tmp_path / f).write_text(text)
    assert setup.unfit(tmp_path, tmp_path / "state") == ""
    assert whole[file].count(old) == 1
    (tmp_path / file).write_text(whole[file].replace(old, new))
    assert setup.unfit(tmp_path, tmp_path / "state") == f"{file} stops a start at line {line}"


TRUSTED = '\n[rooms.shed]\nchannel = "discord:9"\nprivacy = "family"\nshell = "trusted"\ntools = ["Bash"]\nlayer = "."\n'


@pytest.mark.parametrize("text", ["", 'read = "~/notes"\n', 'also = "~/notes"\n', 'mcp = "web"\n', "people = 5\n", "read = [5]\n", 'watch_audit = "on"\n', TRUSTED,
                                  'effort = "high"\nread = ["~/a-folder-of-notes"]\n'])
def test_the_look_says_no_to_the_rooms_a_start_says_no_to_and_to_no_other(tmp_path, text):
    """Held to a start itself: a yerkd made on a private folder with that in a room of it."""
    held_to_a_start(tmp_path, "rooms.toml", text if text == TRUSTED else f'\n[rooms.shed]\nchannel = "discord:9"\n{text}')


@pytest.mark.parametrize("text", ['[style]\ndialect = "bruv"\n', '[deletes]\nkeep = "~/Documents"\n', '[workers]\nhome = "shut"\n', '[workers]\nscratch = "here"\n',
                                  '[workers]\ncap_minutes = "long"\n', '[gates]\nretired_marks = "x"\n', '[http]\nport = "x"\n', '[memory]\ntimezone = "Mars/Base"\n',
                                  '[style]\ndialect = ["bruv"]\n[workers]\nhome = "needs"\n[http]\nport = 0\n[deletes]\nkeep = ["~/Documents/**"]\n'])
def test_the_look_says_no_to_the_yerkd_toml_a_start_says_no_to_and_to_no_other(tmp_path, monkeypatch, text):
    monkeypatch.setattr(words, "dialect", lambda own: None)          # a start's own words stay out of the other tests
    held_to_a_start(tmp_path, "yerkd.toml", text)


def held_to_a_start(tmp_path, file, text):
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    (tmp_path / "state").mkdir()
    with (priv / file).open("a") as f:
        f.write(text)
    said = setup.unfit(priv, tmp_path / "state")
    try:
        Yerkd(priv, tmp_path / "state")
        starts = True
    except (Exception, SystemExit):
        starts = False
    assert (said == "") == starts and (starts or said.startswith(f"{file} stops a start at line ")), said


def test_the_look_at_the_files_changes_nothing_a_running_yerkd_holds(tmp_path):
    """The pipeline asks for it in yerkd itself: whose the files in each room's inbox are stays as that yerkd started with, whatever rooms.toml says by now."""
    (tmp_path / "state").mkdir()
    (tmp_path / "rooms.toml").write_text(ROOMS)
    before = dict(memory.INBOXES)
    assert setup.unfit(tmp_path, tmp_path / "state") == "" and memory.INBOXES == before


def test_a_long_file_a_start_refuses_is_read_a_room_at_a_time_and_not_a_line(tmp_path, monkeypatch):
    """Sixty rooms and the fault in the first of them: each cut is a parse of all of it, so it is one a room, and then one a line of that room alone."""
    looks, real = [], setup.starts
    monkeypatch.setattr(setup, "starts", lambda *a: looks.append(1) or real(*a))
    (tmp_path / "state").mkdir()
    many = "".join(f'[rooms.r{n}]\nchannel = "discord:{n}"\n' + "# a line of words\n" * 6 + 'privacy = "owner"\n\n' for n in range(1, 61))
    (tmp_path / "rooms.toml").write_text(many.replace('privacy = "owner"', 'people = "me"', 1))
    assert setup.unfit(tmp_path, tmp_path / "state") == "rooms.toml stops a start at line 9" and len(looks) < 60 + 12


# yerkd.toml, which /status reads at every ask: while it does not read yerkd answers all the same, with what it started with
STARTED = """[backup]
path = "../kept"

[limits]
uncapped = true

[models]
quick = "claude-haiku-5-5"
"""


@pytest.fixture
def running(tmp_path):
    """A yerkd of the example layer with a yerkd.toml of its own, one of its rooms in a turn, a backup in the folder that file names."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    (priv / "yerkd.toml").write_text(STARTED)
    (tmp_path / "kept").mkdir()
    (tmp_path / "kept" / "yerk-20260101-030000.tar").write_bytes(b"a")
    (tmp_path / "state").mkdir()
    y = Yerkd(priv, tmp_path / "state")
    for name in ("example-room", "example-quiet"):
        y.add_room(name, ConsoleChannel())
    y.rooms["example-room"].busy = True
    return y


def test_status_answers_while_yerkd_toml_does_not_read_with_the_line_and_all_it_had(running):  # noqa: F811
    """It was a traceback and no answer, for as long as the file was broken. What the answer needs of the file is as yerkd started with it, and the line goes with
    the first ask after the file is mended."""
    y, file = running, running.private / "yerkd.toml"

    def asked():
        s = asyncio.run(y.status_now({}))
        return s, {k: v for k, v in s.items() if k in ("rooms", "running", "workers", "accounts", "stalls", "backup", "spend", "commit", "connected")}
    whole, had = asked()
    assert "unread" not in whole and had["backup"]["name"] == "yerk-20260101-030000.tar" and had["spend"] and [r["busy"] for r in had["rooms"]] == [True, False]
    for how, (text, line) in BROKEN.items():
        file.write_bytes(text.encode("utf-8", "surrogateescape"))
        s, has = asked()
        assert s["unread"] == f"yerkd.toml does not read at line {line}" and has == had, how
        red = f"{words.NOT_DONE} yerkd.toml does not read at line {line}"
        cards = [status.card(s), status.room_card(s, "example-room")]
        assert cards[0][1] == red and cards[1][-1] == red and WORD not in json.dumps(s) + str(cards), how
        assert [[x for x in c if x != red] for c in cards] == [status.card({**whole, "at": s["at"], "units": s["units"]}), status.room_card({**whole, "at": s["at"]}, "example-room")]
    file.write_text(STARTED)
    assert "unread" not in asked()[0] and asked()[1] == had
    file.unlink()                                        # none there is no broken one: as ever, nothing of it is read
    s, has = asked()
    assert "unread" not in s and "spend" not in s and has["rooms"] == had["rooms"]


def test_yerk_status_with_no_yerkd_running_says_the_line_too(running, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))         # the card's /usage call, never the real one
    y = running
    (y.private / "yerkd.toml").write_text(BROKEN["not-toml"][0])
    folders = ["--private", str(y.private), "--state", str(y.state)]
    assert cli.main(["status", *folders]) == 0
    assert capsys.readouterr().out.splitlines()[1] == f"{words.NOT_DONE} yerkd.toml does not read at line 3"
    assert cli.main(["status", "--json", *folders]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["unread"] == "yerkd.toml does not read at line 3" and doc["version"] and WORD not in str(doc)


def asks(b, y):
    """yerkd's own answer to a deploy that asks, with the rooms and the rebuild of the Box `b`: none where yerkd has none, as status.ask reads it."""
    def ask(state):
        try:
            s = asyncio.run(y.status_now({}))
        except Exception:
            return None
        return {**b.ask(state), **{k: v for k, v in s.items() if k == "unread"}}
    return ask


@pytest.mark.parametrize("held", ["a-turn", "a-rebuild"])
def test_a_deploy_that_waits_ends_at_the_first_look_after_yerkd_toml_broke(box, tmp_path, held):  # noqa: F811
    """yerkd gave no status then, so the wait ran to its cap, an hour, whatever it waited for, and said only that yerkd did not answer."""
    b = box({GUEST: held == "a-turn"}, wait_rooms=[GUEST], wait_most=60, cap_minutes=5)
    b.rebuilding = held == "a-rebuild"
    (tmp_path / "s").mkdir()
    y, said = Yerkd(b.priv, tmp_path / "s"), []
    b.clock.then = [(12.0, lambda: said.append(breaks(b, "yerkd.toml")))]
    assert b.deploy(ask=asks(b, y)) == 1 and b.went == [] and b.clock.now - b.clock.start == 15.0
    assert b.posts[-1] == [f"{words.NOT_DONE} not deployed", said[0], SHUT, f"{words.PLAIN} fast tests skipped",
                           *([f"{words.PLAIN} waited 15 s for guest-a"] if held == "a-turn" else [])]
    assert [r[3] for r in rows(b.state)] == ["gave up"]


def test_a_rollback_goes_while_yerkd_says_nothing_and_while_it_says_that_yerkd_toml_does_not_read(box):  # noqa: F811
    """The end of a wait on such a file is a deploy's and a setting's restart's alone: for a rollback either would leave every room down."""
    for says in (None, "yerkd.toml does not read at line 3"):
        b = box({GUEST: False}, proof_seconds=0)
        real = b.ask
        b.ask = lambda state, real=real, b=b, says=says: real(state) if b.commit == b.ids[0] else says and {**real(state), "connected": False, "unread": says}
        assert b.deploy() == 1 and b.restarts == [b.ids[1], b.ids[0]] and where(b.tree) == ("main", b.ids[0])
        assert [(r[0], r[3]) for r in rows(b.state)] == [("deploy", "proof failed"), ("rollback", "proven")]


def test_a_file_mended_as_a_waiting_deploy_met_it_never_lets_the_deploy_over_a_turn(box, tmp_path):  # noqa: F811
    """The look at yerkd's answer ends the wait, and the file is whole again by the look at the files: the deploy gives up, since the turn still runs."""
    b = box({GUEST: True}, wait_rooms=[GUEST], wait_most=60, cap_minutes=5)
    (tmp_path / "s").mkdir()
    y, whole = Yerkd(b.priv, tmp_path / "s"), (b.priv / "yerkd.toml").read_text()
    b.clock.then = [(12.0, lambda: breaks(b, "yerkd.toml"))]
    real = asks(b, y)

    def ask(state):
        s = real(state)
        (b.priv / "yerkd.toml").write_text(whole)
        return s
    assert b.deploy(ask=ask) == 1 and b.went == [] and [r[3] for r in rows(b.state)] == ["gave up"]
    assert b.posts[-1][1:3] == [f"{words.PLAIN} waited 15 s and gave up", f"{words.PLAIN} yerkd.toml does not read at line 3"]


def test_a_setting_s_restart_that_waits_ends_at_the_first_look_too(install, tmp_path, monkeypatch):  # noqa: F811
    i = install({GUEST: True}, start="12:00", wait_rooms=[GUEST], wait_most=60, cap_minutes=5)
    (tmp_path / "s").mkdir()
    shutil.copy(EXAMPLE_PRIVATE / "rooms.toml", i.priv)
    shutil.copy(EXAMPLE_PRIVATE / "accounts.toml", i.priv)
    y = Yerkd(i.priv, tmp_path / "s")
    monkeypatch.setattr(setup.status, "ask", asks(SimpleNamespace(ask=i.status), y))
    i.ask()
    i.clock.then = [(12.0, lambda: breaks(i, "yerkd.toml"))]
    code, said, _ = i.run()
    assert (code, i.went, i.clock.now - i.clock.start) == (1, [], 15.0)
    assert said[-1] == (f"{words.PLAIN} waited 15 s and gave up, yerkd.toml does not read at line 3: not restarted; the files stay as written and yerkd's next "
                        "start reads them")


def test_yerk_setup_list_says_the_line_and_lists_what_it_can(tmp_path, capsys):
    """It ended in a traceback. An entry that writes nothing in yerkd.toml is listed as ever; one that does, or that needs such a one on, is not known."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    folders = ["--private", str(priv), "--state", str(tmp_path / "state")]
    assert cli.main(["setup", "list", *folders]) == 0
    whole = capsys.readouterr().out.splitlines()
    (priv / "yerkd.toml").write_text(BROKEN["not-toml"][0])
    assert cli.main(["setup", "list", *folders]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{words.NOT_DONE} yerkd.toml does not read at line 3" and out[-1] == whole[-1] and WORD not in str(out)
    tab, names = setup.menu(), lambda lines: [x.split(":")[0].split(" ")[1] for x in lines]
    assert names(out[1:-1]) == names(whole[:-1])
    unknown = [n for n, x in zip(names(out[1:-1]), out[1:-1]) if ": not known until yerkd.toml reads. " in x]
    own = {n for n in setup.entries(tab) if tab[n].get("yerkd")}
    assert set(unknown) == own | {n for n in setup.entries(tab) if own & set(tab[n].get("requires", []))} and own
    assert [x for x in out[1:-1] if ": not known" not in x] == [x for n, x in zip(names(whole[:-1]), whole[:-1]) if n not in unknown]


# what a start asks of yerkd.toml and rooms.toml once its Yerkd is made and before its first task (Yerkd.dial): the look asks it too
DISCORD = '[discord]\ntoken_file = "bot.token"\nowner = 7\n'
NO_CHANNEL = "no room has a discord:<channel id> in rooms.toml"
ONE = '[rooms.one]\nchannel = "discord:11"\n'


def on_discord(priv, state, yerkd=DISCORD, rooms=ONE):
    """An install that runs on Discord: `priv`'s files, its bot's token among them."""
    priv.mkdir(parents=True, exist_ok=True)
    state.mkdir(exist_ok=True)
    (priv / "accounts.toml").write_text(ACCOUNTS)
    (priv / "bot.token").write_text("not-a-token\n")
    (priv / "empty.token").write_text("\n")
    (priv / "yerkd.toml").write_text(yerkd)
    (priv / "rooms.toml").write_text(rooms)
    return priv, state


def looked(priv, state):
    """(the file, why) as the look has it of these files."""
    return Yerkd.refuses(priv, state, setup.read(priv / "yerkd.toml"), load_accounts(priv / "accounts.toml"), rooms_of(priv))


def started(monkeypatch, priv, state):
    """What ends yerkd's own start on these files once its Yerkd is made, in its words; "" where its tasks begin, each over at once."""
    async def at_once(*a, **k):
        return None
    monkeypatch.setattr(dmod.discord, "Client", lambda **k: SimpleNamespace(event=lambda f: f))
    monkeypatch.setattr(dmod.DiscordChannel, "start", at_once)
    y = Yerkd(priv, state)
    for owner, name in ((y, "serve_http"), (y, "reap"), (y, "keep_meters"), (y.beat, "tick"), (y.pipeline, "watch")):
        monkeypatch.setattr(owner, name, at_once)
    monkeypatch.setattr(y.workers, "begin", lambda loop: None)
    try:
        asyncio.run(y.run_discord())
    except (Exception, SystemExit) as e:
        return str(e)
    return ""


@pytest.mark.parametrize(("yerkd", "rooms", "line"), [
    ("[discord]\nowner = 7\n", ONE, 1), ('discord = "on"\n', ONE, 1), ('[discord]\ntoken_file = "nowhere"\n', ONE, 2), ('[discord]\ntoken_file = "empty.token"\n', ONE, 2),
    (DISCORD + 'webhook_burst = "many"\n', ONE, 4), (DISCORD + 'test_senders = ["me"]\n', ONE, 4), (DISCORD + 'reveal_seconds = "soon"\n', ONE, 4),
    (DISCORD + '[watch]\nassistants = "x"\n', ONE, 5), (DISCORD + '[watch]\nassistants = ["7"]\n', ONE, 5), (DISCORD + '[imessage]\npoll_seconds = "often"\n', ONE, 5),
    ('texting = "on"\n' + DISCORD, ONE, 3)],
    ids=["no-token-named", "no-table", "no-token-there", "empty-token", "burst", "senders", "reveal", "assistants", "the-owner-an-assistant", "poll", "texting"])
def test_a_yerkd_toml_a_start_ends_on_behind_its_yerkd_is_refused_in_the_start_s_own_words(tmp_path, monkeypatch, yerkd, rooms, line):
    """The look asked what `Yerkd(...)` asks, so each of these passed it: the unit was restarted, and no yerkd came up."""
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", yerkd, rooms)
    file, why = looked(priv, state)
    assert file == "yerkd.toml" and why and started(monkeypatch, priv, state) == why
    assert setup.unfit(priv, state) == f"yerkd.toml stops a start at line {line}"


@pytest.mark.parametrize(("rooms", "line", "says"), [
    ("", 1, NO_CHANNEL), ("[defaults]\nallow = []\n", 1, NO_CHANNEL), ('[rooms.one]\nprivacy = "owner"\n', 1, NO_CHANNEL), (ONE.replace("discord:", "console:"), 1, NO_CHANNEL),
    (ONE.replace("11", "CHANNEL_ID"), 1, NO_CHANNEL), (ONE + 'copy_tail = "x"\n', 3, "rooms.toml: one: invalid literal for int() with base 10: 'x'"),
    (ONE + "accounts = 5\n", 3, "rooms.toml: one: 'int' object is not iterable")],
    ids=["emptied", "no-room", "no-channel", "another-channel", "no-id", "a-word-for-a-number", "accounts-no-list"])
def test_a_rooms_toml_a_start_ends_on_behind_its_yerkd_is_refused_in_the_start_s_own_words(tmp_path, monkeypatch, rooms, line, says):
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", rooms=rooms)
    assert looked(priv, state) == ("rooms.toml", says) and started(monkeypatch, priv, state) == says
    assert setup.unfit(priv, state) == f"rooms.toml stops a start at line {line}"


@pytest.mark.parametrize(("yerkd", "rooms"), [
    (DISCORD, ONE), (DISCORD.replace("7", '"me"') + 'commands = "maybe"\n', ONE), (DISCORD, ONE + '\n[rooms.two]\nchannel = "console"\ncopy_tail = "x"\n'),
    (DISCORD + 'reveal_seconds = "30"\ntest_senders = ["55"]\n[imessage]\npoll_seconds = 0\n[watch]\nassistants = ["51"]\n', ONE + "copy_tail = 9000\n")])
def test_the_look_says_yes_to_the_discord_a_start_goes_on_with(tmp_path, monkeypatch, yerkd, rooms):
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", yerkd, rooms)
    assert setup.unfit(priv, state) == "" == started(monkeypatch, priv, state)


@pytest.mark.parametrize("rooms", [ONE, "", '[rooms.one]\nchannel = "console"\n'], ids=["a-channel", "emptied", "none"])
def test_an_install_with_no_discord_is_asked_nothing_of_it(tmp_path, monkeypatch, rooms):
    """Its deploys go as they went; and yerkd's own start says of it what it said, from the place the look does not ask."""
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", '[memory]\ntimezone = "UTC"\n', rooms)
    assert setup.unfit(priv, state) == ""
    assert started(monkeypatch, priv, state).startswith("yerkd.toml: no [discord] token_file; write the [discord] table from README.md, Install, ")


def serves(state, **over):
    """<state>/yerkd.json as a yerkd that serves Discord there writes it; this process stands in for that yerkd."""
    state.mkdir(exist_ok=True)
    (state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "born": scope.born(os.getpid()), "port": 1, "mode": "discord", **over}))


NO_TABLE = "yerkd.toml: no [discord] token_file; write the [discord] table from README.md, Install, with the bot's token in a 0600 file under the private folder's secrets/"


@pytest.mark.parametrize(("yerkd", "line"), [("", 1), ('[memory]\ntimezone = "UTC"\n', 1), ("# none yet\n", 1), ('[style]\ndialect = []\n\n[discord]\nowner = 7\n', 4)],
                         ids=["emptied", "another-table", "a-comment", "no-token-named"])
def test_a_yerkd_toml_that_lost_its_discord_is_refused_while_a_yerkd_serves_discord(tmp_path, monkeypatch, yerkd, line):
    """No yerkd serves without that table: where one runs on Discord a restart onto such a file would leave every room down. In the start's own words; and the
    line is that of the file's own fault, never one that a cut of it without the table would make."""
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", yerkd)
    serves(state)
    assert looked(priv, state) == ("yerkd.toml", NO_TABLE) and started(monkeypatch, priv, state) == NO_TABLE
    assert setup.unfit(priv, state) == f"yerkd.toml stops a start at line {line}"
    (priv / "yerkd.toml").write_text('[style]\ndialect = "bruv"\n\n' + DISCORD)
    assert setup.unfit(priv, state) == "yerkd.toml stops a start at line 2"


@pytest.mark.parametrize("left", [None, {"pid": 2 ** 30}, {"born": "1"}, {"mode": "test"}], ids=["no-yerkd", "its-process-gone", "its-number-another-s", "not-on-discord"])
def test_a_yerkd_toml_with_no_discord_is_fit_where_no_yerkd_serves_discord(tmp_path, monkeypatch, left):
    """Nothing is brought down there. A yerkd.json outlives its yerkd, and after a start of the box its number may be any other program's."""
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", '[memory]\ntimezone = "UTC"\n')
    if left:
        serves(state, **left)
    assert setup.unfit(priv, state) == "" and started(monkeypatch, priv, state) == NO_TABLE
    (state / "yerkd.json").write_text("[]")              # nor by one that holds no table
    assert setup.unfit(priv, state) == ""


def test_a_yerkd_writes_when_its_process_began_so_that_its_number_alone_is_never_believed(tmp_path):
    priv, state = on_discord(tmp_path / "private", tmp_path / "state")
    (y := Yerkd(priv, state)).write_status("discord")
    st = json.loads((state / "yerkd.json").read_text())
    assert (st["pid"], st["born"], st["mode"]) == (os.getpid(), scope.born(os.getpid()), "discord") and st["born"] and status.on_discord(state)
    y.write_status("test")
    assert not status.on_discord(state)
    serves(state, born=None)                             # one from before it was written: by the number alone, as `yerk status` goes
    assert status.on_discord(state)


# every table docs/settings.md has of yerkd.toml, so that one a later start asks is held to the look here with no line added
TABLES = re.findall(r"^### \[(\w+)\]$", (REPO / "docs" / "settings.md").read_text().partition("\n## yerkd.toml\n")[2].partition("\n## ")[0], re.M)
ENDS = {"http", "imessage", "import", "style", "watch", "workers", "gates", "deletes", "limits", "location", "memory", "models", "needs", "texting", "discord",
        "jobs", "rooms", "presentation"}                 # those a start reads as it starts: each ends it


@pytest.mark.parametrize(("table", "value"), [*((t, '"on"') for t in TABLES), ("page", "5"), ("jobs", "5")])
def test_a_value_where_a_table_belongs_is_refused_by_the_look_where_it_ends_a_start(tmp_path, monkeypatch, table, value):
    """[jobs], [import], [rooms] and [presentation] as a word passed the look and ended the start it let go, and [page] as a number did. Every table is held to the
    start itself, in the same words."""
    monkeypatch.setattr(words, "dialect", lambda own: None)
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", f"{table} = {value}\n" + DISCORD * (table != "discord"))
    file, why = setup.refused(priv, state, setup.must(priv))
    try:
        ends = started(monkeypatch, priv, state)
    except (Exception, SystemExit) as e:                 # its Yerkd is never made
        ends = str(e)
    assert ends == why and bool(why) == (table in ENDS) and file == ("yerkd.toml" if why else "")
    behind = table in ("imessage", "texting", "watch")   # asked once the [discord] under it is whole (Yerkd.dial)
    assert setup.unfit(priv, state) == (f"yerkd.toml stops a start at line {3 if behind else 1}" if why else "")


def test_of_two_tables_that_are_not_right_a_start_ends_on_the_one_the_look_names(tmp_path):
    """One place asks them all, in one order (Yerkd.tables): so what the look says is what the start says, whichever of them __init__ would come to first."""
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", 'jobs = "on"\nrooms = "on"\n' + DISCORD + '[workers]\nhome = "shut"\n[deletes]\nkeep = "all"\n')
    with pytest.raises(ValueError) as e:
        Yerkd(priv, state)
    assert setup.refused(priv, state, setup.must(priv)) == ("yerkd.toml", str(e.value)) and "home" not in str(e.value)


@pytest.mark.parametrize(("key", "value"), [*((k, '"long"') for k in ("decide_seconds", "parallel", "hold_hours", "check_seconds", "claim_seconds")), ("parallel", "[1]")])
def test_a_number_of_texting_that_is_a_word_keeps_texting_off_and_never_the_rooms(tmp_path, monkeypatch, caplog, key, value):
    """With a report room and a way to the Mac's bridge four of them ended the start, past the look. Each is what the fifth was: texting off, said in the log and by
    `yerk doctor`, so the look has nothing to refuse and a start of the box brings the rooms up."""
    text = f'{DISCORD}\n[texting]\nmode = "dry"\nreport = "one"\n{key} = {value}\n\n[imessage]\nhost = "mac"\nsocket = "/Users/someone/bridge.sock"\n'
    priv, state = on_discord(tmp_path / "private", tmp_path / "state", text)
    (priv / "texting").mkdir()
    listed(priv / "texting")
    assert setup.unfit(priv, state) == ""
    with caplog.at_level("ERROR"):
        assert started(monkeypatch, priv, state) == ""
        y = Yerkd(priv, state)
        assert y.texting() == [] and y.holds is y.texting_link is None
    assert len([r for r in caplog.records if r.getMessage().startswith("texting is off: ")]) == 2
    assert f"{words.NOT_DONE} [texting] {key}: not a number{' above 0' * (key == 'claim_seconds')}; texting stays off" in doctor.run(priv, state, dry=True)


@pytest.mark.parametrize("value", ["0", '"30"', '"long"', "-1", "true", "[1]", "inf", "nan", '"2.5"', "2.5"])
def test_the_doctor_says_a_number_of_texting_is_none_exactly_where_a_start_of_it_does(tmp_path, caplog, value):
    """It called a 0 and a number in quotes none for all ten, and said that texting stays off, where the start takes both for seven of them."""
    keys, said = [*texting.INTAKE, *texting.REPORT], {}
    for report in ("one", "nowhere"):                                         # with no report room only the intake runs, and reads its own three
        text = "".join(f"{k} = {value}\n" for k in keys)
        priv, state = on_discord(tmp_path / report / "private", tmp_path / report / "state",
                                 f'{DISCORD}\n[texting]\nmode = "dry"\nreport = "{report}"\n{text}\n[imessage]\nhost = "mac"\nsocket = "/Users/someone/bridge.sock"\n')
        (priv / "texting").mkdir()
        listed(priv / "texting")
        y, said[report] = Yerkd(priv, state), {}
        table = y.conf["texting"]
        for k in keys:                                                        # each by itself: a start ends on the first
            y.conf["texting"] = {"mode": "dry", "report": report, k: table[k]}
            caplog.clear()
            tasks = y.texting()
            for t in tasks:
                t.close()
            off = [r.getMessage().removeprefix("texting is off: ") for r in caplog.records if r.getMessage().startswith("texting is off: ")]
            assert (tasks == []) == bool(off)
            said[report].update({k: x for x in off})
        assert [x for x in doctor.run(priv, state, dry=True) if re.search(r"\[texting\] \w+: not a number", x)] == [
            f"{words.NOT_DONE} [texting] {x}; texting stays off" for x in said[report].values()]
    none = {'"long"': keys, "[1]": keys, "inf": ["parallel"], "nan": ["parallel", *texting.SENDER], '"2.5"': ["parallel", *texting.SENDER], "2.5": []}
    assert sorted(said["one"]) == sorted(none.get(value, texting.SENDER))
    assert said["nowhere"] == {k: x for k, x in said["one"].items() if k in texting.INTAKE}


@pytest.mark.parametrize("when", ["in-the-wait", "as-it-is-asked"])
def test_a_deploy_never_restarts_a_yerkd_on_discord_onto_an_emptied_yerkd_toml(box, when):  # noqa: F811
    """The same disk, the other file: no [discord] table is left in it, and no yerkd serves without one."""
    b, line = box({GUEST: when == "in-the-wait"}, wait_rooms=[GUEST]), f"{words.PLAIN} yerkd.toml stops a start at line 1"
    rooms = (b.priv / "rooms.toml").read_text().replace('"discord:CHANNEL_ID"', '"discord:11"', 1)
    on_discord(b.priv, b.state, whole := DISCORD + "\n" + (b.priv / "yerkd.toml").read_text(), rooms)
    serves(b.state)
    b.clock.then = [(600.0, lambda: (b.priv / "yerkd.toml").write_text("")), (900.0, b.turn(GUEST, False))]
    if when == "as-it-is-asked":
        b.clock.then.pop(0)[1]()
    assert b.deploy() == 1 and (b.went, b.restarts, where(b.tree)) == ([], [], ("main", b.ids[0]))
    assert b.posts[-1][:3] == [f"{words.NOT_DONE} not deployed", line, SHUT] and len(b.clock.then) == (when == "as-it-is-asked")
    got = Ledger(b.state / "ledger.sqlite").rows(10, "deploys")
    assert [r["outcome"] for r in got] == ["gave up"] and got[0]["note"].startswith(f"{line}; {SHUT}")
    (b.priv / "yerkd.toml").write_text(whole)
    assert b.deploy() == 0 and b.restarts == [b.ids[1]]


@pytest.mark.parametrize("when", ["in-the-wait", "as-it-is-asked"])
def test_a_deploy_never_restarts_yerkd_onto_an_emptied_rooms_toml(box, when):  # noqa: F811
    """As a full disk can leave one. yerkd stopped on it, and the way back started the old one on the same file: every room was down."""
    b, line = box({GUEST: when == "in-the-wait"}, wait_rooms=[GUEST]), f"{words.PLAIN} rooms.toml stops a start at line 1"
    whole = (b.priv / "rooms.toml").read_text().replace('"discord:CHANNEL_ID"', '"discord:11"', 1)
    on_discord(b.priv, b.state, DISCORD + "\n" + (b.priv / "yerkd.toml").read_text(), whole)
    assert setup.unfit(b.priv, b.state) == ""

    def empties():
        (b.priv / "rooms.toml").write_text("")
    if when == "in-the-wait":
        b.clock.then = [(600.0, empties), (900.0, b.turn(GUEST, False))]
    else:
        empties()
    assert b.deploy() == 1 and (b.went, b.restarts, where(b.tree)) == ([], [], ("main", b.ids[0]))
    assert b.posts[-1][:3] == [f"{words.NOT_DONE} not deployed", line, SHUT], "the file names no machine room either: yerkd posts it in the one it runs with"
    got = Ledger(b.state / "ledger.sqlite").rows(10, "deploys")
    assert [r["outcome"] for r in got] == ["gave up"] and got[0]["note"].startswith(f"{line}; {SHUT}")
    (b.priv / "rooms.toml").write_text(whole)
    b.turns[GUEST] = False
    assert b.deploy() == 0 and b.restarts == [b.ids[1]]


# a setting's restart (setup.restarting, setup.restart) asks that whole look too, as it is asked for and behind its wait
REFUSED = {"rooms.toml": (NO_LIST, 5), "accounts.toml": ("\n[accounts.one]\n", 2), "yerkd.toml": ('\n[style]\ndialect = "bruv"\n', 3)}


def refuses(i, file):
    """`file` as an install has it with a thing in it that a start refuses: its line."""
    whole = (i.priv / file).read_text() if (i.priv / file).is_file() else ""
    (i.priv / file).write_text(whole + REFUSED[file][0])
    return whole.count("\n") + REFUSED[file][1]


@pytest.mark.parametrize("file", REFUSED)
def test_a_setting_s_restart_is_not_begun_on_a_file_a_start_refuses_and_goes_once_it_is_mended(install, file):  # noqa: F811
    """It looked at whether the files parse and no more, restarted, and met the file a minute later: yerkd did not come up, and what the setting wrote was put
    back, which mended nothing."""
    i = install({OWN: True, GUEST: True}, wait_rooms=[GUEST])
    whole = (i.priv / file).read_text() if (i.priv / file).is_file() else ""
    line = f"{words.NOT_DONE} no restart: {file} stops a start at line {refuses(i, file)}, and yerkd would not start on it; mend the file, then restart yerkd"
    assert i.ask(OWN) == i.ask() == line and (i.begun, i.went, setup.waits(i.state)) == ([], [], {})
    assert (i.priv / file).read_text() == whole + REFUSED[file][0] and WORD not in line       # as whoever wrote it left it
    (i.priv / file).write_text(whole)
    assert "yerkd restarts once a run it waits for has ended" in i.ask(OWN) and len(i.begun) == 1


@pytest.mark.parametrize("when", ["in-the-wait", "as-its-run-begins"])
@pytest.mark.parametrize("file", REFUSED)
def test_a_setting_s_restart_that_meets_a_file_a_start_refuses_gives_up_and_yerkd_runs_on(install, file, when):  # noqa: F811
    """Inside the hours: one that meets the file as its run begins waits none of them out for it."""
    i, at = install({OWN: False}, not_between=["08:00-10:00"]), []
    i.ask(OWN)
    if when == "in-the-wait":
        i.clock.then = [(600.0, lambda: at.append(refuses(i, file)))]
    else:
        at.append(refuses(i, file))
    code, said, told = i.run()
    took = "1 h 50 min" if when == "in-the-wait" else "0 s"
    line = f"{words.PLAIN} waited {took} and gave up, {file} stops a start at line {at[0]}: not restarted; the files stay as written and yerkd's next start reads them"
    assert (code, i.went, said[-1], told) == (1, [], line, [{"room": OWN, "line": line}]) and setup.waits(i.state) == {}


def test_a_setting_s_restart_never_goes_onto_an_emptied_yerkd_toml(install):  # noqa: F811
    """At the ask, and while it waits for a run to end: yerkd runs on, and whoever asked is told which file."""
    i = install({OWN: False, GUEST: True}, wait_rooms=[GUEST])
    on_discord(i.priv, i.state, DISCORD + "\n" + (i.priv / "yerkd.toml").read_text())
    serves(i.state)
    whole = (i.priv / "yerkd.toml").read_text()
    (i.priv / "yerkd.toml").write_text("")
    line = f"{words.NOT_DONE} no restart: yerkd.toml stops a start at line 1, and yerkd would not start on it; mend the file, then restart yerkd"
    assert i.ask(OWN) == line and (i.begun, setup.waits(i.state)) == ([], {})
    (i.priv / "yerkd.toml").write_text(whole)
    assert i.ask(OWN).startswith(f"{words.DONE} yerkd restarts once a run it waits for has ended")
    i.clock.then = [(600.0, lambda: (i.priv / "yerkd.toml").write_text("")), (900.0, lambda: i.turns.update({GUEST: False}))]
    code, said, told = i.run()
    line = f"{words.PLAIN} waited 15 min and gave up, yerkd.toml stops a start at line 1: not restarted; the files stay as written and yerkd's next start reads them"
    assert (code, i.went, said[-1], told) == (1, [], line, [{"room": OWN, "line": line}]) and setup.waits(i.state) == {}


@pytest.mark.parametrize("whose", ["its-own", "another-s"])
def test_what_a_setting_wrote_that_a_start_refuses_is_taken_back_as_it_was_and_nobody_else_s(install, whose):  # noqa: F811
    """A bad setting was put back once yerkd did not come up on it. It is refused before that now, and must not stand there for the next start all the same."""
    i, sound = install({OWN: True}), "# by hand\n"
    (i.priv / "rooms.toml").write_text(before := sound if whose == "its-own" else sound + NO_LIST)
    change = {"name": "c", "op": "on", "texts": setup.texts(i.priv), "journal": None, "written": [], "moved": [], "room": OWN}
    (i.priv / "rooms.toml").write_text(wrote := before + (NO_LIST if whose == "its-own" else "# and c\n"))
    said = setup.restarting(i.priv, i.state, change, "")
    why = f"{words.NOT_DONE} no restart: rooms.toml stops a start at line 6, and yerkd would not start on it; "
    assert said == why + ("put back what on c wrote" if whose == "its-own" else "mend the file, then restart yerkd")
    assert (i.priv / "rooms.toml").read_text() == (before if whose == "its-own" else wrote) and (i.begun, i.went, setup.waits(i.state)) == ([], [], {})


# a `yerk` command that ends on a settings file that does not read (cli.main): one line on stderr, the file and the line of it, and exit 2
COMMANDS = {"yerkd.toml": ("abilities", "backup", "deploy --check", "due", "explain jobs", "morning", "schedule list", "doctor --dry-run", "curate --dry-run", "retention --dry-run",
                           "config get", "docs list", "map example-room", "location day", "recall-bench", "replay", "curate --rules", "curate --lessons", "curate --apply 2026-01-01 1"),
            "rooms.toml": ("morning", "schedule list", "map example-room"), "accounts.toml": ("morning", "status", "status --json", "accounts"),
            "jobs.toml": ("schedule list", "jobs list", "jobs sync", "schedule remove no-such")}


@pytest.fixture
def yerk(tmp_path, monkeypatch, capsys):
    """An install of the example layer and `yerk` on it: yerk("due") -> (its exit, its stdout, its stderr). `yerk.priv`, its private folder."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))

    def run(line):
        code = cli.main([*line.split(), "--private", str(priv), "--state", str(tmp_path / "state")])
        return (code, *capsys.readouterr())
    run.priv, run.state, run.out = priv, tmp_path / "state", lambda: tuple(capsys.readouterr())
    return run


@pytest.mark.parametrize(("file", "command"), [(f, c) for f, all_ in COMMANDS.items() for c in all_])
def test_a_command_on_a_settings_file_that_does_not_read_says_the_file_and_the_line_and_no_more(yerk, file, command):
    """It was a traceback, or a `failed:` with tomllib's words: neither said which file, and tomllib's words here hold a word of it."""
    (yerk.priv / file).write_text(BROKEN["twice"][0])
    with pytest.raises(tomllib.TOMLDecodeError, match=WORD):
        tomllib.loads(BROKEN["twice"][0])
    assert yerk(command) == (1 if command == "recall-bench" else 2, "", f"{file} does not read at line 4\n")


def test_the_weekly_bench_on_a_yerkd_toml_that_does_not_read_fails_its_unit(yerk):
    """It ended with 2, which the unit counts as a success: that is an install with no question set."""
    unit = (REPO / "units" / "yerk-recall-bench.service").read_text().splitlines()
    fine = {0, *(int(x) for line in unit if line.startswith("SuccessExitStatus=") for x in line.partition("=")[2].split())}
    (yerk.priv / "yerkd.toml").write_text(BROKEN["twice"][0])
    code, out, err = yerk("recall-bench")
    assert code not in fine and (code, out, err) == (1, "", "yerkd.toml does not read at line 4\n")
    (yerk.priv / "yerkd.toml").unlink()
    assert yerk("recall-bench --questions no-such.json")[0] == 2 and 2 in fine


@pytest.mark.parametrize("how", BROKEN)
def test_the_erase_on_a_yerkd_toml_that_does_not_read_says_so_and_never_that_no_room_is_named(yerk, how):
    """It took the file for an empty one: that [erase] rooms names no room, where it may well name this one."""
    listed = "\n[erase]\nrooms = [\"guest-*\"]\n"
    (yerk.priv / "yerkd.toml").write_bytes((BROKEN[how][0]).encode("utf-8", "surrogateescape"))
    said = f"never erased: yerkd.toml does not read at line {BROKEN[how][1]}, so whether [erase] rooms names guest-a is not known"
    before = (yerk.priv / "yerkd.toml").read_bytes()
    for go in ("", " --go guest-a"):
        code = cli.main(["room", "erase", "guest-a", *go.split(), "--private", str(yerk.priv), "--state", str(yerk.state)])
        assert code == 2 and yerk.out() == (f"{words.NOT_DONE} {said}\n", "")
    assert erase.refusal(yerk.priv, "guest-a") == said and (yerk.priv / "yerkd.toml").read_bytes() == before      # yerkd's own side of it asks the same
    for text in ("", listed.replace("guest-*", "elm-*"), None):                          # one that reads, and one that is not there: as they were
        (yerk.priv / "yerkd.toml").unlink() if text is None else (yerk.priv / "yerkd.toml").write_text(text)
        assert erase.refusal(yerk.priv, "guest-a") == (words.ERASE_NOT_LISTED if text else words.ERASE_NO_SETTING).format(room="guest-a")


def test_the_erase_on_a_yerkd_toml_it_cannot_open_says_so_too(yerk, monkeypatch):
    (yerk.priv / "yerkd.toml").write_text("")
    monkeypatch.setattr(setup, "load_toml", lambda path: (_ for _ in ()).throw(PermissionError(13, "Permission denied", str(path))))
    assert erase.refusal(yerk.priv, "guest-a") == "never erased: yerkd.toml cannot be read (Permission denied), so whether [erase] rooms names guest-a is not known"


@pytest.mark.parametrize("command", ["jobs sync", "schedule remove one"])
def test_no_command_takes_the_timers_out_over_a_jobs_file_that_does_not_read(yerk, tmp_path, monkeypatch, command):
    """A sync read no job off such a file, so each timer was one whose job was gone: one bad bracket and all of them were taken out, that of every job."""
    whole = "".join(f'[jobs.{n}]\nkind = "script"\nroom = "example-room"\nschedule = "*:00"\ntz = "UTC"\ncommand = "true"\n\n' for n in ("one", "two"))
    (yerk.priv / "jobs.toml").write_text(whole)
    yerk.state.mkdir()
    jobs.sync(yerk.priv / "jobs.toml", sd := FakeSystemd(tmp_path / "units"), jobs.env_for(yerk.priv, yerk.state))
    monkeypatch.setattr(jobs, "Systemd", lambda *a: sd)
    (yerk.priv / "jobs.toml").write_text(whole + BROKEN["twice"][0])
    had, asked = sorted(sd.enabled), len(sd.calls)
    assert yerk(command) == (2, "", "jobs.toml does not read at line 18\n") and len(had) == 2
    assert (sorted(sd.enabled), sd.calls[asked:], (yerk.priv / "jobs.toml").read_text()) == (had, [], whole + BROKEN["twice"][0])


@pytest.mark.parametrize("how", BROKEN)
def test_however_a_settings_file_breaks_a_command_says_its_line(yerk, how):
    (yerk.priv / "yerkd.toml").write_bytes(BROKEN[how][0].encode("utf-8", "surrogateescape"))
    assert yerk("due") == (2, "", f"yerkd.toml does not read at line {BROKEN[how][1]}\n")


def test_a_command_that_answers_on_a_broken_yerkd_toml_answers_as_it_does(yerk):
    whole = yerk("accounts")
    (yerk.priv / "yerkd.toml").write_text(BROKEN["twice"][0])
    assert yerk("accounts") == whole and whole[0] == 0 and whole[1].startswith("one (order 1): ")
    assert yerk("status")[0] == 0 and yerk("setup list")[0] == 1 and yerk("needs list") == (0, "no needs filed\n", "")
    (yerk.priv / "yerkd.toml").unlink()
    (yerk.priv / "jobs.toml").write_text(BROKEN["twice"][0])
    assert yerk("accounts") == whole and yerk("explain jobs")[0] == 0


def test_a_command_s_other_faults_end_it_as_they_did(yerk, monkeypatch):
    """Another file that does not read, the package's own or an add-on's, a settings file that is not there, and any other error: a traceback, never that line."""
    (yerk.priv / "rooms.toml").rename(yerk.priv / "gone")
    with pytest.raises(FileNotFoundError):
        yerk("map example-room")
    (yerk.priv / "gone").rename(yerk.priv / "rooms.toml")
    (yerk.priv / "yerkd.toml").write_text("limits = 5\n")                                # it reads, and holds what no command can use
    with pytest.raises(TypeError):
        yerk("map example-room")
    (yerk.priv / "yerkd.toml").unlink()
    (own := yerk.priv / "budgets.toml").write_text(BROKEN["twice"][0])
    monkeypatch.setattr(config, "table", lambda name: own if name == own.name else REPO / name)
    with pytest.raises(tomllib.TOMLDecodeError, match="^budgets.toml does not read at line 4$") as e:
        yerk("map example-room")
    assert WORD in str(e.value.__cause__)                                                # tomllib's own words are in that traceback, as before


def test_a_rehearsal_that_met_a_broken_file_still_says_that_nothing_ran(yerk):
    """Its exit is the rehearsed command's own, so 125 alone says that none ran: the pipeline reads it."""
    (yerk.priv / "yerkd.toml").write_text(BROKEN["twice"][0])
    code = cli.main(["rehearse", "--private", str(yerk.priv), "--state", str(yerk.state), "HEAD", "--", "yerk", "status"])
    assert (code, yerk("due")[2]) == (125, "not rehearsed: yerkd.toml does not read at line 4\nyerkd.toml does not read at line 4\n")


@pytest.mark.parametrize("file", ["rooms.toml", "accounts.toml", "jobs.toml"])
def test_the_doctor_names_the_line_of_a_file_it_checks_and_goes_on(yerk, file):
    (yerk.priv / file).write_text(BROKEN["twice"][0])
    code, out, err = yerk("doctor --dry-run")
    assert code == 1 and err == "" and WORD not in out and f"layout: not checked, Unread: {file} does not read at line 4\n" in out
    assert len([x for x in out.splitlines() if ".toml" not in x]) and (file != "jobs.toml" or "(jobs.toml does not read at line 4); no job was reviewed" in out)
