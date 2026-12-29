"""Checks that a setting's restart (`yerk setup`, /setup, a room's own `config` restart) waits for what holds a deploy's, by the same helper
(deploy.Waits): a run in one of [deploy] wait_rooms, `wait_most` seconds of it at most, and the end of the hours not_between names. The cases: a run
and its end, the hours, the hours and then a run, past the cap, neither setting, one that does not read, and a deploy that restarts yerkd in the same
moment; and in each what whoever asked is told, at once and after: a run or the hours, until when at the latest, and never whose run it is. And a settings
file yerkd would not start from, broken when asked or while it waits: no restart. A restart that comes to nothing is told to the rooms that asked by the yerkd
that runs on, once, and so is one whose run died, before the next ask writes its own. The rooms, their turns, the unit and the clock are stand-ins."""
from __future__ import annotations

import asyncio
import json
import shutil
import threading
from types import SimpleNamespace

import pytest
from fake_channel import ConsoleChannel
from test_config_tool import box as config_box, config  # noqa: F401  (config_box: the daemon with a person's room)
from test_deploy_hold import Clock, at
from test_setup import Quiet

from yerk_ai import deploy, jobs, setup, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

OWN, GUEST, OTHER = "example-room", "guest-a", "guest-b"
DONE = f"{words.DONE} restarted yerkd-standin: yerkd answers its status"
ALREADY = f"{words.DONE} a restart already waits: the rooms have c on with it"


def comes(when: str) -> str:
    """The whole line whoever asked is told at once."""
    return (f"{words.DONE} yerkd restarts {when}, after a memory index rebuild if one runs; a reply it cuts in any room is picked up again after it, "
            "and the rooms then have c on")


class Install:
    """One install, its clock at `start` in its own zone: [deploy] `conf`, its rooms' turns ({room: one runs}), each restart of yerkd (seconds in),
    when yerkd began, and whether the waiting run was started."""
    def __init__(self, tmp_path, monkeypatch, turns, start="08:10", **conf):
        self.priv, self.state, self.turns = tmp_path / "private", tmp_path / "state", dict(turns)
        for d in (self.priv, self.state):
            d.mkdir(parents=True)
        (self.priv / "yerkd.toml").write_text('[memory]\ntimezone = "Asia/Tokyo"\n\n[deploy]\n' + "".join(f"{k} = {json.dumps(v)}\n" for k, v in conf.items()))
        self.clock = Clock(monkeypatch, at(start))
        monkeypatch.setattr(setup, "time", deploy.time)                 # one clock for both
        self.went, self.asked, self.begun, self.up, self.rebuilding, self.began = [], 0, [], True, False, self.clock.now - 3600
        self.own = []                                                   # whose own ask each restart of yerkd was, as yerkd reads it at its stop
        monkeypatch.setattr(setup.status, "alive", lambda state: self.up)
        monkeypatch.setattr(setup.status, "ask", self.status)
        monkeypatch.setattr(deploy, "unit_of", lambda *a, **k: "yerkd-standin")
        monkeypatch.setattr(setup, "begin", lambda argv: self.begun.append(argv) or SimpleNamespace(returncode=0, stdout="", stderr=""))
        monkeypatch.setattr(deploy, "Systemd", lambda unit: SimpleNamespace(unit=unit, active=lambda: bool(self.begun), restart=self.restart))

    def status(self, state):
        self.asked += 1
        return {"rebuilding": self.rebuilding, "started": self.began, "rooms": [
            {"room": r, "busy": b, "waiting": 0, "copy": None} for r, b in self.turns.items()]} if self.up else None

    def restart(self):
        self.went.append(self.clock.now - self.clock.start)
        self.own.append(sorted(setup.own_stop(self.state, self.began)))
        self.began, self.up = self.clock.now, True

    def ask(self, room="", name="c"):
        change = {"name": name, "op": "on", "texts": {}, "written": [], "moved": []}
        return setup.restarting(self.priv, self.state, {**change, "room": room} if room else change, "")

    def run(self):
        """The waiting run to its end: (its exit, what it printed, what it kept for a room to be told)."""
        said = []
        code = setup.restart(self.priv, self.state, say=said.append, sleep=self.clock.sleep)
        return code, said, setup.told_lines(self.state)


@pytest.fixture
def install(tmp_path, monkeypatch):
    made = []

    def make(turns, **k):
        made.append(Install(tmp_path / f"i{len(made)}", monkeypatch, turns, **k))
        return made[-1]
    return make


def test_a_restart_asked_in_a_customer_s_run_waits_for_its_end_and_whoever_asked_is_told_so_at_once_and_after(install):
    """Asked at 8:10 from an owner's room, a run in a named room going: nothing restarts until it ends at 8:20, the first look after it. The room
    is told the kind of thing and the latest moment, never whose run it is; the person at the terminal reads the same."""
    for room in (OWN, ""):
        i = install({OWN: True, GUEST: True}, wait_rooms=["guest-*"])
        assert i.ask(room) == comes("once a run it waits for has ended, by 10:11 at the latest") and len(i.begun) == 1
        i.clock.then = [(602.0, lambda i=i: i.turns.update({GUEST: False}))]
        code, said, told = i.run()
        line = f"{DONE}; it waited 10 min first"
        assert (code, i.went, set(i.clock.slept)) == (0, [605.0], {5.0}) and setup.waits(i.state) == {}
        assert said == [f"{words.WORKING} the restart waits for guest-a", line]      # the run's own log, as a deploy's terminal has it
        assert told == ([{"room": OWN, "line": line}] if room else [])


def test_a_restart_asked_inside_the_hours_waits_for_their_end_and_then_for_a_run_still_going(install):
    out, line = f"{words.WORKING} the restart waits out 08:00-10:00", f"{DONE}; it waited 1 h 50 min first"
    i = install({OWN: True}, not_between=["08:00-10:00"])
    assert i.ask(OWN) == comes("once 08:00-10:00 is over, by 10:00 at the latest")
    assert i.run() == (0, [out, line], [{"room": OWN, "line": line}]) and i.went == [6600.0]
    i = install({GUEST: True}, not_between=["08:00-10:00"], wait_rooms=[GUEST])
    assert i.ask() == comes("once 08:00-10:00 is over and no run it waits for is going, by 12:01 at the latest")
    i.clock.then = [(8400.0, lambda: i.turns.update({GUEST: False}))]
    assert i.run()[:2] == (0, [out, f"{words.WORKING} the restart waits for guest-a", f"{DONE}; it waited 2 h 20 min first"]) and i.went == [8400.0]


def test_past_wait_most_the_restart_goes_and_says_it_cut_a_run(install):
    for conf, came, took, latest in (({"wait_most": 900}, 900.0, "15 min", "08:26"), ({}, 7200.0, "2 h 0 min", "10:11")):
        i = install({OWN: False, GUEST: True, OTHER: True}, wait_rooms=["guest-*"], **conf)
        assert i.ask(OWN) == comes(f"once a run it waits for has ended, by {latest} at the latest")
        code, said, told = i.run()
        assert (code, i.went, said[-1]) == (0, [came], told[0]["line"])
        assert told == [{"room": OWN, "line": f"{DONE}; it waited {took} first and cut a run still going, picked up again where it was"}]


@pytest.mark.parametrize("conf", [{}, {"wait_rooms": [], "not_between": []}, {"wait_most": 60}, {"wait_rooms": [GUEST], "wait_most": 0}],
                         ids=["none", "empty", "most-alone", "most-0"])
def test_with_neither_setting_it_goes_at_once_and_says_what_it_said(install, conf):
    """As before: whatever any room is in the middle of, and whoever asks is told so to the letter; yerkd is asked nothing for it."""
    i = install({OWN: False, OTHER: True}, **conf)
    assert i.ask(OWN) == comes("once this room's reply has ended, 1 min at most") and i.ask() == ALREADY and i.asked == 0
    assert i.run() == (0, [DONE], [{"room": OWN, "line": DONE}]) and i.went == [0.0] and i.clock.slept == []
    assert install({OTHER: True}, **conf).ask() == comes("now")


def test_a_run_or_hours_that_begin_before_the_restart_comes_were_said_as_it_was_asked(install):
    """Nothing holds it as it is asked at 7:59: the line says what may, and until when. Then the hours begin while the asking room's own reply ends, and
    it waits them out."""
    i = install({OWN: True, GUEST: False}, start="07:59", not_between=["08:00-10:00"], wait_rooms=[GUEST])
    assert i.ask(OWN) == comes("once this room's reply has ended, 1 min at most, or by 12:00 at the latest if a run or hours it waits for begin first")
    assert i.ask() == f"{ALREADY}; it comes by 12:00 at the latest"
    assert i.run()[0] == 0 and i.went == [7260.0]
    i = install({GUEST: False}, wait_rooms=[GUEST])
    assert i.ask() == comes("now, or by 10:11 at the latest if a run or hours it waits for begin first")


def test_a_second_ask_that_joins_a_waiting_restart_is_told_what_it_waits_for(install):
    i = install({OWN: True, GUEST: True}, wait_rooms=[GUEST])
    i.ask(OWN)
    i.clock.now += 1200
    assert i.ask(OWN) == f"{ALREADY}; it comes once a run it waits for has ended, by 10:31 at the latest"
    assert len(i.begun) == 1 and len(setup.waits(i.state)["changes"]) == 2


def test_no_line_a_room_reads_names_the_room_whose_run_it_waits_for(install, config_box, monkeypatch):  # noqa: F811
    """A run in a person's room, asked about from a room that is not theirs, by every road to a room: setup's own line, the one after, a second ask's, and
    the `config` tool's answer in the daemon itself."""
    i = install({OWN: True, GUEST: True, OTHER: True}, wait_rooms=["guest-*"], not_between=["09:00-09:30"], wait_most=5400)
    lines = [i.ask(OWN), i.ask(OTHER)]
    lines += [t["line"] for t in i.run()[2]]
    assert len(lines) == 4 and "a run" in lines[0] and "cut a run" in lines[3] and not [x for x in lines if "guest" in x]
    Quiet(monkeypatch)
    monkeypatch.setattr(setup.status, "ask", lambda state: {"rooms": [{"room": "her-room", "busy": True}]})
    toml = config_box.priv / "yerkd.toml"
    toml.write_text(toml.read_text() + 'wait_rooms = ["her-*"]\n')          # its last table is [deploy]
    got = config(config_box, "restart")
    assert got["ok"] and "yerkd restarts once a run it waits for has ended, by " in got["line"] and "her-" not in got["line"]


def test_a_setting_that_does_not_read_starts_no_restart_and_says_which(install):
    """As it refuses a deploy: a run is never cut because nobody could read what the restart waits for. One that stops reading once the restart waits:
    the run gives up, and the files stay."""
    i = install({GUEST: True}, wait_rooms="guest-*", not_between=["8.00-10.00"])
    why = '[deploy] wait_rooms does not read, not a list, like ["guest-*"]; [deploy] not_between does not read, 8.00-10.00 is no span like 08:00-10:00'
    assert i.ask(OWN) == f"{words.NOT_DONE} the restart did not start ({why}): restart yerkd by hand" and i.begun == [] and setup.waits(i.state) == {}
    setup.keep_waits(i.state, {"unit": "yerkd-standin", "changes": [{"name": "c", "op": "on", "room": OWN}]})
    line = f"{words.PLAIN} waited 0 s and gave up, {why}: not restarted; the files stay as written and yerkd's next start reads them"
    assert i.run() == (1, [line], [{"room": OWN, "line": line}]) and i.went == [] and setup.waits(i.state) == {}


def test_a_rebuild_and_a_run_are_counted_apart(install):
    """A run of nine minutes, then a rebuild with its own minute whole: neither eats the other's, and past the rebuild's it gives up as before."""
    for ends, went in ((580.0, [580.0]), (None, [])):
        i = install({GUEST: True}, wait_rooms=[GUEST], cap_minutes=1)
        i.clock.then = [(540.0, lambda i=i: (i.turns.update({GUEST: False}), setattr(i, "rebuilding", True)))]
        i.clock.then += [(ends, lambda i=i: setattr(i, "rebuilding", False))] if ends else []
        i.ask(OWN)
        assert i.run()[0] == (0 if went else 1) and i.went == went
    assert setup.told_lines(i.state)[0]["line"].startswith(f"{words.PLAIN} waited 1 min and gave up, the memory index is rebuilding: not restarted")


@pytest.mark.parametrize("ago, up, went", [(3.0, True, []), (3.0, False, []), (90.0, True, [600.0]), (None, True, [600.0]), (None, False, [660.0])],
                         ids=["just-up", "on-its-way-up", "long-before", "none", "down"])
def test_a_deploy_let_go_by_the_same_run_s_end_is_the_restart(install, ago, up, went):
    """The run a deploy and this restart both wait for ends, and the deploy's restart comes first: yerkd has the change from that start, so it is not
    restarted a second time over whatever just began. A yerkd that began long before, or that nothing brings up, is restarted as asked."""
    i = install({GUEST: True}, wait_rooms=[GUEST])
    i.ask(OWN)

    def answers():
        i.up, i.began = True, i.clock.now

    def ends():
        i.turns[GUEST], i.up = False, up
        if ago is not None:
            i.began = i.clock.now - ago
            if not up:                                                  # its restart is under way: it answers two looks on
                i.clock.then.append((i.clock.now - i.clock.start + 4.0, answers))
    i.clock.then = [(600.0, ends)]
    code, _, told = i.run()
    assert (code, i.went, told) == (0, went, [{"room": OWN, "line": f"{DONE}; it waited 10 min first"}])


def test_a_stop_is_the_asking_room_s_own_only_as_the_waiting_restart_makes_it(install):
    """The record names the room for the whole wait. A deploy restarts yerkd ten minutes in: nobody's own. The waiting restart itself then is, until yerkd is up
    again; a room whose change joins while it restarts keeps its place in the record, and the next stop is not its own either."""
    i = install({OWN: False, GUEST: True}, wait_rooms=[GUEST])
    i.ask(OWN)
    i.clock.then = [(600.0, i.restart), (1200.0, lambda: i.turns.update({GUEST: False}))]
    real, after = i.restart, []

    def joined():
        real()
        i.clock.now += 1                                                # as long as its start takes
        if len(i.went) == 2:
            i.ask(OTHER)
            after.append(setup.own_stop(i.state, i.began))
    i.restart = joined
    assert i.run()[0] == 0 and i.went == [600.0, 1200.0, 1201.0] and i.own == [[], [OWN], [OTHER]] and after == [{}]
    assert setup.waits(i.state) == {} and setup.own_stop(i.state, 0.0) == {}


def test_a_restart_systemd_would_not_do_leaves_no_word_that_the_next_stop_is_its_own(install):
    """yerkd ran on through it, and another room's change waits on, now for a run that began: a deploy's stop a minute later is nobody's own."""
    i, stops, real = install({OWN: False, GUEST: True}, wait_rooms=[GUEST]), [], None
    i.ask(OWN)

    def refused():
        i.went.append(i.clock.now - i.clock.start)
        i.ask(OTHER)
        i.turns[GUEST], i.restart = True, real
    real, i.restart = i.restart, refused
    i.clock.then = [(600.0, lambda: i.turns.update({GUEST: False})), (660.0, lambda: stops.append(setup.own_stop(i.state, i.began))),
                    (1200.0, lambda: i.turns.update({GUEST: False}))]
    assert i.run()[0] == 0 and i.went == [600.0, 1200.0] and stops == [{}] and i.own == [[OTHER]]


def test_a_change_asked_for_as_the_waiting_run_ends_begins_a_run_of_its_own(install):
    """The run took its record away and its unit is not gone yet: a change that joined it then was waited for by nobody, its record left for good."""
    i = install({OWN: False})
    i.ask(OWN)
    setup.keep_waits(i.state, {})                                       # its last act; `active` says yes still
    assert "yerkd restarts once this room's reply has ended" in i.ask(OWN) and len(i.begun) == 2 and len(setup.waits(i.state)["changes"]) == 1


def test_a_change_that_joins_as_the_waiting_run_takes_its_own_changes_out_is_waited_for(install, monkeypatch):
    """The run's last act and a new ask at one moment: the ask read the record, the run took it away, and the ask wrote it back whole, for a run that was over.
    One of the two waits for the other now, so the change that joined is what is left in the record, and the run goes on for it."""
    i, ends = install({OWN: False}), []
    i.ask(OWN)

    def run_ends():
        with jobs.locked(i.state / setup.WAITS):
            setup.keep_waits(i.state, {**(rec := setup.waits(i.state)), "changes": rec["changes"][1:]})

    def active():
        ends.append(threading.Thread(target=run_ends))
        ends[-1].start()
        ends[-1].join(0.5)                                              # done by then, where nothing keeps it out
        return True
    monkeypatch.setattr(deploy, "Systemd", lambda unit: SimpleNamespace(unit=unit, active=active))
    assert i.ask(name="d").startswith(f"{words.DONE} a restart already waits")
    ends[0].join(20)
    assert [c["name"] for c in setup.waits(i.state)["changes"]] == ["d"] and len(i.begun) == 1


@pytest.mark.parametrize("start, conf", [
    ("08:10", {"wait_rooms": [GUEST]}), ("08:10", {"wait_rooms": [GUEST], "wait_most": 90}), ("08:10", {"not_between": ["08:00-10:00"]}),
    ("06:30", {"wait_rooms": [GUEST], "not_between": ["08:00-10:00"]}), ("09:59", {"wait_rooms": [GUEST], "not_between": ["08:00-10:00", "10:30-11:15"]}),
    ("23:10", {"wait_rooms": [GUEST], "not_between": ["22:00-06:00"], "wait_most": 600}),
    ("12:00", {"wait_rooms": [GUEST], "not_between": ["13:00-20:00", "21:00-23:00"], "wait_most": 7000})])
def test_the_latest_moment_said_is_never_passed_and_never_far_past_the_restart(install, start, conf):
    """Whatever the settings, a run that never ends holds the restart to the moment said at most: a day with two spans, one over midnight, and a wait
    that one span breaks in two."""
    i = install({GUEST: True}, start=start, **conf)
    line, said = i.ask(), deploy.Waits(setup.read(i.priv / "yerkd.toml"))
    latest = said.latest(i.clock.now) - i.clock.start
    assert i.run()[0] == 0 and latest - 120 < i.went[0] <= latest
    assert f"by {said.clock(i.clock.start + latest, i.clock.start)} at the latest" in line


def test_the_latest_moment_is_a_day_and_an_hour_when_it_is_not_today_and_any_count_of_seconds_is_said_at_once(install):
    assert "by Thu Jan 15 01:11 at the latest" in install({GUEST: True}, start="23:10", wait_rooms=[GUEST]).ask()
    for most in (10**9, 10**15):
        line = install({GUEST: True}, wait_rooms=[GUEST], not_between=["08:00-10:00"], wait_most=most).ask()
        assert "yerkd restarts once 08:00-10:00 is over and no run it waits for is going, by " in line and " at the latest" in line
    for most in (99_960, 86_400, 300_000):                             # days of it: as a walk through every minute of them says
        w = deploy.Waits({"memory": {"timezone": "Asia/Tokyo"}, "deploy": {"wait_rooms": [GUEST], "not_between": ["08:00-10:00", "22:30-06:00"], "wait_most": most}})
        t, left = at("07:10"), most + 60
        while left > 0 or w.span(t):
            t, left = t + 60, left - 60 * (not w.span(t))
        assert w.latest(at("07:10")) == t


# a settings file that is there and does not read: each way one breaks, the line it breaks at, and a word in it that nobody is ever told
WORD = "marmalade"
BROKEN = {"not-toml": (f'[deploy]\nwait_rooms = ["{GUEST}"]\n{WORD} is here\n', 3), "cut-off": (f'[deploy]\nwait_rooms = ["{GUEST}",\n"{WORD}"\n', 3),
          "twice": (f'[{WORD}]\na = 1\n\n[{WORD}]\n', 4), "no-text": (f"# {WORD}\n\na = 'ab\udcff'\n", 3)}
FILES = ("yerkd.toml", "rooms.toml", "accounts.toml")


def breaks(i, file, how="not-toml"):
    (i.priv / file).write_bytes(BROKEN[how][0].encode("utf-8", "surrogateescape"))


def unread(file, how="not-toml"):
    return f"{file} does not read at line {BROKEN[how][1]}"


@pytest.mark.parametrize("file, how", [(f, "not-toml") for f in FILES] + [("yerkd.toml", h) for h in ("cut-off", "twice", "no-text")])
def test_no_restart_is_begun_on_a_file_yerkd_would_not_start_from_and_whoever_asked_is_told_which_line(install, file, how):
    """A restart came on a broken rooms.toml or accounts.toml all the same, and yerkd did not start on it; a broken yerkd.toml was read as none, with no room
    to wait for. The line names the file and the line of it, and never a word it holds; the same whoever asks, and with a restart that waits already."""
    i = install({OWN: True, GUEST: True}, wait_rooms=[GUEST])
    whole = (i.priv / file).read_text() if (i.priv / file).is_file() else None
    breaks(i, file, how)
    line = f"{words.NOT_DONE} no restart: {unread(file, how)}, and yerkd would not start on it; mend the file, then restart yerkd"
    assert i.ask(OWN) == i.ask() == line and WORD not in line
    assert i.begun == [] and setup.waits(i.state) == {} and i.went == []
    (i.priv / file).unlink() if whole is None else (i.priv / file).write_text(whole)
    assert "yerkd restarts once a run it waits for has ended" in i.ask(OWN)                  # mended: as ever
    breaks(i, file, how)
    assert i.ask(name="d") == line and [c["name"] for c in setup.waits(i.state)["changes"]] == ["c"]          # nor told that one already on its way brings it
    i.up = False
    assert i.ask() == line                                                                    # and no word that the next start of a yerkd that is down reads it


def test_the_config_tool_begins_no_restart_on_a_broken_file_and_its_answer_is_no(config_box, monkeypatch):  # noqa: F811
    quiet = Quiet(monkeypatch)
    (config_box.priv / "accounts.toml").write_text(BROKEN["not-toml"][0])
    assert config(config_box, "restart") == {"ok": False, "line": f"{words.NOT_DONE} no restart: {unread('accounts.toml')}, and yerkd would not start on it; "
                                                                  "mend the file, then restart yerkd"}
    assert quiet.started == [] and setup.waits(config_box.state) == {}


@pytest.mark.parametrize("file", FILES)
@pytest.mark.parametrize("start, took", [("08:10", "1 h 50 min"), ("07:50", "0 s")], ids=["in-the-hours", "at-once"])
def test_a_restart_that_waits_and_meets_a_broken_file_at_its_end_gives_up_and_yerkd_runs_on(install, file, start, took):
    """The file breaks while the restart waits out the hours, or as its run begins: nothing is restarted, over no run, and the room that asked is told why,
    by the road of a [deploy] setting that does not read."""
    i = install({OWN: False, GUEST: True}, start=start, not_between=["08:00-10:00"])
    i.ask(OWN)
    if start == "07:50":
        breaks(i, file)
    i.clock.then = [(600.0, lambda: breaks(i, file))]
    line = f"{words.PLAIN} waited {took} and gave up, {unread(file)}: not restarted; the files stay as written and yerkd's next start reads them"
    code, said, told = i.run()
    assert (code, i.went, said[-1], told) == (1, [], line, [{"room": OWN, "line": line}]) and setup.waits(i.state) == {} and WORD not in str(said)
    assert (i.priv / file).read_bytes() == BROKEN["not-toml"][0].encode()                    # and nothing was put back


def test_a_file_mended_before_the_wait_is_over_holds_no_restart(install):
    i = install({OWN: False}, not_between=["08:00-10:00"])
    i.ask(OWN)
    i.clock.then = [(600.0, lambda: breaks(i, "rooms.toml")), (1200.0, lambda: (i.priv / "rooms.toml").unlink())]
    assert i.run()[0] == 0 and i.went == [6600.0]


def test_a_settings_file_that_is_not_there_and_a_jobs_file_that_does_not_read_hold_nothing(install):
    """None of the three files is there: as ever, with nothing to wait for. yerkd starts with a jobs.toml it cannot read, and says so itself."""
    i = install({OWN: False, GUEST: True}, wait_rooms=[GUEST])
    (i.priv / "yerkd.toml").unlink()
    breaks(i, "jobs.toml")
    assert not [f for f in FILES if (i.priv / f).exists()] and i.ask(OWN) == comes("once this room's reply has ended, 1 min at most")
    assert i.run() == (0, [DONE], [{"room": OWN, "line": DONE}]) and i.went == [0.0]


@pytest.mark.parametrize("file", [*FILES, "jobs.toml"])
def test_the_files_that_hold_a_restart_are_those_yerkd_does_not_start_on(tmp_path, file):
    """The list held to a start itself: a yerkd made on a private folder with one file broken, where it stops and where it does not."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    (tmp_path / "state").mkdir()
    (priv / file).write_text(BROKEN["not-toml"][0])
    try:
        Yerkd(priv, tmp_path / "state")
        starts = True
    except ValueError:
        starts = False
    assert starts == (file not in setup.MUST) == (setup.start_files(priv)[1] == "")


def test_a_menu_entry_whose_jobs_file_does_not_read_is_shown_as_before(tmp_path):
    (tmp_path / "jobs.toml").write_text(BROKEN["not-toml"][0])
    assert setup.job_there(tmp_path, {"job": {"command": "yerk morning"}}) is False
    with pytest.raises(setup.Unread, match="^jobs.toml does not read at line 3$"):
        setup.read(tmp_path / "jobs.toml")


# a restart that comes to nothing: yerkd runs on, and says so to the rooms that asked
SECOND = "example-quiet"
DIED = f"{words.PLAIN} the restart asked for here ended before it came: not restarted; the files stay as written and yerkd's next start reads them"


class Running:
    """The yerkd of an Install, in this process on its state folder: what it `posted`, in which room. `calls`: what the waiting run asked of it; one that is not
    `up` takes none, and one whose `line` is down cannot post."""
    def __init__(self, i, monkeypatch, up=True):
        layer = i.priv.parent / "layer"
        if not layer.exists():
            shutil.copytree(EXAMPLE_PRIVATE, layer)
        self.y, self.posted, self.calls, self.up, self.line = Yerkd(layer, i.state), [], [], up, True
        chan = ConsoleChannel()

        async def notify(room, text, *a, **k):
            await asyncio.sleep(0)                                      # as a post is waited for: whoever else says lines goes on meanwhile
            if not self.line:
                raise ConnectionError("no line to the channel")
            self.posted.append((room, text))
            return ["1"]
        chan.notify = notify
        for name in (OWN, SECOND):
            self.y.add_room(name, chan)
        monkeypatch.setattr(jobs, "post_control", self.post)

    def post(self, state, payload, *a, **k):
        self.calls.append(payload)
        if not self.up:
            raise ConnectionRefusedError("nothing listens")

        async def call():
            out = await self.y.control(payload)
            await asyncio.gather(*self.y.later)
            return out
        return asyncio.run(call())

    def starts(self):
        """The lines its start says, by its own step."""
        asyncio.run(self.y.say_told(wait=0.0))
        return self.posted


@pytest.mark.parametrize("why", ["past-its-cap-behind-the-hours", "a-broken-file"])
def test_a_restart_that_gave_up_is_told_to_each_room_that_asked_now_and_once(install, monkeypatch, why):
    """yerkd ran on, so the line lay there for its next start, days away: the room had said that yerkd restarts, and heard nothing more."""
    i = install({OWN: False}, not_between=["08:00-10:00"], cap_minutes=1)
    now = Running(i, monkeypatch)
    i.ask(OWN)
    i.ask(SECOND, name="d")
    i.ask(SECOND, name="e")
    if why == "a-broken-file":
        i.clock.then = [(600.0, lambda: breaks(i, "rooms.toml"))]
    else:
        i.rebuilding = True
    code, said, left = i.run()
    assert (code, i.went, left) == (1, [], []) and said[-1].startswith(f"{words.PLAIN} waited ") and " and gave up, " in said[-1]
    assert now.posted == [(OWN, said[-1]), (SECOND, said[-1])] and setup.waits(i.state) == {}
    assert Running(i, monkeypatch).starts() == [], "and its next start says nothing of it again"


def test_a_yerkd_that_does_not_answer_has_the_line_for_its_next_start(install, monkeypatch):
    i = install({OWN: False}, not_between=["08:00-10:00"])
    now = Running(i, monkeypatch, up=False)
    i.ask(OWN)
    i.clock.then = [(600.0, lambda: breaks(i, "rooms.toml"))]
    code, said, left = i.run()
    assert code == 1 and len(now.calls) == 1 and now.posted == [] and left == [{"room": OWN, "line": said[-1]}]
    assert Running(i, monkeypatch).starts() == [(OWN, said[-1])] and setup.told_lines(i.state) == []


def test_a_line_whose_post_fails_now_is_said_at_the_next_start(install, monkeypatch):
    """The channel is down for a moment: a line taken out all the same would be said by nobody."""
    i = install({OWN: False})
    now = Running(i, monkeypatch)
    now.line = False
    i.ask(OWN)
    breaks(i, "rooms.toml")
    code, said, left = i.run()
    assert code == 1 and now.posted == [] and left == [{"room": OWN, "line": said[-1]}]
    assert Running(i, monkeypatch).starts() == [(OWN, said[-1])] and setup.told_lines(i.state) == []


def test_a_line_said_by_the_start_and_by_a_restart_that_gave_up_at_one_moment_is_said_once(install, monkeypatch):
    i = install({OWN: False})
    now, lines = Running(i, monkeypatch), [f"{words.DONE} line {n}" for n in range(4)]
    for x in lines:
        setup.told(i.state, [{"room": OWN}], x)

    async def both():
        await asyncio.gather(now.y.say_told(0.0), now.y.say_told(0.0))
    asyncio.run(both())
    assert now.posted == [(OWN, x) for x in lines] and setup.told_lines(i.state) == []


def dead(monkeypatch, i, gone=True):
    """The waiting run's unit is over, its record left: killed, or the box's memory ran out. `gone` False: systemd gives no word on it."""
    monkeypatch.setattr(deploy, "Systemd", lambda unit: SimpleNamespace(unit=unit, active=lambda: False, gone=lambda: gone, restart=i.restart))


def test_a_record_whose_run_is_dead_is_closed_and_told_before_the_next_ask_writes_its_own(install, monkeypatch):
    """yerkd ran on, so no start closed it: the next ask wrote its own over it, and the room that had asked first was told nothing at all."""
    i = install({OWN: False, SECOND: False, GUEST: True}, wait_rooms=[GUEST])
    now = Running(i, monkeypatch)
    i.ask(OWN)
    dead(monkeypatch, i)
    assert i.ask(SECOND, name="d") == comes("once a run it waits for has ended, by 10:11 at the latest").replace("have c on", "have d on")
    assert now.posted == [(OWN, DIED)] and setup.told_lines(i.state) == [] and len(i.begun) == 2
    rec = setup.waits(i.state)
    assert [(c["name"], c["room"]) for c in rec["changes"]] == [("d", SECOND)] and list(rec["asked"]) == [SECOND]
    i.turns[GUEST] = False
    assert i.run()[0] == 0 and Running(i, monkeypatch).starts() == [(SECOND, DONE)]


def test_a_dead_record_is_told_too_where_the_new_ask_comes_to_nothing_itself(install, monkeypatch):
    i = install({OWN: False})
    now = Running(i, monkeypatch, up=False)
    i.ask(OWN)
    dead(monkeypatch, i)
    monkeypatch.setattr(setup, "begin", lambda argv: SimpleNamespace(returncode=1, stdout="", stderr="no bus"))
    assert i.ask(SECOND).startswith(f"{words.NOT_DONE} the restart did not start (") and setup.waits(i.state) == {}
    assert now.posted == [] and setup.told_lines(i.state) == [{"room": OWN, "line": DIED}]


def test_a_record_systemd_gives_no_word_on_is_never_written_over(install, monkeypatch):
    """Its run may be going yet: nobody is told that it died, the new ask is told no, and the record is as it was for that run and for the next start."""
    i = install({OWN: False, SECOND: False})
    now = Running(i, monkeypatch)
    i.ask(OWN)
    was = setup.waits(i.state)
    dead(monkeypatch, i, gone=False)
    assert i.ask(SECOND) == f"{words.NOT_DONE} the restart did not start (systemd gives no word on the one that waits already): restart yerkd by hand"
    assert setup.waits(i.state) == was and len(i.begun) == 1 and now.posted == [] and setup.told_lines(i.state) == []
    assert i.run()[0] == 0 and Running(i, monkeypatch).starts() == [(OWN, DONE)]


def test_a_dead_record_is_closed_with_its_line_where_the_new_ask_is_refused_before_it_writes_one(install, monkeypatch):
    """[deploy] stopped reading meanwhile. Left as it was the record would be told once more at each ask to come."""
    i = install({OWN: False})
    now = Running(i, monkeypatch)
    i.ask(OWN)
    dead(monkeypatch, i)
    (i.priv / "yerkd.toml").write_text('[deploy]\nwait_rooms = "guest-*"\n')
    for _ in range(2):
        assert i.ask(SECOND).startswith(f"{words.NOT_DONE} the restart did not start ([deploy] wait_rooms does not read") and setup.waits(i.state) == {}
    assert now.posted == [(OWN, DIED)] and len(i.begun) == 1


def test_a_worker_s_key_has_no_line_said(install, monkeypatch):
    now = Running(install({}), monkeypatch)
    setup.told(now.y.state, [{"room": OWN}], DONE)
    assert asyncio.run(now.y.control({"told": True}, {"kind": "worker"}))["ok"] is False and now.posted == [] and setup.told_lines(now.y.state)
