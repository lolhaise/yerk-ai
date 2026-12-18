"""The keeper for outside sites (yerk_ai/sites.py, `yerk sites`): its state, the pause, the lift, the ask, the large asks,
the yield and the command. Every family, host, room, caller and number here is made up; no request leaves the machine."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from yerk_ai import cli, sites
from yerk_ai.config import EXAMPLE_PRIVATE

ZONE = timezone(timedelta(hours=-5))
FAM = {"heronboard": ("heronboard.example", "heron-apply.example"), "quillpost": ("quillpost.example",)}
CONF = {"room": "made-up-owning-room", "heronboard": {"per_night": 7, "pace_s": 4}}


class Clock:
    """A made-up clock: what it answers moves only when a test moves it."""

    def __init__(self, at: datetime):
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def on(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2031, 3, day, hour, minute, tzinfo=ZONE)


def keeper(folder: Path, clock: Clock, conf: object = CONF) -> sites.Keeper:
    return sites.Keeper(folder, conf, clock, FAM)


def now_json(folder: Path) -> dict:
    return json.loads((folder / "now.json").read_text())


def paused_until(k: sites.Keeper, family: str) -> str | None:
    return k.state()["families"][family]["paused_until"]


def rows(folder: Path, sql: str) -> list[tuple]:
    with closing(sqlite3.connect(folder / "keeper.sqlite")) as c:
        return c.execute(sql).fetchall()


def test_a_pause_one_call_writes_is_answered_by_a_fresh_keeper_on_the_same_folder_and_now_json_holds_it(tmp_path):
    clock = Clock(on(10, 17))
    assert keeper(tmp_path, clock).tell("429", "made.up.reader", url="https://north.heronboard.example/jobs/9")["answer"] == "paused"
    held = {"suffixes": ["heronboard.example", "heron-apply.example"], "kept": True, "paused_until": "2031-03-11T05:00:00-05:00",
            "yield_until": None, "pace_s": 4}
    assert now_json(tmp_path)["families"]["heronboard"] == held and (tmp_path / "now.json").stat().st_mode & 0o777 == 0o600
    code, line = keeper(tmp_path, clock).ask(5, "2031-03-14T09:00", "made.up.batch", family="heronboard")
    assert (code, line) == (75, {"answer": "wait", "id": None, "family": "heronboard", "at": "2031-03-11T05:00:00-05:00", "why": "paused"})
    assert now_json(tmp_path)["families"]["quillpost"] == {"suffixes": ["quillpost.example"], "kept": False, "paused_until": None,
                                                           "yield_until": None, "pace_s": None}
    (tmp_path / "now.json").write_text("{half a file")
    assert keeper(tmp_path, clock).state(write=True)["families"]["heronboard"] == held == now_json(tmp_path)["families"]["heronboard"]


def test_with_keeper_off_or_no_sites_table_an_ask_goes_and_a_429_pauses_nothing(tmp_path):
    clock = Clock(on(10, 17))
    keeper(tmp_path, clock).tell("429", "made.up.reader", url="https://north.heronboard.example/jobs/9")
    (tmp_path / "keeper.off").touch()
    code, line = keeper(tmp_path, clock).ask(5, "21:00", "made.up.batch", family="heronboard")
    assert (code, line["answer"], line["granted"], line["why"]) == (0, "go", 5, "the keeper is off")
    assert now_json(tmp_path)["off"] is True and now_json(tmp_path)["families"]["heronboard"]["paused_until"] is None
    off_inflight = {"answer": "kept", "family": "heronboard", "yield_until": None}
    assert keeper(tmp_path, clock).inflight("made-up-customer-room", "https://apply.heron-apply.example/form/1") == off_inflight
    assert now_json(tmp_path)["families"]["heronboard"]["yield_until"] is None
    bare = tmp_path / "bare"
    assert keeper(bare, clock, conf=None).tell("429", "made.up.reader", url="https://a.heronboard.example/")["answer"] == "kept"
    assert keeper(bare, clock, conf=None).ask(5, "21:00", "made.up.batch", family="heronboard")[0] == 0
    assert keeper(bare, clock, conf=None).inflight("made-up-customer-room", "https://apply.heron-apply.example/form/2") == off_inflight
    assert {(f["paused_until"], f["yield_until"]) for f in now_json(bare)["families"].values()} == {(None, None)} and now_json(bare)["off"] is True


def test_a_429_on_one_host_pauses_another_host_of_its_family_for_another_caller_to_the_later_of_4am_and_twelve_hours(tmp_path):
    clock = Clock(on(10, 4, 33))
    k = keeper(tmp_path, clock)
    assert k.tell("429", "made.up.reader", url="https://north.heronboard.example/jobs/9") == \
        {"answer": "paused", "family": "heronboard", "paused_until": "2031-03-11T04:00:00-05:00"}
    code, line = k.ask(2, "2031-03-10T09:00", "made.up.other", url="https://jobs.heron-apply.example/list")
    assert (code, line["answer"], line["why"]) == (1, "no", "paused past your by (made.up.reader met a wall)")
    late = keeper(tmp_path / "late", Clock(on(10, 17)))
    assert late.tell("challenge", "made.up.reader", family="heronboard")["paused_until"] == "2031-03-11T05:00:00-05:00"
    assert paused_until(keeper(tmp_path / "late", Clock(on(11, 5))), "heronboard") is None


def test_a_second_pause_within_seven_days_lasts_72_hours_and_a_403_or_a_remote_rung_pauses_nothing(tmp_path):
    clock = Clock(on(10, 17))
    k = keeper(tmp_path, clock)
    assert k.tell("403", "made.up.reader", url="https://north.heronboard.example/")["answer"] == "kept"
    assert k.tell("challenge", "made.up.reader", url="https://north.heronboard.example/", rung="L3")["answer"] == "kept"
    assert paused_until(k, "heronboard") is None
    k.tell("429", "made.up.reader", url="https://north.heronboard.example/")
    clock.at = on(13, 10)
    assert k.tell("429", "made.up.batch", family="heronboard")["paused_until"] == "2031-03-16T10:00:00-05:00"
    clock.at = on(25, 10)
    assert k.tell("429", "made.up.batch", family="heronboard")["paused_until"] == "2031-03-26T04:00:00-05:00"


def test_a_lift_is_refused_for_a_callers_name_and_done_for_the_owner_and_the_owning_room_recorded_with_who(tmp_path):
    clock = Clock(on(10, 17))
    k = keeper(tmp_path, clock)
    k.tell("429", "made.up.reader", family="heronboard")
    assert k.lift("heronboard", "made.up.batch", "it looks quiet") == \
        (1, {"answer": "no", "family": "heronboard", "why": "only the owner or the owning room lifts a pause"})
    assert paused_until(k, "heronboard") is not None
    assert k.lift("heronboard", "owner", "a made-up reason") == (0, {"answer": "lifted", "family": "heronboard", "by": "owner"})
    clock.at = on(10, 18)
    k.tell("429", "made.up.reader", family="heronboard")
    assert k.lift("heronboard", "made-up-owning-room", "another made-up reason")[0] == 0 and paused_until(k, "heronboard") is None
    assert rows(tmp_path, "SELECT lifted_by, lift_why FROM pause ORDER BY id") == [("owner", "a made-up reason"),
                                                                           ("made-up-owning-room", "another made-up reason")]


def test_a_kept_family_grants_what_is_left_of_its_night_with_its_pace_and_a_watched_family_goes(tmp_path):
    clock = Clock(on(10, 22))
    k = keeper(tmp_path, clock)
    first = k.ask(4, "23:30", "made.up.batch", family="heronboard")
    assert first == (0, {"answer": "go", "id": 1, "family": "heronboard", "granted": 4, "pace_s": 4, "until": "2031-03-11T04:00:00-05:00"})
    second = k.ask(4, "23:30", "made.up.other", url="https://south.heronboard.example/")
    assert (second[0], second[1]["granted"], second[1]["pace_s"]) == (0, 3, 4)
    assert k.ask(1, "23:30", "made.up.batch", family="heronboard") == (1, {"answer": "no", "id": 3, "family": "heronboard",
                                                                              "why": "the night's budget is spent"})
    assert k.ask(900, "23:30", "made.up.batch", family="quillpost")[1]["granted"] == 900
    assert k.done(1, 2, 1, 0) == (0, {"answer": "done", "id": 1})
    assert rows(tmp_path, "SELECT done_sent, done_429, done_challenge FROM ask WHERE id = 1") == [(2, 1, 0)]
    assert k.done(2, 0, 0, 0) == (0, {"answer": "done", "id": 2})              # a report gives nothing back to the night
    assert k.ask(1, "23:30", "made.up.third", family="heronboard") == (1, {"answer": "no", "id": 5, "family": "heronboard",
                                                                              "why": "the night's budget is spent"})
    clock.at = on(11, 4, 1)
    assert k.ask(7, "05:00", "made.up.batch", family="heronboard")[1]["granted"] == 7


def test_a_large_ask_waits_with_one_notice_until_the_owning_room_grants_or_refuses_and_past_its_by_is_no(tmp_path):
    clock = Clock(on(10, 22))
    k = keeper(tmp_path, clock, conf={**CONF, "quillpost": {"large": 50}})
    code, line = k.ask(60, "23:30", "made.up.batch", family="quillpost", why="a made-up sweep")
    assert (code, line) == (75, {"answer": "wait", "id": 1, "family": "quillpost", "at": "2031-03-10T22:10:00-05:00",
                                 "why": "a large ask: sent to the owning room"})
    assert k.ask(60, "23:30", "made.up.batch", family="quillpost")[0] == 75
    assert k.pending() == ["keeper: made.up.batch asks for 60 requests on quillpost by 2031-03-10T23:30:00-05:00 (a made-up sweep). "
                           "Grant: yerk sites grant 1 --by owner|ROOM [--standing-per-night N --window HH:MM-HH:MM]; "
                           "refuse: yerk sites refuse 1 --by owner|ROOM"]
    nobody = (1, {"answer": "no", "id": 1, "why": "only the owner or the owning room grants or refuses an ask"})
    assert k.answered(1, "granted", "made.up.batch") == nobody == k.answered(1, "refused", "made.up.batch")
    assert k.answered(1, "granted", "", 100, "00:00-23:59") == nobody
    assert rows(tmp_path, "SELECT answer, answered_by FROM ask") == [("held", None)] and rows(tmp_path, "SELECT * FROM standing") == []
    assert k.ask(60, "23:30", "made.up.batch", family="quillpost")[0] == 75
    assert k.answered(1, "granted", "owner") == (0, {"answer": "granted", "id": 1, "family": "quillpost", "by": "owner"})
    assert k.ask(60, "23:30", "made.up.batch", family="quillpost")[1] == {"answer": "go", "id": 1, "family": "quillpost", "granted": 60,
                                                                          "pace_s": None, "until": "2031-03-11T04:00:00-05:00"}
    assert k.answered(1, "refused", "owner") == (1, {"answer": "no", "id": 1, "why": "ask 1 waits for no answer (go)"})
    assert k.ask(60, "23:30", "made.up.batch", family="quillpost")[1]["id"] == 2
    assert k.answered(2, "refused", "made.up.reader")[0] == 1 and k.ask(60, "23:30", "made.up.batch", family="quillpost")[0] == 75
    assert k.answered(2, "refused", "made-up-owning-room")[1]["by"] == "made-up-owning-room"
    assert rows(tmp_path, "SELECT id, answered_by FROM ask ORDER BY id") == [(1, "owner"), (2, "made-up-owning-room")]
    assert k.ask(60, "23:30", "made.up.batch", family="quillpost") == (1, {"answer": "no", "id": 2, "family": "quillpost",
                                                                          "why": "refused by the owning room"})
    k.ask(60, "23:30", "made.up.batch", family="quillpost")
    clock.at = on(10, 23, 31)
    assert k.ask(60, "2031-03-10T23:30", "made.up.batch", family="quillpost")[1]["why"] == "your by has passed"
    assert len(k.pending()) == 2


def test_a_standing_grant_answers_the_next_nights_same_ask_inside_its_window_and_waits_outside_it(tmp_path):
    clock = Clock(on(10, 22))
    k = keeper(tmp_path, clock, conf={**CONF, "quillpost": {"large": 50}})
    k.ask(60, "23:30", "made.up.batch", family="quillpost")
    assert k.answered(1, "granted", "made.up.batch", 100000, "00:00-23:59")[0] == 1 and rows(tmp_path, "SELECT * FROM standing") == []
    assert k.answered(1, "granted", "made-up-owning-room", 100, "21:30-23:45")[0] == 0
    assert rows(tmp_path, "SELECT caller, per_night, window, given_by, why FROM standing") == \
        [("made.up.batch", 100, "21:30-23:45", "made-up-owning-room", "ask 1")]
    k.pending()
    clock.at = on(11, 21, 40)
    first, second = (k.ask(60, "23:30", "made.up.batch", family="quillpost") for _ in range(2))
    assert (first[0], first[1]["granted"], second[0], second[1]["granted"]) == (0, 60, 0, 40)
    assert k.done(first[1]["id"], 0, 0, 0)[0] == 0                            # a report gives nothing back to the standing grant
    assert k.ask(60, "23:30", "made.up.batch", family="quillpost")[1]["why"] == "the night's budget is spent"
    assert k.pending() == []
    clock.at = on(12, 9)
    assert k.ask(60, "11:00", "made.up.batch", family="quillpost")[1]["answer"] == "wait"


def test_a_seeded_standing_grant_goes_with_no_notice_and_only_the_owner_or_the_owning_room_seeds_one(tmp_path):
    clock = Clock(on(10, 4, 20))
    k = keeper(tmp_path, clock, conf={**CONF, "quillpost": {"large": 50}})
    assert k.standing("made.up.batch", "quillpost", 5000, "04:15-07:25", "made.up.batch", "a made-up why")[0] == 1
    assert k.standing("made.up.batch", "quillpost", 5000, "04:15-07:25", "made-up-owning-room", "the room's made-up word") == \
        (0, {"answer": "granted", "standing": 1, "family": "quillpost"})
    assert k.ask(1200, "07:25", "made.up.batch", family="quillpost")[1]["granted"] == 1200 and k.pending() == []
    assert rows(tmp_path, "SELECT given_by, why FROM standing") == [("made-up-owning-room", "the room's made-up word")]


def test_an_application_in_flight_holds_a_batch_of_its_family_until_its_end_and_ten_minutes(tmp_path):
    clock = Clock(on(10, 14))
    k = keeper(tmp_path, clock)
    assert k.inflight("made-up-customer-room", "https://apply.heron-apply.example/form/3")["yield_until"] == "2031-03-10T14:25:00-05:00"
    assert k.inflight("made-up-customer-room", "https://nowhere-in-a-family.example/")["family"] == ""
    clock.at = on(10, 14, 5)
    k.inflight("made-up-customer-room", "https://apply.heron-apply.example/form/4")
    assert now_json(tmp_path)["families"]["heronboard"]["yield_until"] == "2031-03-10T14:30:00-05:00"
    code, line = k.ask(3, "18:00", "made.up.batch", family="heronboard")
    assert (code, line["at"], line["why"]) == (75, "2031-03-10T14:30:00-05:00", "an application is in flight on this family")
    clock.at = on(10, 14, 30)
    assert k.ask(3, "18:00", "made.up.batch", family="heronboard")[0] == 0


def run(capsys, *argv: str) -> tuple[int, list[str]]:
    code = cli.main(["sites", *argv])
    return code, capsys.readouterr().out.splitlines()


@pytest.fixture
def made_up(tmp_path, monkeypatch):
    monkeypatch.setattr(sites, "FAMILIES", FAM)
    (priv := tmp_path / "private").mkdir()
    (priv / "yerkd.toml").write_text('[sites]\nroom = "made-up-owning-room"\n\n[sites.heronboard]\nper_night = 7\npace_s = 4\n\n'
                                     '[sites.quillpost]\nlarge = 50\n')
    return ["--state", str(tmp_path / "state"), "--private", str(priv)]


def test_the_command_says_one_json_line_with_exit_0_75_1_and_69_and_tell_and_inflight_never_fail_their_caller(tmp_path, capsys, made_up):
    soon, late = ((datetime.now().astimezone() + d).isoformat(timespec="seconds") for d in (timedelta(hours=1), timedelta(days=30)))
    code, out = run(capsys, "ask", "--family", "heronboard", "--n", "3", "--by", late, "--caller", "made.up.batch", *made_up)
    assert code == 0 and len(out) == 1 and json.loads(out[0])["granted"] == 3
    assert run(capsys, "tell", "--url", "https://x.heronboard.example/a", "--what", "429", "--caller", "made.up.reader", *made_up)[0] == 0
    code, out = run(capsys, "ask", "--family", "heronboard", "--n", "3", "--by", late, "--caller", "made.up.batch", *made_up)
    assert code == 75 and len(out) == 1 and json.loads(out[0])["answer"] == "wait"
    code, out = run(capsys, "ask", "--url", "https://y.heronboard.example/b", "--n", "3", "--by", soon, "--caller", "made.up.batch", *made_up)
    assert code == 1 and len(out) == 1 and json.loads(out[0])["answer"] == "no"
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the state folder would be")
    walled = ["--state", str(blocked), "--private", made_up[3]]
    code, out = run(capsys, "ask", "--family", "heronboard", "--n", "3", "--by", late, "--caller", "made.up.batch", *walled)
    assert code == 69 and len(out) == 1 and json.loads(out[0])["answer"] == "down"
    assert run(capsys, "tell", "--family", "heronboard", "--what", "challenge", "--caller", "made.up.reader", *walled) == (0, [])
    assert run(capsys, "inflight", "--room", "made-up-room", "--url", "https://x.heronboard.example/", *walled) == (0, [])
    assert run(capsys, "tell", "--what", "a word it does not know", *made_up) == (0, [])

    def broken(state: str | None, private: str | None) -> tuple[Path, object]:
        raise RuntimeError("a made-up fault")
    assert sites.main(["inflight", "--room", "made-up-room", "--url", "https://x.heronboard.example/"], broken, datetime.now) == 0
    assert sites.main(["ask", "--family", "heronboard", "--n", "1", "--by", late, "--caller", "made.up.batch"], broken, datetime.now) == 69
    assert "lift" in sites.parser().format_help()


def test_pending_prints_each_notice_once_and_lift_through_the_command_takes_the_owner_alone(tmp_path, capsys, made_up):
    run(capsys, "tell", "--family", "heronboard", "--what", "challenge", "--caller", "made.up.reader", *made_up)
    code, out = run(capsys, "pending", *made_up)
    assert code == 0 and len(out) == 1 and out[0].startswith("keeper: heronboard paused until ")
    assert out[0].endswith(": made.up.reader met a challenge. Lift it: yerk sites lift --family heronboard --by owner|ROOM --why WORDS")
    assert run(capsys, "pending", *made_up) == (0, [])
    late = (datetime.now().astimezone() + timedelta(days=30)).isoformat(timespec="seconds")
    assert run(capsys, "ask", "--family", "quillpost", "--n", "60", "--by", late, "--caller", "made.up.batch", *made_up)[0] == 75
    assert run(capsys, "pending", *made_up)[1][0].endswith("refuse: yerk sites refuse 1 --by owner|ROOM")
    assert run(capsys, "refuse", "1", "--by", "made.up.batch", *made_up)[0] == 1 and run(capsys, "grant", "1", *made_up)[0] == 1
    code, out = run(capsys, "grant", "1", "--by", "made-up-owning-room", *made_up)
    assert code == 0 and json.loads(out[0]) == {"answer": "granted", "id": 1, "family": "quillpost", "by": "made-up-owning-room"}
    assert json.loads(run(capsys, "ask", "--family", "quillpost", "--n", "60", "--by", late, "--caller", "made.up.batch", *made_up)[1][0])["granted"] == 60
    assert run(capsys, "lift", "--family", "heronboard", "--by", "made.up.reader", "--why", "w", *made_up)[0] == 1
    assert run(capsys, "lift", "--family", "heronboard", "--by", "owner", "--why", "a made-up reason", *made_up)[0] == 0
    code, out = run(capsys, "state", *made_up)
    assert code == 0 and json.loads(out[0])["families"]["heronboard"]["paused_until"] is None
    assert os.path.isfile(Path(made_up[1]) / "sites" / "keeper.sqlite")


def test_an_install_whose_settings_have_no_sites_table_or_no_file_at_all_runs_the_command_with_the_keeper_off(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sites, "FAMILIES", FAM)
    for case in ("settings with no sites table", "no settings file"):
        (priv := tmp_path / case.replace(" ", "-") / "private").mkdir(parents=True)
        if case.startswith("settings"):
            (priv / "yerkd.toml").write_text("# made-up settings with no [sites] table\n[needs]\nhold_minutes = 10\n")
        where = ["--state", str(priv.parent / "state"), "--private", str(priv)]
        code, out = run(capsys, "tell", "--url", "https://north.heronboard.example/jobs/3", "--what", "429", "--caller", "made.up.reader", *where)
        assert (code, json.loads(out[0])) == (0, {"answer": "kept", "family": "heronboard", "paused_until": None}), case
        code, out = run(capsys, "ask", "--family", "heronboard", "--n", "3", "--by", "2099-01-01T00:00", "--caller", "made.up.batch", *where)
        assert (code, json.loads(out[0])["answer"], json.loads(out[0])["why"]) == (0, "go", "the keeper is off"), case
        assert now_json(priv.parent / "state" / "sites")["off"] is True, case


NO_PRIVATE = {"answer": "no", "why": "no private folder: pass --private or set $YERK_PRIVATE"}


def test_a_sites_command_with_no_private_folder_refuses_and_leaves_the_state_as_it_was(tmp_path, capsys, monkeypatch, made_up):
    # A keeper that is on, in the folder an install's own state falls back to, then every action with neither --private nor
    # $YERK_PRIVATE (so the private folder is the fake example layer, whose settings hold no [sites]): with no flag at all, and
    # with --state alone, the add-on's tail on a server with no private folder.
    late = (datetime.now().astimezone() + timedelta(days=30)).isoformat(timespec="seconds")
    home = tmp_path / "xdg" / "yerk"
    assert run(capsys, "tell", "--family", "heronboard", "--what", "challenge", "--caller", "made.up.reader", "--state", str(home), *made_up[2:])[0] == 0
    folder = home / "sites"
    before, names = {n: (folder / n).read_bytes() for n in ("now.json", "keeper.sqlite")}, sorted(os.listdir(folder))
    assert json.loads(before["now.json"])["off"] is False and json.loads(before["now.json"])["families"]["heronboard"]["paused_until"]
    monkeypatch.delenv("YERK_PRIVATE", raising=False)
    monkeypatch.delenv("YERK_STATE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    calls = [("ask", ["--family", "heronboard", "--n", "3", "--by", late, "--caller", "made.up.batch"], 69), ("state", [], 69),
             ("pending", [], 69), ("tell", ["--url", "https://x.heronboard.example/a", "--what", "429", "--caller", "made.up.reader"], 0),
             ("inflight", ["--room", "made-up-room", "--url", "https://x.heronboard.example/"], 0), ("state", ["--write"], 69),
             ("done", ["--id", "1", "--sent", "0", "--r429", "0", "--challenges", "0"], 69), ("grant", ["1", "--by", "owner"], 69),
             ("refuse", ["1", "--by", "owner"], 69), ("lift", ["--family", "heronboard", "--by", "owner", "--why", "a made-up reason"], 69)]
    for flags in ([], ["--state", str(home)]):
        for action, args, code in calls:
            got, out = run(capsys, action, *args, *flags)
            assert (got, [json.loads(line) for line in out]) == (code, [NO_PRIVATE]), (action, args, flags)
    assert {n: (folder / n).read_bytes() for n in before} == before and sorted(os.listdir(folder)) == names
    never = tmp_path / "a-state-folder-never-made"
    assert run(capsys, "tell", "--family", "heronboard", "--what", "429", "--caller", "made.up.reader", "--state", str(never))[0] == 0
    assert run(capsys, "state", "--write", "--state", str(never))[0] == 69 and not never.exists()
    assert run(capsys, "pending", "--state", str(home), "--private", str(EXAMPLE_PRIVATE)) == (69, [json.dumps(NO_PRIVATE)])
    assert {n: (folder / n).read_bytes() for n in before} == before


def test_the_same_actions_with_a_private_folder_answer_as_before(tmp_path, capsys, monkeypatch, made_up):
    # The same calls on a made-up install, its private folder named by --private, then by $YERK_PRIVATE alone (a room's own
    # environment): each answers from that folder's [sites], the keeper on, and writes its state as before.
    late = (datetime.now().astimezone() + timedelta(days=30)).isoformat(timespec="seconds")
    for case in ("--private", "$YERK_PRIVATE"):
        if case == "--private":
            monkeypatch.delenv("YERK_PRIVATE", raising=False)
            flags = made_up
        else:
            monkeypatch.setenv("YERK_PRIVATE", made_up[3])
            flags = ["--state", str(tmp_path / "state-by-env")]
        code, out = run(capsys, "ask", "--family", "heronboard", "--n", "3", "--by", late, "--caller", "made.up.batch", *flags)
        assert (code, len(out), json.loads(out[0]).get("answer"), json.loads(out[0]).get("granted")) == (0, 1, "go", 3), case
        code, out = run(capsys, "state", *flags)
        assert (code, json.loads(out[0]).get("off"), json.loads(out[0]).get("families", {}).get("heronboard", {}).get("kept")) == (0, False, True), case
        assert run(capsys, "pending", *flags) == (0, []), case
        code, out = run(capsys, "tell", "--url", "https://x.heronboard.example/a", "--what", "429", "--caller", "made.up.reader", *flags)
        assert (code, len(out), json.loads(out[0]).get("answer"), json.loads(out[0]).get("family")) == (0, 1, "paused", "heronboard"), case
        until = json.loads(out[0])["paused_until"]
        code, out = run(capsys, "pending", *flags)
        assert (code, len(out)) == (0, 1) and out[0].startswith(f"keeper: heronboard paused until {until}: made.up.reader met a 429 on x.heronboard"), case
        written = now_json(Path(flags[1]) / "sites")
        assert (written["off"], written["families"]["heronboard"]["paused_until"]) == (False, until), case


def test_two_keepers_on_one_folder_write_now_json_in_the_order_they_commit_so_an_older_snapshot_never_lands_last(tmp_path, monkeypatch):
    # Two writers are two processes, each with its own temp name for now.json (named by the pid): here two threads, each its own.
    monkeypatch.setattr(sites.os, "getpid", threading.get_ident)
    clock = Clock(on(10, 17))
    a, b = keeper(tmp_path, clock), keeper(tmp_path, clock)
    a.tell("429", "made.up.reader", family="heronboard")                       # a pause for A to lift
    taken, go_on = threading.Event(), threading.Event()

    def held(c: sqlite3.Connection) -> dict:                                   # A's snapshot taken, A held before its file is written
        out = sites.Keeper.snapshot(a, c)
        taken.set()
        assert go_on.wait(10), "A was never let go on"
        return out
    monkeypatch.setattr(a, "snapshot", held)
    ta = threading.Thread(target=a.lift, args=("heronboard", "owner", "a made-up reason"))
    ta.start()
    assert taken.wait(10), "A never took its snapshot"
    with closing(sqlite3.connect(tmp_path / "keeper.sqlite", timeout=0, isolation_level=None)) as probe:
        try:                                                                   # is the writer's lock A's while A is held?
            probe.execute("BEGIN IMMEDIATE")
            probe.execute("ROLLBACK")
            free = True
        except sqlite3.OperationalError:
            free = False
    tb = threading.Thread(target=b.tell, args=("429", "made.up.batch"), kwargs={"family": "heronboard"})
    tb.start()
    if free:                                                                   # nothing holds B back: B tells and writes first
        tb.join(10)
        assert not tb.is_alive(), "B never ended with the lock free"
    go_on.set()
    ta.join(10)
    tb.join(10)
    assert not ta.is_alive() and not tb.is_alive(), "a writer never ended"
    recorded = keeper(tmp_path, clock).state()["families"]["heronboard"]["paused_until"]   # from the database, nothing written
    assert recorded == "2031-03-13T17:00:00-05:00" == now_json(tmp_path)["families"]["heronboard"]["paused_until"]


def test_now_json_names_no_room_caller_words_of_an_ask_or_notice_whatever_the_calls(tmp_path):
    clock = Clock(on(10, 22))
    words = ["made-up-room-saltreed", "made.up.marrowlark", "made.up.brindlemoss", "made-up-room-thistlewren", "lanternfish",
             "quillfeather", "keeper:", "Grant:", "Lift it"]
    k = keeper(tmp_path, clock, conf={"room": "made-up-room-saltreed", "heronboard": {"per_night": 7}, "quillpost": {"large": 50}})
    k.ask(3, "23:30", "made.up.marrowlark", family="heronboard", why="a sweep of the quillfeather boards")
    k.ask(60, "23:30", "made.up.marrowlark", family="quillpost", why="a quillfeather sweep, large")
    k.inflight("made-up-room-thistlewren", "https://lanternfish.heron-apply.example/form/1")
    k.tell("429", "made.up.brindlemoss", url="https://lanternfish.heronboard.example/jobs/1", rung="F1")
    k.standing("made.up.marrowlark", "quillpost", 500, "04:15-07:25", "made-up-room-saltreed", "a quillfeather standing word")
    assert rows(tmp_path, "SELECT count(*) FROM notice") == [(2,)]
    text = (tmp_path / "now.json").read_text()
    assert json.loads(text)["families"]["heronboard"]["paused_until"] is not None
    assert [w for w in words if w in text] == []


def test_the_keepers_database_with_its_wal_and_shm_is_0600_from_its_first_moment_in_a_0700_folder(tmp_path, monkeypatch):
    mask, seen, inside = os.umask(0o022), [], {}
    real = sqlite3.connect

    def connect(path: Path, *a: object, **kw: object) -> sqlite3.Connection:   # the file's mode as SQLite has just opened it
        c = real(path, *a, **kw)
        seen.append(os.stat(path).st_mode & 0o777)
        return c
    try:
        monkeypatch.setattr(sites.sqlite3, "connect", connect)
        folder = tmp_path / "sites"
        k = keeper(folder, Clock(on(10, 17)))

        def snap(c: sqlite3.Connection) -> dict:                               # inside a write: the database and its -wal and -shm open
            inside.update({n: (folder / n).stat().st_mode & 0o777 for n in ("keeper.sqlite", "keeper.sqlite-wal", "keeper.sqlite-shm")})
            return sites.Keeper.snapshot(k, c)
        monkeypatch.setattr(k, "snapshot", snap)
        k.tell("429", "made.up.reader", family="heronboard")
        keeper(tmp_path / "read-only-first", Clock(on(10, 17))).state()
    finally:
        os.umask(mask)
    assert inside == {"keeper.sqlite": 0o600, "keeper.sqlite-wal": 0o600, "keeper.sqlite-shm": 0o600}
    assert seen == [0o600, 0o600] and (tmp_path / "read-only-first" / "keeper.sqlite").stat().st_mode & 0o777 == 0o600
    assert {d.stat().st_mode & 0o777 for d in (folder, tmp_path / "read-only-first")} == {0o700}
