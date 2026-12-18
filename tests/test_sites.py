"""The keeper for outside sites (yerk_ai/sites.py, `yerk sites`): its state, the pause, the lift, the ask, the large asks,
the yield and the command. Every family, host, room, caller and number here is made up; no request leaves the machine."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


from yerk_ai import sites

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
    bare = tmp_path / "bare"
    assert keeper(bare, clock, conf=None).tell("429", "made.up.reader", url="https://a.heronboard.example/")["answer"] == "kept"
    assert keeper(bare, clock, conf=None).ask(5, "21:00", "made.up.batch", family="heronboard")[0] == 0
    assert {f["paused_until"] for f in now_json(bare)["families"].values()} == {None} and now_json(bare)["off"] is True
