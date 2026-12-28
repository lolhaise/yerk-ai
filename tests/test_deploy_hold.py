"""Checks what an install asks its deploys to wait for (deploy.Waits; [deploy] wait_rooms, wait_most and not_between), since a restart cuts
a room's long turn with what it was doing half done. The cases: a named room's turn and its end, a pattern, the longest wait and who is
named past it, two counts that never mix, a span of the clock and one over midnight, the install's own zone, a rollback that waits for
none of it, two deploys let go by one turn's end, a setting that does not read, and an install that sets nothing. The rooms, their
turns, the unit and the clock are stand-ins; git is a real repository in tmp_path."""
import functools
import http.client
import shutil
import subprocess
import time
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from test_deploy import Fake, git, layer, no_unit, repo, rows, where  # noqa: F401  (no_unit: no test here reaches a real unit)
from yerk_ai import deploy, words
from yerk_ai.ledger import Ledger

TOKYO, NEW_YORK = "Asia/Tokyo", "America/New_York"
ROOM, GUEST, OTHER = "example-room", "guest-a", "guest-b"


def at(clock, zone=TOKYO):
    """That time of one winter day in `zone`, in seconds."""
    h, m = map(int, clock.split(":"))
    return datetime(2026, 1, 14, h, m, tzinfo=ZoneInfo(zone)).timestamp()


class Clock:
    """deploy's clock and its sleep as one: each sleep moves it on, and `then` (seconds in: what happens) runs as it passes."""
    def __init__(self, monkeypatch, start):
        self.start, self.now, self.slept, self.then = start, start, [], []
        monkeypatch.setattr(deploy, "time", SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now, sleep=self.sleep,
                                                            strftime=time.strftime, localtime=time.localtime))

    def sleep(self, s):
        self.slept.append(s)
        assert len(self.slept) < 9000, "still waiting"                 # never a loop without an end
        self.now += s
        while self.then and self.now - self.start >= self.then[0][0]:
            self.then.pop(0)[1]()


class Box(Fake):
    """One install with [deploy] `conf`: its rooms' turns ({room: one runs}), its deploys to a scratch tree on a clock of their own,
    when each restart came (seconds in) and what was posted."""
    def __init__(self, at_, seed, monkeypatch, turns, start="08:00", zone=TOKYO, timezone=TOKYO, **conf):
        self.tree, self.ids = at_ / "tree", seed[1]
        shutil.copytree(seed[0], self.tree)
        super().__init__(self.tree)
        self.priv, self.state = layer(at_, self.tree, **conf)
        if timezone:
            (toml := self.priv / "yerkd.toml").write_text(f'[memory]\ntimezone = "{timezone}"\n\n' + toml.read_text())
        self.turns, self.asked, self.went, self.posts, self.keys = dict(turns), 0, [], [], []
        self.clock = Clock(monkeypatch, at(start, zone))

    def ask(self, state):
        self.asked += 1
        return {**super().ask(state), "rooms": [{"room": r, "busy": b, "waiting": 0, "since": None} for r, b in self.turns.items()]}

    def restart(self):
        self.went.append(self.clock.now - self.clock.start)
        return super().restart()

    def post(self, p):
        self.posts.append(p["machine"]["text"].splitlines())
        self.keys.append(p["machine"]["key"])
        return {"ok": True}

    def turn(self, room, runs):
        return lambda: self.turns.update({room: runs})

    def deploy(self, to=1, **k):
        return deploy.run(self.priv, self.state, self.ids[to], **{"tests": False, "sd": self, "ask": self.ask, "post": self.post,
                                                                  "sleep": self.clock.sleep, **k})

    def says(self, line, to=1):
        return [f"{words.WORKING} deploy {self.ids[to][:7]} {line}"]


@pytest.fixture(scope="module")
def seed(tmp_path_factory):
    """One scratch repository of three commits, which git makes once: each Box has a copy."""
    return repo(tmp_path_factory.mktemp("seed"))


@pytest.fixture
def box(tmp_path, monkeypatch, seed):
    """Makes a Box: box(its rooms' turns, its [deploy] settings), each in a folder of its own."""
    made = []

    def make(turns, **k):
        made.append(Box(tmp_path / f"box{len(made)}", seed, monkeypatch, turns, **k))
        return made[-1]
    return make


def test_a_turn_running_in_a_named_room_holds_the_restart_and_its_end_lets_it_go(box, capsys):
    """The restart comes at the first look after the turn's end, a look every 5 s: one line while it waits, naming the room, and one
    on the card once it went; the terminal has both."""
    b = box({ROOM: False, GUEST: True}, wait_rooms=[GUEST])
    b.clock.then = [(602.0, b.turn(GUEST, False))]
    assert b.deploy() == 0 and b.went == [605.0] and set(b.clock.slept) == {5.0} and b.restarts == [b.ids[1]]
    assert len(b.posts) == 2 and len(set(b.keys)) == 2 and b.posts[0] == b.says("waits for guest-a")
    assert b.posts[1][:4] == [f"{words.DONE} deployed {b.ids[1][:7]}", f"{words.PLAIN} fast tests skipped",
                              f"{words.PLAIN} waited 10 min for guest-a", f"{words.DONE} yerkd up"]
    assert b.posts[1][-1] == f"{words.PLAIN} no turn cut" and capsys.readouterr().out.splitlines() == b.posts[0] + b.posts[1]
    assert rows(b.state) == [("deploy", b.ids[0], b.ids[1], "proven", 0)]


def test_the_checks_run_at_once_and_only_the_restart_waits(box):
    b, ran = box({GUEST: True}, wait_rooms=[GUEST], not_between=["07:30-08:30"]), []
    b.clock.then = [(2400.0, b.turn(GUEST, False))]

    def wall(argv, **k):
        ran.append(b.clock.now - b.clock.start)
        return subprocess.CompletedProcess(argv, 0, "", "")
    assert b.deploy(tests=True, wall=wall, check=lambda *_a: {"none": "no questions"}) == 0
    assert ran and set(ran) == {0.0} and b.went == [2400.0] and f"{words.DONE} fast tests passed" in b.posts[-1]


def test_a_turn_in_a_room_that_is_not_named_holds_nothing(box):
    """The owner's rooms: whatever runs there, the restart comes at once, and a message only waiting in a named room is no turn."""
    b = box({ROOM: True, GUEST: False}, wait_rooms=[GUEST])
    real = b.ask
    b.ask = lambda state: {**(s := real(state)), "rooms": [{**r, "waiting": 2} for r in s["rooms"]]}
    assert b.deploy() == 0 and b.went == [0.0] and b.clock.slept == [] and len(b.posts) == 1
    assert not [x for x in b.posts[0] if "waited" in x]


@pytest.mark.parametrize("names, holds", [(["guest-*"], True), (["*"], True), (["nobody", "guest-?"], True), (["guest-[ab]"], True),
                                          (["guest"], False), (["guest-[b-z]"], False), (["Guest-*"], False), ([], False)])
def test_a_pattern_is_matched_against_a_room_s_whole_name(box, names, holds):
    b = box({GUEST: True}, wait_rooms=names)
    b.clock.then = [(60.0, b.turn(GUEST, False))]
    assert b.deploy() == 0 and b.went == [60.0 if holds else 0.0] and len(b.posts) == 1 + holds


def test_past_wait_most_the_restart_goes_and_the_card_names_each_room_whose_turn_it_cut(box):
    """Two named rooms hold it and one's turn ends in time: the card names the other alone, never the owner's room, and counts the cut."""
    b = box({ROOM: True, GUEST: True, OTHER: True}, wait_rooms=["guest-*"], wait_most=900)
    b.clock.then = [(400.0, b.turn(OTHER, False))]
    led = Ledger(b.state / "ledger.sqlite")
    led.inbound_add("m1", GUEST, "discord", "owner", 2)
    led.inbound_set("m1", state="running", received=b.clock.start - 60)
    assert b.deploy() == 0 and b.went == [900.0]
    assert b.posts[0] == b.says("waits for guest-a and guest-b") and len(b.posts) == 2      # one line, whoever holds it after
    assert [x for x in b.posts[1] if "wait" in x or "cut" in x] == [f"{words.NOT_DONE} waited 15 min, cut guest-a",
                                                                    f"{words.PLAIN} turns cut: 1, each picked up again where it was"]


def test_a_turn_that_begins_in_another_named_room_while_it_waits_holds_it_too(box):
    """The rooms are read afresh at each look: two runs that overlap are one wait, said once as it began, and the card names both."""
    b = box({GUEST: True, OTHER: False}, wait_rooms=["guest-*"])
    b.clock.then = [(100.0, b.turn(OTHER, True)), (200.0, b.turn(GUEST, False)), (500.0, b.turn(OTHER, False))]
    assert b.deploy() == 0 and b.went == [500.0] and b.posts[:-1] == [b.says("waits for guest-a")]
    assert [x for x in b.posts[-1] if "waited" in x] == [f"{words.PLAIN} waited 8 min for guest-a and guest-b"]


def test_two_turns_past_wait_most_are_a_line_each_and_wait_most_0_waits_for_none(box):
    for most, came, took in ((900, 900.0, "15 min"), (0, 0.0, "0 s")):
        b = box({GUEST: True, OTHER: True}, wait_rooms=["guest-*"], wait_most=most)
        assert b.deploy() == 0 and b.went == [came]
        assert [x for x in b.posts[-1] if "waited" in x] == [f"{words.NOT_DONE} waited {took}, cut {r}" for r in (GUEST, OTHER)]


def test_wait_most_not_set_is_two_hours(box):
    b = box({GUEST: True}, wait_rooms=[GUEST])
    assert b.deploy() == 0 and b.went == [7200.0] and f"{words.NOT_DONE} waited 2 h 0 min, cut guest-a" in b.posts[1]


@pytest.mark.parametrize("then, came, said", [
    # a turn of 500 s, far past the rebuild's minute, then a rebuild with that minute whole
    ([(500.0, "turn ends"), (500.0, "rebuild"), (550.0, "rebuilt")], 550.0, "waited 8 min for guest-a"),
    # a rebuild of 40 s first, then a turn of 590: its ten minutes are its own
    ([(0.0, "rebuild"), (0.0, "turn ends"), (40.0, "rebuilt"), (40.0, "turn"), (630.0, "turn ends")], 630.0, "waited 10 min for guest-a"),
    # both at once: the turn's count runs, and what is left of the rebuild has its own minute
    ([(0.0, "rebuild"), (500.0, "turn ends"), (555.0, "rebuilt")], 555.0, "waited 8 min for guest-a")],
    ids=["turn-then-rebuild", "rebuild-then-turn", "both"])
def test_the_rooms_and_the_rebuild_are_counted_apart(box, then, came, said):
    """cap_minutes is 1 and wait_most 600 s: neither wait eats the other's, so the restart is given up on neither and cuts no turn."""
    b = box({GUEST: True}, wait_rooms=[GUEST], wait_most=600, cap_minutes=1)
    does = {"turn": b.turn(GUEST, True), "turn ends": b.turn(GUEST, False), "rebuild": lambda: setattr(b, "rebuilding", True),
            "rebuilt": lambda: setattr(b, "rebuilding", False)}
    for _, what in [x for x in then if not x[0]]:
        does[what]()
    b.clock.then = [(s, does[what]) for s, what in then if s]
    assert b.deploy() == 0 and b.went == [came]
    assert [x for x in b.posts[-1] if "waited" in x] == [f"{words.PLAIN} {said}"]


def test_inside_a_span_the_restart_waits_to_its_end_and_then_for_a_turn_still_running(box):
    """From 08:00 in 07:30-09:30: at 09:30 with no turn running then, whatever ran before, and /status asked nothing till then; with one
    that ends at 10:00, at 10:00, its hour of wait_most counted from the span's end alone."""
    for ends, came, waits in ((3600.0, 5400.0, ["1 h 30 min for 07:30-09:30"]),
                              (7200.0, 7200.0, ["1 h 30 min for 07:30-09:30", "30 min for guest-a"])):
        b = box({GUEST: True}, not_between=["07:30-09:30"], wait_rooms=[GUEST], wait_most=3600)
        b.clock.then = [(ends, b.turn(GUEST, False))]
        assert b.deploy() == 0 and b.went == [came] and b.asked == 3 + (came - 5400) / 5      # 3 as with nothing set, one a look past it
        assert b.posts[:-1] == [b.says("waits out 07:30-09:30"), b.says("waits for guest-a")][:len(waits)]
        assert [x for x in b.posts[-1] if "waited" in x] == [f"{words.PLAIN} waited {x}" for x in waits]


@pytest.mark.parametrize("start, came", [("21:59", 0.0), ("22:00", 28800.0), ("23:30", 23400.0), ("00:00", 21600.0), ("05:59", 60.0), ("06:00", 0.0)])
def test_a_span_over_midnight_holds_on_both_sides_of_it(box, start, came):
    b = box({ROOM: False}, start=start, not_between=["12:00-12:30", "22:00-06:00"])
    assert b.deploy() == 0 and b.went == [came] and b.posts[:-1] == ([b.says("waits out 22:00-06:00")] if came else [])


def test_spans_that_run_on_into_each_other_are_one_wait_and_a_second_span_later_is_named_too(box):
    b = box({GUEST: True}, not_between=["07:30-09:00", "8:50 - 9:30", "10:00-10:30"], wait_rooms=[GUEST])
    b.clock.then = [(8000.0, b.turn(GUEST, False))]                      # at 10:13, inside the second
    assert b.deploy() == 0 and b.went == [9000.0]
    assert b.posts[:-1] == [b.says("waits out 07:30-09:30"), b.says("waits for guest-a"), b.says("waits out 10:00-10:30")]
    assert [x for x in b.posts[-1] if "waited" in x] == [f"{words.PLAIN} waited 2 h 0 min for 07:30-09:30 and 10:00-10:30",
                                                         f"{words.PLAIN} waited 30 min for guest-a"]


@pytest.fixture
def machine(monkeypatch):
    """This machine's own zone, set to New York for the test."""
    with monkeypatch.context() as m:
        m.setenv("TZ", NEW_YORK)
        time.tzset()
        yield
    time.tzset()


@pytest.mark.parametrize("timezone, zone, came", [(TOKYO, TOKYO, 5400.0), (TOKYO, NEW_YORK, 0.0), ("", NEW_YORK, 5400.0), ("", TOKYO, 0.0)])
def test_a_span_is_read_on_the_install_s_clock_and_never_the_machine_s(box, machine, timezone, zone, came):
    """[memory] timezone is the install's; with none set it is the machine's, as everywhere else. 08:00 in `zone` is when it starts."""
    b = box({ROOM: False}, zone=zone, timezone=timezone, not_between=["07:30-09:30"])
    assert b.deploy() == 0 and b.went == [came]


def test_a_rollback_waits_for_no_room_and_no_span(box):
    """The build is broken: a turn began in the named room as it started and the span has too, and the way back comes at once."""
    b = box({GUEST: False}, start="07:29", wait_rooms=[GUEST], not_between=["07:30-09:30"])
    b.connected = lambda commit: commit != b.ids[1]
    real = b.restart

    def restart():
        real()
        b.clock.now += 120
        b.turns[GUEST] = True
        return True
    b.restart = restart
    assert b.deploy() == 1 and b.went == [0.0, 122.0] and b.restarts == [b.ids[1], b.ids[0]]      # 2 s: the proof's one look more
    assert len(b.posts) == 1 and f"{words.DONE} rolled back to {b.ids[0][:7]}" in b.posts[0] and "waited" not in str(b.posts)


@pytest.mark.parametrize("conf", [{}, {"wait_rooms": [], "not_between": []}, {"wait_most": 60}], ids=["none", "empty", "most-alone"])
def test_nothing_set_asks_nothing_more_and_a_deploy_goes_as_before(box, conf):
    """Three calls to /status, as before these settings: the rooms served, the look at a rebuild, the proof."""
    b = box({ROOM: True, GUEST: True}, **conf)
    assert b.deploy() == 0 and b.went == [0.0] and b.clock.slept == [] and b.asked == 3 and len(b.posts) == 1
    assert b.posts[0] == [f"{words.DONE} deployed {b.ids[1][:7]}", f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up",
                          f"{words.DONE} channel connected", f"{words.DONE} status answers", f"{words.DONE} running {b.ids[1][:7]}",
                          f"{words.DONE} rooms served: 2 of 2", f"{words.PLAIN} no turn cut"]


SPAN = " is no span like 08:00-10:00"
UNREAD = [({"wait_rooms": "guest-*"}, "wait_rooms", 'not a list, like ["guest-*"]'),
          ({"wait_rooms": ["guest-*", ""]}, "wait_rooms", '"" is no room name or pattern'),
          ({"wait_rooms": ["guest-[ab"]}, "wait_rooms", "guest-[ab is no room name or pattern"),
          ({"wait_rooms": [" guest-a"]}, "wait_rooms", '" guest-a" is no room name or pattern'),
          ({"wait_rooms": [7]}, "wait_rooms", "7 is no room name or pattern"),
          ({"wait_most": "2h"}, "wait_most", "2h is no count of seconds"), ({"wait_most": -1}, "wait_most", "-1 is no count of seconds"),
          ({"wait_most": True}, "wait_most", "true is no count of seconds"),
          ({"not_between": "08:00-10:00"}, "not_between", 'not a list, like ["08:00-10:00"]'),
          ({"not_between": ["08:00"]}, "not_between", "08:00" + SPAN), ({"not_between": ["8.00-10.00"]}, "not_between", "8.00-10.00" + SPAN),
          ({"not_between": ["08:00-24:50"]}, "not_between", "08:00-24:50" + SPAN), ({"not_between": [800]}, "not_between", "800" + SPAN),
          ({"not_between": ["10:00-10:00"]}, "not_between", "10:00-10:00" + SPAN),
          ({"not_between": ["00:00-12:00", "12:00-00:00"]}, "not_between", "its spans leave no time for a restart")]


@pytest.mark.parametrize("conf, key, why", UNREAD, ids=[f"{k}-{n}" for n, (_, k, _w) in enumerate(UNREAD)])
def test_a_setting_that_does_not_read_refuses_the_deploy_before_anything_runs(box, conf, key, why):
    """Never read as no hold: no check runs, nothing moves or restarts, and the card says which setting and why."""
    b = box({ROOM: False}, start="12:00", **conf)
    assert b.deploy(tests=True, wall=b.wall) == 1
    assert b.checks == [] and b.restarts == [] and where(b.tree) == ("main", b.ids[0]) and not (b.state / deploy.CHECKS).exists()
    assert b.posts == [[f"{words.NOT_DONE} not deployed", f"{words.PLAIN} [deploy] {key} does not read", f"{words.PLAIN} {why}"]]
    assert rows(b.state) == [("deploy", b.ids[0], "", "refused", 0)]


def test_a_zone_that_does_not_read_refuses_a_deploy_that_has_a_span_and_every_bad_setting_is_named_at_once(box):
    b = box({ROOM: False}, timezone="Asia/Nowhere", wait_most="2h", not_between=["07:30-09:30"])
    assert b.deploy() == 1 and b.restarts == []
    assert b.posts == [[f"{words.NOT_DONE} not deployed", f"{words.PLAIN} [deploy] wait_most does not read",
                        f"{words.PLAIN} 2h is no count of seconds", f"{words.PLAIN} [deploy] not_between does not read",
                        f"{words.PLAIN} [memory] timezone Asia/Nowhere is no zone"]]


def test_of_two_deploys_one_turn_s_end_lets_go_one_restarts_and_the_other_gives_up(box):
    """The second is started while the first waits and waits for the same turn; the first to go is the one there is, and the other, whose
    outcome the needs pipeline reads as nothing failed and nothing deployed, says why."""
    b, codes = box({GUEST: True}, wait_rooms=[GUEST]), []
    b.clock.then = [(100.0, lambda: codes.append(b.deploy(to=2))), (600.0, b.turn(GUEST, False))]
    assert b.deploy() == 1 and codes == [0] and b.restarts == [b.ids[2]] and where(b.tree) == ("main", b.ids[2])
    assert rows(b.state) == [("deploy", b.ids[0], b.ids[2], "proven", 0), ("deploy", b.ids[0], b.ids[1], "gave up", 0)]
    assert b.posts[-1] == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} another deploy went in the wait",
                           f"{words.PLAIN} fast tests skipped", f"{words.PLAIN} waited 10 min for guest-a"]


@pytest.mark.parametrize("kind, outcome, waits, goes", [("deploy", "begun", True, False), ("deploy", "proof failed", True, False),
                                                        ("deploy", "refused", True, True), ("deploy", "tests failed", True, True),
                                                        ("deploy", "gave up", True, True), ("rollback", "proven", True, True),
                                                        ("deploy", "begun", False, True)])
def test_a_deploy_that_waited_goes_after_no_other_s_restart_and_one_that_never_waited_goes_as_before(box, kind, outcome, waits, goes):
    """A row written in its wait: another deploy at its restart or past it stops this one, a deploy that restarted nothing does not. One that
    did not wait looks at no row, as before."""
    b = box({GUEST: waits}, wait_rooms=[GUEST])
    led = Ledger(b.state / "ledger.sqlite")

    def other():
        led.deploy(kind=kind, unit="yerkd-fake", before=b.ids[0], after=b.ids[2], outcome=outcome, cut=0)
        b.turns[GUEST] = False
    b.clock.then = [(60.0, other)]
    if not waits:
        other()
    assert b.deploy() == (0 if goes else 1) and b.went == ([60.0 * waits] if goes else [])
    assert rows(b.state)[-1] == ("deploy", b.ids[0], b.ids[1], "proven" if goes else "gave up", 0)


def test_of_two_at_their_restart_in_the_same_moment_the_first_to_write_its_row_goes(box, monkeypatch):
    """Each writes its row and then looks for one before its own, so one of them always goes, never both and never neither."""
    class Two(Ledger):
        def deploy(self, row_id=0, **row):
            mine = super().deploy(row_id, **row)
            if not row_id and row["outcome"] == "begun":
                super().deploy(**{**row, "after": "f" * 40})            # the other's, a moment later
            return mine
    monkeypatch.setattr(deploy, "Ledger", Two)
    b = box({GUEST: True}, wait_rooms=[GUEST])
    b.clock.then = [(60.0, b.turn(GUEST, False))]
    assert b.deploy() == 0 and b.went == [60.0] and [r[3] for r in rows(b.state)] == ["proven", "begun"]


def test_a_tree_that_moved_or_a_ctrl_c_in_the_wait_restarts_nothing_and_says_how_long_it_waited(box):
    """The look right before a restart is as before: a checkout moved in the wait refuses the deploy. No turn is called cut where none was,
    past wait_most too."""
    def stop():
        raise KeyboardInterrupt
    for what, most, code, outcome, why, took in (
            ("moved", 7200, 1, "refused", [words.TREE_MOVED], "10 min"), ("moved", 60, 1, "refused", [words.TREE_MOVED], "1 min"),
            ("stopped", 7200, 130, "fault", ["KeyboardInterrupt in stop", words.NOTHING_STOPPED], "10 min")):
        b = box({GUEST: True}, wait_rooms=[GUEST], wait_most=most)
        b.clock.then = [(605.0, stop)] if what == "stopped" else [
            (30.0, functools.partial(git, b.tree, "merge", "-q", "--ff-only", b.ids[1])), (600.0, b.turn(GUEST, False))]
        assert b.deploy(to=2) == code and b.restarts == [] and rows(b.state)[-1][3] == outcome
        assert b.posts[-1] == [f"{words.NOT_DONE} not deployed", *[f"{words.PLAIN} {x}" for x in why], f"{words.PLAIN} fast tests skipped",
                               f"{words.PLAIN} waited {took} for guest-a"]


def test_the_proof_after_a_wait_wants_the_rooms_served_at_its_end_not_at_the_deploy_s_start(box):
    """Hours may pass: a room taken out in them is not one the new build lost, which would roll a good build back, and one made in them counts."""
    b = box({ROOM: False, GUEST: True, OTHER: False}, wait_rooms=[GUEST])
    b.clock.then = [(60.0, lambda: (b.turns.pop(OTHER), b.turns.update({GUEST: False, "guest-c": False, "guest-d": False})))]
    assert b.deploy() == 0 and b.restarts == [b.ids[1]] and f"{words.DONE} rooms served: 4 of 4" in b.posts[-1]


def test_a_yerkd_that_stops_answering_in_the_wait_is_on_the_rebuild_s_count_and_no_room_s(box):
    """It may be rebuilding. A turn of 200 s and then 50 s with no answer, inside the rebuild's minute: it goes, and the card has the turn's time
    alone. No answer for longer than that minute gives up, as with nothing set, whatever room held the restart before."""
    for back, code, came, said in ((250.0, 0, [250.0], []), (None, 1, [], ["waited 1 min and gave up", words.NOT_ANSWERING_WHY])):
        b = box({GUEST: True}, wait_rooms=[GUEST], cap_minutes=1)
        b.silent, real = False, b.ask
        b.ask = lambda state, b=b, real=real: None if b.silent else real(state)
        b.clock.then = [(200.0, functools.partial(setattr, b, "silent", True))]
        b.clock.then += [(back, lambda b=b: (setattr(b, "silent", False), b.turns.update({GUEST: False})))] if back else []
        assert b.deploy() == code and b.went == came
        assert [x for x in b.posts[-1] if "wait" in x or "answering" in x] == [f"{words.PLAIN} {x}" for x in [*said, "waited 3 min for guest-a"]]


def test_a_waiting_line_that_cannot_be_posted_ends_no_deploy(box, capsys):
    """yerkd restarted under the post, by a room's own setting say: the terminal has the line, and the deploy goes on waiting."""
    b, real = box({GUEST: True}, wait_rooms=[GUEST]), Box.post

    def post(p):
        if "waits for" in p["machine"]["text"]:
            raise http.client.IncompleteRead(b"")
        return real(b, p)
    b.clock.then = [(60.0, b.turn(GUEST, False))]
    assert b.deploy(post=post) == 0 and b.went == [60.0]
    got = capsys.readouterr()
    assert got.out.splitlines()[:1] == b.says("waits for guest-a") and "the waiting line was not posted: IncompleteRead in post" in got.err
