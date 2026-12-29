"""Checks that an open row nothing takes up holds no room for good. A row a stop or a crash left open is taken up at the next start by the code of its
channel, and a room with one reads busy until then: its nightly sweep passes it by and its erase is refused. A release rolled back to does not know a
newer one's channel, so such a row stood open for good. The cases: one of a made-up channel closed and said once, each channel the list holds left to its
own taker, the line that cannot go out, and the list held to the code: every channel a row is written under, read off the code's own calls. Rooms,
channels and ids are made up."""
import ast
import asyncio
import importlib
import logging
from pathlib import Path

import pytest
from test_restart_at_once import OTHER, OTHER_CH, ROOM, ROOM_CH, Box
from test_slash import run_discord

import yerk_ai
from yerk_ai import erase, ledger, retention, words as W
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.ledger import TAKERS
from yerk_ai.room import HARNESS

PACKAGE = Path(yerk_ai.__file__).parent
NOTHING = "since nothing in this release takes "
NOTE = "closed at a start: nothing in this release takes up channel {}"
ONE = f"{W.NOT_DONE} closed unanswered: 1 message left open in {ROOM}, {NOTHING}it up"


def starts(tmp_path, monkeypatch, *plays, machine=True):
    """Each of `plays` in a start of its own on one install of two rooms, the second its machine room."""
    box = Box(tmp_path, monkeypatch, ((ROOM, ROOM_CH), (OTHER, OTHER_CH)))

    async def go():
        for play in plays:
            async with box.up() as (y, dc):
                if machine:
                    y.room_confs[OTHER]["role"] = "machine"
                await play(y)
    asyncio.run(go())
    return [m.content for m in box.chans[OTHER_CH].sent], [m.content for m in box.chans[ROOM_CH].sent]


def busy(y, room=ROOM):
    """What holds the room: the sweep's own look, the command line's erase and the daemon's."""
    case = erase.Case(EXAMPLE_PRIVATE, y.state, room, {"channel": "discord:36"})
    refused = erase.hold(case, up=False) == W.ERASE_BUSY.format(room=room)
    assert refused == bool(y.ledger.inbound_open(room))
    return room in retention.in_flight(y.state, y.ledger, [room]), refused


def left(*rows):
    """A start that ends with each of `rows` (id, room, channel) open, as a stop or a crash leaves it."""
    async def play(y):
        for mid, room, channel in rows:
            assert y.ledger.inbound_add(mid, room, channel, HARNESS, 12)
    return play


BELL = left(("bell-7", ROOM, "bell"))


# at a start
def test_a_row_of_a_channel_nothing_takes_up_is_closed_and_said_once_and_its_room_is_no_longer_busy(tmp_path, monkeypatch, caplog):
    async def older(y):
        y.ledger.inbound_set("bell-7", state="running", attempts=1)
        assert busy(y) == (True, True)
        with caplog.at_level(logging.INFO, "yerk.daemon"):
            await y.untaken()
        row = y.ledger.inbound_get("bell-7")
        assert (row["state"], row["note"], row["attempts"]) == ("abandoned", NOTE.format("bell"), 1) and busy(y) == (False, False)
        assert [r.getMessage() for r in caplog.records if NOTHING in r.getMessage()] == [ONE]

    async def later(y):
        caplog.clear()
        await y.untaken()
        assert busy(y) == (False, False) and not [r for r in caplog.records if NOTHING in r.getMessage()]
    assert starts(tmp_path, monkeypatch, BELL, older, later) == ([ONE], [])


def test_several_are_one_line_that_says_how_many_and_in_which_rooms_and_no_word_of_them(tmp_path, monkeypatch):
    async def play(y):
        y.channels[ROOM].add_room(ROOM_CH, y.rooms[ROOM], 36)              # the room watches it, so message 5 has a taker
        await y.untaken()
        assert [y.ledger.inbound_get(x)["state"] for x in ("bell-7", "bell-8", "chime-1", "5")] == ["abandoned"] * 3 + ["received"]
        assert [y.ledger.inbound_get(x)["note"] for x in ("bell-8", "chime-1")] == [NOTE.format("bell:front"), NOTE.format("chime")]
    there = left(("bell-7", ROOM, "bell"), ("bell-8", ROOM, "bell:front"), ("chime-1", OTHER, "chime"), ("5", ROOM, "36"))
    assert starts(tmp_path, monkeypatch, there, play) == ([f"{W.NOT_DONE} closed unanswered: 3 messages left open in {ROOM} and {OTHER}, {NOTHING}them up"], [])


def test_a_message_left_open_in_a_channel_its_room_has_left_is_closed_with_the_others_and_said_once(tmp_path, monkeypatch):
    """A room moved to another channel with a message of the old one still open: no recovery reads that channel for it, so the room was busy for good, and the sweep
    and `yerk room erase` passed it by. One in a channel its room has, or watches, is its recovery's; so are a page's and a watched chat's their own takers'."""
    here, watched, old = str(ROOM_CH), "4402", "4401"
    kept = (("1", ROOM, here), ("2", ROOM, watched), ("p-1", ROOM, "page"), ("t-1", "texting", "imessage:alex"))
    gone = (("3", ROOM, old), ("4", OTHER, here), ("bell-7", ROOM, "bell"))              # 4: its channel is another room's by now

    async def older(y):
        assert {y.ledger.inbound_get(mid)["state"] for mid, *_ in gone} == {"received"}, "each room's recovery has run by now, and took none of them up"
        dc = y.channels[ROOM]
        dc.add_room(ROOM_CH, y.rooms[ROOM], int(watched))
        for mid, *_ in kept:                             # each open as a taker that has not come to it yet finds it
            y.ledger.inbound_set(mid, state="received", received=y.since - 60)
        assert busy(y, OTHER) == (True, True)
        await y.untaken()
        assert [y.ledger.inbound_get(mid)["state"] for mid, *_ in (*kept, *gone)] == ["received"] * 4 + ["abandoned"] * 3
        assert [y.ledger.inbound_get(mid)["note"] for mid, *_ in gone] == [NOTE.format(c) for c in (old, here, "bell")] and busy(y, OTHER) == (False, False)

    async def later(y):
        y.channels[ROOM].add_room(ROOM_CH, y.rooms[ROOM], int(watched))
        await y.untaken()
        assert busy(y, OTHER) == (False, False)
    line = f"{W.NOT_DONE} closed unanswered: 3 messages left open in {ROOM} and {OTHER}, {NOTHING}them up"
    assert starts(tmp_path, monkeypatch, left(*kept, *gone), older, later)[0] == [line]


@pytest.mark.parametrize("kind", [k for k, by in TAKERS.items() if by])
def test_a_row_of_each_channel_that_has_a_taker_is_left_to_it_as_it_was(tmp_path, monkeypatch, kind):
    async def play(y):
        await left((f"{kind}-1", ROOM, {"discord": str(ROOM_CH), "imessage": "imessage:alex"}.get(kind, kind)))(y)
        y.ledger.inbound_set(f"{kind}-1", received=y.since - 60)       # from before this start, whose own takers have looked: this step alone is asked
        before = y.ledger.inbound_get(f"{kind}-1")
        await y.untaken()
        assert y.ledger.inbound_get(f"{kind}-1") == before and before["state"] == "received"
    assert starts(tmp_path, monkeypatch, play) == ([], [])


def test_the_turn_that_says_a_transcripts_run_is_over_has_no_taker_and_is_closed_too_but_one_of_this_start(tmp_path, monkeypatch):
    """The one channel of the code's own that no start takes up: cut by a restart, its row stood open for good. One written since the start is in line."""
    assert [k for k, by in TAKERS.items() if not by] == ["transcripts"]

    async def play(y):
        await left(("transcripts-2", ROOM, "transcripts"))(y)
        await y.untaken()
        assert [y.ledger.inbound_get(f"transcripts-{n}")["state"] for n in (1, 2)] == ["abandoned", "received"]
        assert y.ledger.inbound_get("transcripts-1")["note"] == NOTE.format("transcripts")
    assert starts(tmp_path, monkeypatch, left(("transcripts-1", ROOM, "transcripts")), play) == ([ONE], [])


def test_a_line_that_cannot_go_out_leaves_the_row_open_and_the_next_start_says_it(tmp_path, monkeypatch):
    async def refused(y):
        y.channels[OTHER].client.chans[OTHER_CH].fail.extend([OSError("the line is down")] * 2)
        with pytest.raises(Exception, match="the line is down"):
            await y.untaken()
        assert y.ledger.inbound_get("bell-7")["state"] == "received"

    async def next_(y):
        await y.untaken()
        assert y.ledger.inbound_get("bell-7")["state"] == "abandoned"
    assert starts(tmp_path, monkeypatch, BELL, refused, next_) == ([ONE], [])


def test_a_stop_between_the_line_and_the_rows_says_it_once_and_the_next_start_closes_them(tmp_path, monkeypatch):
    async def cut(y):
        with monkeypatch.context() as m:
            m.setattr(y.ledger, "inbound_set", lambda *a, **k: 1 / 0)
            with pytest.raises(ZeroDivisionError):
                await y.untaken()
        assert y.ledger.inbound_get("bell-7")["state"] == "received"

    async def next_(y):
        await y.untaken()
        assert y.ledger.inbound_get("bell-7")["state"] == "abandoned"
    assert starts(tmp_path, monkeypatch, BELL, cut, next_) == ([ONE], [])


def test_an_install_with_no_machine_room_has_the_log_line_alone(tmp_path, monkeypatch, caplog):
    async def play(y):
        await y.untaken()
        assert y.ledger.inbound_get("bell-7")["state"] == "abandoned"
    assert starts(tmp_path, monkeypatch, BELL, play, machine=False) == ([], []) and ONE in caplog.text


def test_yerkds_start_has_the_step_ahead_of_every_taker_of_its_own(tmp_path, monkeypatch):
    d, dc = run_discord(tmp_path, monkeypatch, "owner = 7\n")
    steps = dc.after_recover
    assert steps.index(d.untaken) < min(steps.index(x) for x in (d.workers.reattach, d.jobs.reattach, d.workers.go_on_left))


# the list and the code
def kinds(arg, module):
    """The channels a call's `channel` argument can be, by the list's own words; one this cannot read is an error, never passed over."""
    if isinstance(arg, ast.IfExp):
        return kinds(arg.body, module) | kinds(arg.orelse, module)
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return {arg.value.partition(":")[0]}
    if isinstance(arg, ast.JoinedStr) and isinstance(arg.values[0], ast.Constant) and ":" in arg.values[0].value:
        return {arg.values[0].value.partition(":")[0]}
    if isinstance(arg, ast.Name) and isinstance(value := getattr(importlib.import_module(module), arg.id, None), str):
        return {value}
    if module == "yerk_ai.channels.discord" and isinstance(arg, ast.Call) and getattr(arg.func, "id", "") == "str":
        return {"discord"}                                   # a channel's id
    raise AssertionError(f"{module}:{arg.lineno}: a row's channel this test cannot read: {ast.unparse(arg)}")


def written():
    """Every channel the package writes an inbound row under: the third argument of each call of Ledger.inbound_add."""
    found = {}
    for f in sorted(PACKAGE.rglob("*.py")):
        text = f.read_text()
        assert "INTO inbound" not in text and ('_insert("inbound"' in text) == (f.name == "ledger.py"), f"{f}: a row written past inbound_add"
        nodes = [*ast.walk(ast.parse(text))] if ".inbound_add" in text else []
        calls = [n for n in nodes if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "inbound_add"]
        assert len(calls) == sum(getattr(n, "attr", "") == "inbound_add" for n in nodes), f"{f}: inbound_add handed on, its channel not to be read here"
        for call in calls:
            arg = next((k.value for k in call.keywords if k.arg == "channel"), None) or call.args[2]
            for kind in kinds(arg, ".".join(("yerk_ai", *f.relative_to(PACKAGE).with_suffix("").parts))):
                found.setdefault(kind, []).append(f"{f.relative_to(PACKAGE)}:{call.lineno}")
    return found


def test_every_channel_the_code_writes_a_row_under_is_on_the_list_and_the_list_holds_no_other():
    """A new channel that is not there would have its open rows closed at every start: say in ledger.TAKERS what takes them up, or "" for nothing."""
    assert len(where := written()) > 8 and {k: at for k, at in where.items() if k not in TAKERS} == {}
    assert set(TAKERS) - set(where) == set(), "on the list, and written nowhere"


def test_each_taker_on_the_list_is_a_function_of_the_code():
    homes = {"DiscordChannel": "yerk_ai.channels.discord", "Intake": "yerk_ai.texting.intake", "Workers": "yerk_ai.workers", "Jobs": "yerk_ai.jobs",
             "Yerkd": "yerk_ai.daemon", "Ledger": "yerk_ai.ledger"}
    for by in filter(None, TAKERS.values()):
        owner, _, name = by.partition(".")
        assert callable(getattr(getattr(importlib.import_module(homes[owner]), owner), name)), by
    assert ledger.SIDE_CHANNEL in TAKERS and ledger.ASIDE not in ledger.OPEN, "a side question's row is never open"
