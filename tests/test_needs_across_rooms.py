"""Checks the wall between a need's sides: the owner's rooms are one side, each room with people a side of its own. A filing
folds only into its own side's open need of the same ability; across the wall it rides the open one as a need of its own
(`riding`), never built by itself and live with it; every room is told its own words at the filing and at live, never
another side's, and nothing of a rider's goes into the brief of the need it rides. Every value here is a placeholder
(decision 22)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import threading
import time
from pathlib import Path

import pytest
from test_needs import ASK, FLYER, listed, need, ops, spoil
from test_needs_pipeline import pipe, row  # noqa: F401
from test_pictures import Rec

from yerk_ai import needs, words
from yerk_ai.config import REPO, head
from yerk_ai.room import Inbound

WHY = "quokka trellis marzipan"                                      # made-up words of the owner's why
KEYS = ["ok", "day", "n", "ability", "count", "folded", "again", "state", "down", "next"]   # the room's answer, written out


def add(y, name: str) -> Rec:
    """`name` made as test_remember's `daemon` makes a room (a name the example layer's rooms.toml lacks has people; one it
    holds keeps its conf), its lines kept, its message in flight m-1."""
    if name not in y.room_confs:
        y.room_confs[name] = {**y.room_confs["example-room"], "privacy": "family", "id": f"{name}-id"}
        y.daily.rooms[name] = (f"{name}-id", "room")
    y.add_room(name, rec := Rec()).inflight = [Inbound("m-1", "owner", "a placeholder message")]
    return rec


def said_in(y, room: str, mid: str, *ask: str) -> dict:
    """`room` files from another message than m-1."""
    y.rooms[room].inflight = [Inbound(mid, "owner", "another placeholder message")]
    return need(y, room, *ask)


def go_live(y, day: str, n: int = 1) -> None:
    """Need `n` live as the live test drives it: deploying, a proven deploy holding its merge, two ticks."""
    sha = head(REPO)
    asyncio.run(y.pipeline.set(row(y, day, n), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": sha,
                                                "deploy_at": time.time() - 30, "unit": "yerk-deploy-0b0b0b"}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=sha, outcome="proven")
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())


def test_t1_a_persons_room_after_an_owners_room_rides_its_need_hears_its_own_words_and_goes_live_with_it(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
    f = need(y, "her-room", *FLYER)
    assert (f["n"], f["ability"], f["count"], f["folded"], f["state"]) == (2, FLYER[2], 1, False, "filed")
    assert list(f) == KEYS and f["next"] == words.FILED_NEXT.format(clause=words.NEED_CLAUSE)
    r2 = row(y, day, 2)
    assert (r2["state"], r2["rides"], r2["asks"][0]["owner"]) == ("riding", {"day": day, "n": 1}, False)
    assert len(y.workers.launcher.calls) == 1 and row(y, day)["asks"][0]["owner"] is True
    assert rec.lines[-1] == words.NEED_RIDES.format(n=2, room="her-room", ability=FLYER[2], m=1)
    go_live(y, day)
    assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]
    assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]
    assert (row(y, day)["state"], row(y, day, 2)["state"]) == ("live", "live")
    assert words.NEED_LIVE_RIDER.format(n=2, m=1, ability=FLYER[2]) in rec.lines


def test_t2_an_owners_room_after_a_persons_room_rides_it_and_neither_reaches_the_other_nor_the_brief(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "her-room", *FLYER)["day"]
    o = need(y, "example-room", *ASK)
    assert (o["n"], o["ability"], o["count"], o["folded"]) == (2, ASK[2], 1, False) and row(y, day, 2)["state"] == "riding"
    f = said_in(y, "her-room", "m-2", FLYER[0], FLYER[1], "see the pictures in posts")
    assert (f["n"], f["count"], f["folded"], f["ability"]) == (1, 2, True, FLYER[2])
    one = row(y, day)
    for text in (needs.brief(one, REPO), needs.read_brief(one, REPO, "")):
        assert "example-room" not in text and ASK[0] not in text and FLYER[0] in text


def test_t3_two_rooms_with_people_each_on_its_own_side_and_each_hears_its_own_words_at_live(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    his = add(y, "his-room")
    day = need(y, "her-room", *FLYER)["day"]
    h = need(y, "his-room", *ASK)
    assert (h["n"], h["ability"], h["count"], h["folded"], h["state"]) == (2, ASK[2], 1, False, "filed")
    assert row(y, day, 2)["state"] == "riding" and FLYER[2] not in json.dumps(h)
    go_live(y, day)
    assert his.lines == [words.NEED_LIVE_ROOM.format(n=2, ability=ASK[2])]
    assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=FLYER[2])]


def test_t4_a_rider_starts_no_builder_held_or_not_and_its_build_by_hand_is_refused(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    assert row(y, day, 2)["state"] == "riding"
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert len(y.workers.launcher.calls) == 1                         # one builder for the pair
    asyncio.run(y.pipeline.stop(row(y, day), "held", "a reason"))
    asyncio.run(y.pipeline.next())
    assert len(y.workers.launcher.calls) == 1 and row(y, day, 2)["state"] == "riding"
    assert asyncio.run(y.need_build({"day": day, "n": 2})) == {
        "ok": False, "error": words.NEED_BUSY.format(n=2, state=f"riding need 1 of {day}")}
    assert len(y.workers.launcher.calls) == 1


def test_t5_a_retried_call_is_answered_as_its_rider_and_writes_and_says_nothing(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    store, lines = (y.state / needs.STORE).read_bytes(), list(rec.lines)
    f = need(y, "her-room", *FLYER)                                   # the same call again, m-1
    assert (f["again"], f["n"], f["ability"], f["count"], f["state"]) == (True, 2, FLYER[2], 1, "filed")
    assert (y.state / needs.STORE).read_bytes() == store and rec.lines == lines and row(y, day)["asks"][0]["room"] == "example-room"


def test_t6_yerk_needs_list_and_the_days_page_show_the_rider_and_a_filing_without_mine_is_refused(tmp_path, capsys):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    assert listed(tmp_path, capsys) == [f"{day} 1 filed: {ASK[2]} (asked 1 time)",
                                        f"{day} 2 riding need 1 of {day}: {FLYER[2]} (asked 1 time)"]
    page = (y.memory.root / needs.FOLDER / f"{day}.md").read_text()
    assert f"\n## 2. need: {FLYER[2]}\n\nSTATE: riding need 1 of {day}, asked 1 time\n" in page
    assert words.NEED_FILED.format(n=2, room="her-room", ability=FLYER[2], day=day) not in rec.lines
    with pytest.raises(TypeError):
        needs.file(y.memory, y.state, "her-room", "m-5", *FLYER)


def test_t7_a_rider_of_a_held_need_hears_filed_and_never_its_why(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    asyncio.run(y.pipeline.stop(row(y, day), "held", "the cold read was unsure: " + ASK[0]))
    f = said_in(y, "her-room", "m-2", *FLYER)
    assert (f["n"], f["state"], f["down"]) == (2, "filed", False) and ASK[0] not in json.dumps(f)


def test_t8_a_stop_between_a_needs_live_and_its_riders_is_settled_by_the_next_tick_once(pipe, tmp_path, capsys):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    needs.update(y.memory, y.state, day, 1, {"state": "live", "pr": 7, "live_at": time.time(), "worker": ""})   # live's first step
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "live" and rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]
    assert f"{day} 2 live, PR 7: {FLYER[2]} (asked 1 time)" in listed(tmp_path, capsys)


def test_t9_a_rider_whose_need_left_the_store_is_held_and_builds_by_hand_from_its_own_filing(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    y.channels["her-room"] = her = Rec()
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    f = y.state / needs.STORE
    f.write_text(json.dumps([x for x in json.loads(f.read_text()) if x["n"] != 1]))     # taken out by hand
    asyncio.run(y.pipeline.tick())
    assert (row(y, day, 2)["state"], row(y, day, 2)["why"]) == ("held", words.NEED_RIDE_GONE_WHY)
    assert rec.lines[-1] == words.NEED_RIDE_GONE.format(n=2, m=1, day=day) and her.lines == []
    out = asyncio.run(y.need_build({"day": day, "n": 2}))
    assert out["ok"] and len(y.workers.launcher.calls) == 1 and row(y, day, 2)["state"] == "building"
    text = (Path(out["staging"]) / "BRIEF.md").read_text()
    assert needs.filed(row(y, day, 2)["asks"][0]) in text and "example-room" not in text and ASK[0] not in text


def test_t10_a_closed_need_is_never_ridden_a_filing_after_it_is_a_need_of_its_own(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.pipeline.set(row(y, day), {"state": "merged", "pr": 7, "merged_at": time.time() - 60}))
    f = need(y, "her-room", *FLYER)
    assert (f["n"], f["folded"]) == (2, False) and "rides" not in row(y, day, 2)
    assert row(y, day, 2)["state"] in ("building", "queued")


def test_t11_a_third_room_folds_into_its_sides_rider_and_a_rider_is_never_ridden(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    add(y, "example-quiet")
    add(y, "his-room")
    day = need(y, "her-room", *FLYER)["day"]
    assert need(y, "example-room", *ASK)["n"] == 2 and row(y, day, 2)["state"] == "riding"
    q = need(y, "example-quiet", "what is in this other picture", "web_fetch again", "see a picture in a post")
    assert (q["n"], q["count"], q["folded"], q["ability"]) == (2, 2, True, "see a picture in a post")
    needs.update(y.memory, y.state, day, 1, {"state": "merged", "merged_at": time.time() - 60})
    h = need(y, "his-room", *FLYER)
    assert (h["n"], h["folded"], row(y, day, 3)["state"]) == (3, False, "filed") and "rides" not in row(y, day, 3)


def test_t12_two_owners_rooms_fold_as_before_and_each_hears_its_own_words(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    quiet = add(y, "example-quiet")
    day = need(y, "example-room", *ASK)["day"]
    q = need(y, "example-quiet", *FLYER)
    assert (q["n"], q["count"], q["folded"], q["ability"]) == (1, 2, True, FLYER[2])
    go_live(y, day)
    assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]
    assert quiet.lines == [words.NEED_LIVE_ROOM.format(n=1, ability=FLYER[2])]


def test_t13_a_machine_room_that_is_not_the_owners_hears_no_need_line_and_starts_no_need_worker(tmp_path, caplog):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "example-room", *ASK)["day"]
    r = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 1}}))
    assert r["room"] == "ops-room" and len(rec.lines) == 1               # started while the machine room was the owner's
    y.room_confs["ops-room"]["privacy"] = "family"                       # a room with people now, before the builder's end
    (Path(r["staging"]) / "REPORT.md").write_text(f"PR 123: it reads a picture in a post\nbranch need-{day}-1 at abc1234\n")
    (Path(r["staging"]) / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert row(y, day)["state"] == "pr" and len(rec.lines) == 1          # its end posts nothing there
    assert y.ledger.worker_get(r["id"])["relay_note"] == words.LINE_NOT_POSTED.format(what="need build", why=words.NEED_LINE_OWNERS)
    lease = need(y, "example-room", "read the scanned lease", "Read on the PDF: no text layer", "read a scanned PDF")
    asyncio.run(y.pipeline.stop(row(y, day, lease["n"]), "held", "a reason"))
    assert len(rec.lines) == 1                                           # the filing and the stop: the log has them
    for line in (words.NEED_FILED.format(n=lease["n"], room="example-room", ability="read a scanned PDF", day=day),
                 words.NEED_HELD.format(n=lease["n"], ability="read a scanned PDF", why="a reason")):
        assert f"jobs: not said in ops-room, a room that is not the owner's: {line}" in caplog.text
    assert asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": lease["n"]}}))["room"] == "example-room"


def test_t14_a_store_that_cannot_be_read_names_no_path_to_a_room_with_people(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    need(y, "example-room", *ASK)
    spoil(y, "not json")
    r = need(y, "her-room", *FLYER)
    assert list(r) == ["ok", "error"] and r["ok"] is False and str(y.state) not in r["error"]
    assert r["error"].startswith(f"needs: {needs.STORE} cannot be read (")
    assert need(y, "example-room", *FLYER)["error"].startswith(f"needs: {y.state / needs.STORE} cannot be read (")


def test_t15_a_store_from_before_reads_each_filing_as_an_owners_rooms(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = "2026-12-01"
    old = {"room": "her-room", "at": f"{day} 09:00", "mid": "m-0", "asked": ASK[0], "tried": ASK[1], "needed": ASK[2], "shadow": ""}
    (y.state / needs.STORE).write_text(json.dumps([{"day": day, "n": 1, "ability": ASK[2], "state": "filed", "asks": [old]}]))
    f = need(y, "her-room", *FLYER)
    assert (f["n"], f["folded"], f["ability"]) == (2, False, FLYER[2]) and row(y, f["day"], 2)["rides"] == {"day": day, "n": 1}
    o = need(y, "example-room", "what is in this other picture", "web_fetch again", "see a picture in a post")
    assert (o["day"], o["n"], o["count"], o["ability"]) == (day, 1, 2, "see a picture in a post")
    go_live(y, day)
    assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM_BARE.format(n=1), words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]
    assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability="see a picture in a post")]


def test_r4_a_room_with_people_folding_into_its_need_the_owner_turned_down_never_hears_the_owners_why(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "her-room", *FLYER)["day"]
    assert asyncio.run(y.need_down(day, 1, WHY, "m:m-9"))["ok"] and row(y, day)["why"] == WHY
    f = said_in(y, "her-room", "m-2", *FLYER)
    assert (f["n"], f["count"], f["folded"], f["down"]) == (1, 2, True, True)          # counted, as before
    assert not any(w in json.dumps(f) for w in WHY.split()) and f["state"] == words.NEED_DOWN_TOLD
    assert f["next"] == words.FILED_NEXT.format(clause=words.NEED_DOWN_CLAUSE)


def test_r2_a_rider_of_a_need_the_owner_turned_down_is_told_so_waits_and_goes_live_with_it_once_taken_back(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    assert asyncio.run(y.need_down(day, 1, WHY, "m:m-9"))["ok"]
    f = need(y, "her-room", *FLYER)                                   # a new rider
    assert (f["n"], f["down"]) == (2, True) and f["state"] == words.NEED_DOWN_TOLD and not any(w in json.dumps(f) for w in WHY.split())
    g = said_in(y, "her-room", "m-2", *FLYER)                         # a fold into its rider
    assert (g["n"], g["count"], g["down"], g["state"]) == (2, 2, True, words.NEED_DOWN_TOLD)
    assert g["next"] == words.FILED_NEXT.format(clause=words.NEED_DOWN_CLAUSE)
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "riding" and rooms["her-room"].lines == []        # waited on
    assert asyncio.run(y.need_back(day, 1, "m:m-9"))["ok"]
    h = said_in(y, "her-room", "m-2", *FLYER)                         # a retry, read as the need it rides stands now
    assert (h["again"], h["down"], h["state"]) == (True, False, "filed")
    assert h["next"] == words.FILED_NEXT.format(clause=words.NEED_CLAUSE)
    go_live(y, day)
    assert row(y, day, 2)["state"] == "live" and rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]


def test_f4_a_rider_the_owner_turned_down_and_took_back_rides_again_and_is_never_built_by_itself(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    assert asyncio.run(y.need_down(day, 2, WHY, "m:m-9"))["ok"] and row(y, day, 2)["state"] == needs.DOWN
    assert asyncio.run(y.need_back(day, 2, "m:m-9"))["ok"]                     # taken back while need 1 builds
    two = row(y, day, 2)
    assert (two["state"], two["rides"], two.get("worker"), two.get("workers")) == ("riding", {"day": day, "n": 1}, "", None)
    assert rec.lines[-1] == words.NEED_BACK.format(n=2, ability=FLYER[2], then=words.NEED_BACK_RIDES.format(m=1))
    go_live(y, day)
    asyncio.run(y.pipeline.tick())
    two = row(y, day, 2)
    assert (two["state"], two["pr"], two.get("worker"), two.get("workers")) == ("live", 7, "", None) and row(y, day)["state"] == "live"
    assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]


def test_f1_a_rider_taken_back_after_its_need_went_live_is_live_with_it_at_the_next_tick_and_its_room_told_once(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    assert asyncio.run(y.need_down(day, 2, WHY, "m:m-9"))["ok"]
    go_live(y, day)                                                            # need 1 live while its rider is turned down
    assert (row(y, day)["state"], row(y, day, 2)["state"], rooms["her-room"].lines) == ("live", needs.DOWN, [])
    assert asyncio.run(y.need_back(day, 2, "m:m-9"))["ok"] and row(y, day, 2)["state"] == "riding"
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    two = row(y, day, 2)
    assert (two["state"], two["pr"], two.get("workers"), len(y.workers.launcher.calls)) == ("live", 7, None, 1)
    assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]
    assert rec.lines.count(words.NEED_LIVE_RIDER.format(n=2, m=1, ability=FLYER[2])) == 1


def test_f1_a_rider_taken_back_once_the_need_it_rides_left_the_store_is_a_need_of_its_own_filed_as_a_new_one_is(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    assert asyncio.run(y.need_down(day, 2, WHY, "m:m-9"))["ok"]
    f = y.state / needs.STORE
    f.write_text(json.dumps([x for x in json.loads(f.read_text()) if x["n"] != 1]))     # taken out by hand: it can never go live
    assert asyncio.run(y.need_back(day, 2, "m:m-9"))["ok"] and row(y, day, 2)["state"] == "filed"
    assert rec.lines[-1] == words.NEED_BACK.format(n=2, ability=FLYER[2], then=words.NEED_BACK_THEN[1].format(day=day, n=2))
    out = asyncio.run(y.need_build({"day": day, "n": 2}))
    assert out["ok"] and row(y, day, 2)["state"] == "building" and len(y.workers.launcher.calls) == 1


def test_f3_two_settles_of_one_rider_at_once_tell_its_room_once(pipe, monkeypatch):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    asyncio.run(y.pipeline.set(row(y, day), {"state": "live", "live_at": time.time(), "pr": 7}))   # need 1 live, its rider not yet
    real, both = needs.update, threading.Barrier(2, timeout=5)

    def update(*a, **k):
        if int(a[3]) == 2:                                                     # the rider's settle: held until both settles read it
            with contextlib.suppress(threading.BrokenBarrierError):
                both.wait()
        return real(*a, **k)

    async def twice() -> None:
        await asyncio.gather(y.pipeline.riders(), y.pipeline.riders())

    monkeypatch.setattr(needs, "update", update)
    asyncio.run(twice())
    assert row(y, day, 2)["state"] == "live" and rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]
    assert rec.lines.count(words.NEED_LIVE_RIDER.format(n=2, m=1, ability=FLYER[2])) == 1


def test_f5_a_rider_turned_down_while_its_need_builds_and_built_by_hand_rides_it_again_and_starts_no_builder(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    one = row(y, day)
    assert one["state"] == "building" and len(y.workers.launcher.calls) == 1                   # need 1 builds
    assert asyncio.run(y.need_down(day, 2, WHY, "m:m-9"))["ok"] and row(y, day, 2)["state"] == needs.DOWN
    out = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 2}}))            # `yerk needs build DAY 2`
    two = row(y, day, 2)
    assert (two["state"], two["rides"], two.get("worker"), two.get("workers")) == ("riding", {"day": day, "n": 1}, "", None)
    assert list(y.workers.live) == [one["worker"]] and row(y, day)["worker"] == one["worker"]  # one builder in all, waiting or not
    line = words.NEED_BACK.format(n=2, ability=FLYER[2], then=words.NEED_BACK_RIDES.format(m=1))
    assert rec.lines[-1] == line
    assert out == {"ok": False, "error": words.NEED_BUSY.format(n=2, state=f"riding need 1 of {day}"), "line": line, "day": day, "n": 2}


def test_f5_a_rider_turned_down_and_built_by_hand_once_its_need_left_the_store_starts_its_own_builder_as_before(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    assert asyncio.run(y.need_down(day, 2, WHY, "m:m-9"))["ok"] and list(y.workers.live) == [one := row(y, day)["worker"]]
    f = y.state / needs.STORE
    f.write_text(json.dumps([x for x in json.loads(f.read_text()) if x["n"] != 1]))     # taken out by hand: it can never go live
    out = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 2}}))
    two = row(y, day, 2)
    assert out["ok"] and (two["state"], two["worker"]) == ("building", out["id"]) and list(y.workers.live) == [one, out["id"]]
