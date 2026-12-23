"""Checks location.py, which tells an owner room where you are: the place part on an owner room's message only, a named place,
none of them, or not known with the newest fix's age, never left out; the doctor's line for a phone that stopped sending; and
the day's places as one day-log line that a re-run replaces where it stands. The fixture is a made-up day in the watcher's
own shape: a fix every 20 minutes, two drives, a lunch off the office lot, a line that is no fix and one with no point."""
import json
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from yerk_ai import cli, context, doctor, hooks, location, memindex, memory, words
from yerk_ai.config import EXAMPLE_PRIVATE, budgets, rooms
from yerk_ai.daemon import Yerkd

FIXES = Path(__file__).parent / "fixtures" / "location.jsonl"
PLACES = Path(__file__).parent / "fixtures" / "places.json"
TZ = ZoneInfo("America/Toronto")
LAST = datetime(2026, 10, 23, 4, 30, tzinfo=timezone.utc)          # the fixture's newest fix: home, 00:30 in Toronto
DAY = ("the owner's places from the phone, first and last fix at each: 00:05 to 07:45 home (Example Town); "
       "08:40 to 12:00 the office (Example City); 12:45 to 17:05 the office (Example City); 17:40 to 23:40 home (Example Town)")
OWNER, FAMILY = {"privacy": "owner"}, {"privacy": "family", "people": [31]}


def loc(fixes=FIXES, **conf):
    return location.settings({"file": str(fixes), "places": str(PLACES), **conf}, Path("/nowhere"))


def upto(tmp_path, stamp):
    """The fixture cut after the fix at `stamp`, so that fix is the newest."""
    rows = FIXES.read_text().splitlines()
    path = tmp_path / "fixes.jsonl"
    path.write_text("\n".join(rows[:next(i for i, x in enumerate(rows) if stamp in x) + 1]) + "\n")
    return path


def test_an_owner_rooms_part_is_the_newest_fixs_place_how_long_ago_and_still(tmp_path):
    assert location.part(loc(), OWNER, LAST + timedelta(minutes=7)) == "[place] near home (Example Town), 7 min ago, stationary"
    assert location.part(loc(), {}, LAST + timedelta(seconds=20)) == "[place] near home (Example Town), just now, stationary"
    arrived = loc(upto(tmp_path, "2026-10-22T21:40:00Z"))          # the drive's fix before it is 18 km off: moving
    assert location.part(arrived, OWNER, datetime(2026, 10, 22, 21, 47, tzinfo=timezone.utc)) == \
        "[place] near home (Example Town), 7 min ago, moving"


def test_no_part_in_a_person_room_without_the_table_or_while_the_table_names_no_place(tmp_path):
    assert location.part(loc(), FAMILY, LAST + timedelta(minutes=7)) == ""
    assert location.part(loc(), FAMILY, LAST + timedelta(days=9)) == ""             # nor that it is not known: no word of it
    assert location.settings(None, tmp_path) is None and location.settings({"places": str(PLACES)}, tmp_path) is None
    assert location.part(None, OWNER, LAST) == ""
    nowhere = location.settings({"file": str(FIXES)}, tmp_path)       # no places table: nothing to be at, so nothing said
    assert location.part(nowhere, OWNER, LAST + timedelta(minutes=7)) == location.part(nowhere, OWNER, LAST + timedelta(days=9)) == ""
    with pytest.raises(SystemExit, match="not a duration"):
        loc(stale_after="soon")


def test_past_stale_after_the_part_says_the_place_is_not_known_and_how_old_the_newest_fix_is(tmp_path):
    """A phone that stopped sending: the line stays and says so. Left out, a room could not tell it from a phone outside
    every named place, and the only way to learn which was to read the fixes file itself."""
    assert location.part(loc(), OWNER, LAST + timedelta(hours=3)).startswith("[place] near home")   # stale_after: 3h unset
    assert location.part(loc(), OWNER, LAST + timedelta(hours=3, minutes=1)) == "[place] not known: the phone's last fix was 3 h 1 min ago"
    assert location.part(loc(), OWNER, LAST + timedelta(days=9)) == "[place] not known: the phone's last fix was 9 days ago"
    assert location.part(loc(stale_after="20m"), OWNER, LAST + timedelta(minutes=21)) == "[place] not known: the phone's last fix was 21 min ago"
    assert location.part(loc(stale_after="1h30m"), OWNER, LAST + timedelta(minutes=89)).startswith("[place] near home")
    road = loc(upto(tmp_path, "2026-10-22T21:25:00Z"))                # an old fix on the road reads as any old fix does
    assert location.part(road, OWNER, datetime(2026, 10, 31, 21, 25, tzinfo=timezone.utc)) == "[place] not known: the phone's last fix was 9 days ago"
    for none in (tmp_path / "none.jsonl", tmp_path / "empty.jsonl"):  # no file yet, and one with no fix in it
        (tmp_path / "empty.jsonl").write_text("not a fix\n")
        assert location.part(loc(fixes=none), OWNER, LAST) == "[place] not known: the phone has sent no fix"


def test_a_fresh_fix_outside_every_named_place_is_said_as_that_and_never_as_a_coordinate(tmp_path):
    road = loc(upto(tmp_path, "2026-10-22T21:25:00Z"))                # the newest fix is on the drive home
    said = location.part(road, OWNER, datetime(2026, 10, 22, 21, 30, tzinfo=timezone.utc))
    assert said == "[place] at no named place, 5 min ago, moving" and not re.search(r"\d+\.\d", said)
    lunch = loc(upto(tmp_path, "2026-10-22T16:30:00Z"))               # off the office lot, a second fix at the same spot
    assert location.part(lunch, OWNER, datetime(2026, 10, 22, 16, 31, tzinfo=timezone.utc)) == "[place] at no named place, 1 min ago, stationary"


def test_the_tail_read_gives_the_newest_fixes_whole_and_the_places_table_drops_a_todo_row():
    every = location.fixes(FIXES)
    assert len(every) == 74 and every[-1].at == LAST                 # 76 lines: one is no fix, one has no point
    tail = location.fixes(FIXES, 400)
    assert 0 < len(tail) < 4 and tail == every[-len(tail):]
    assert [label for label, *_ in location.places(PLACES)] == ["home (Example Town)", "the office (Example City)"]


def test_a_tail_that_holds_no_fix_is_read_further_back_before_the_phone_is_said_to_have_sent_none(tmp_path):
    """A row with a time and no point is in the watcher's own shape, a miss. A file whose last TAIL bytes are all misses
    still has a newest fix: the part gives its place or its age and the doctor names its day, never `sent no fix`; a file
    of misses alone is read whole once and has none."""
    at = datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc)
    misses = [json.dumps({"ts_iso": f"{at + timedelta(seconds=i):%Y-%m-%dT%H:%M:%SZ}", "lat": None, "lon": None}) for i in range(1, 1201)]
    path, only = tmp_path / "phone-fixes.jsonl", tmp_path / "misses.jsonl"
    path.write_text("\n".join([json.dumps({"ts_iso": "2026-10-22T12:00:00Z", "lat": 43.8001, "lon": -40.3001, "speed_mps": None}), *misses]) + "\n")
    only.write_text("\n".join(misses) + "\n")
    assert path.stat().st_size > 4 * location.TAIL and location.fixes(path, location.TAIL) == location.fixes(path, 2 * location.TAIL) == []
    assert [f.at for f in location.newest(loc(path))] == [at] and location.newest(loc(only)) == []
    assert location.part(loc(path), OWNER, at + timedelta(minutes=25)) == "[place] near home (Example Town), 25 min ago, stationary"
    assert location.part(loc(path), OWNER, at + timedelta(days=9)) == "[place] not known: the phone's last fix was 9 days ago"
    assert location.stopped(loc(path), at + timedelta(days=9)).startswith("location: no fix from the phone since Oct 22, ")
    assert location.part(loc(only), OWNER, at) == "[place] not known: the phone has sent no fix"
    assert location.stopped(loc(only), at).startswith("location: no fix from the phone in misses.jsonl, ")


def hook(room, sender, rs, after=timedelta(minutes=7)):
    out = hooks.user_prompt_submit({"session_id": "sid-1", "prompt": "hi"}, Path("/nowhere"), rs, lambda r, p: (sender, None),
                                   budgets(), now=LAST + after, room=room,
                                   place=lambda r, now: location.part(loc(), rs[r], now))
    return out["hookSpecificOutput"]["additionalContext"]


def test_the_hook_puts_the_place_after_the_metadata_in_an_owner_room_only(tmp_path, monkeypatch):
    monkeypatch.setattr(hooks, "record", lambda *a, **k: None)
    rs = {**rooms(EXAMPLE_PRIVATE), "family-room": FAMILY}
    lines = hook("example-room", "owner", rs).splitlines()
    assert lines[0].startswith("[clock] ") and lines[1].startswith("[message] ")
    assert lines[2] == "[place] near home (Example Town), 7 min ago, stationary" and len(lines) == 3
    assert "[place]" not in hook("family-room", "owner", rs)                     # a person's room
    assert "[place]" not in hook("example-room", "person", rs)                   # a person's message in an owner room
    assert context.hook_parts("UserPromptSubmit", "\n".join(lines))["place"] == context.chars(lines[2])


def test_the_hook_tells_an_owner_room_the_place_is_not_known_and_tells_no_other(tmp_path, monkeypatch):
    """Days after the newest fix every message of the owner's still carries the line, and it is counted as the place part."""
    monkeypatch.setattr(hooks, "record", lambda *a, **k: None)
    rs, later = {**rooms(EXAMPLE_PRIVATE), "family-room": FAMILY}, timedelta(days=9)
    lines = hook("example-room", "owner", rs, later).splitlines()
    assert lines[2] == "[place] not known: the phone's last fix was 9 days ago" and len(lines) == 3
    assert context.hook_parts("UserPromptSubmit", "\n".join(lines))["place"] == context.chars(lines[2])
    assert "[place]" not in hook("family-room", "owner", rs, later) and "[place]" not in hook("example-room", "person", rs, later)
    for said in (lines[2], words.PLACE_NO_FIX, words.PLACE_UNNAMED.format(ago=words.ago(86400), state="stationary")):
        assert context.chars(said) <= budgets()["per_message"]["parts"]["place"]


def test_the_place_part_has_its_budget_and_the_cap_rose_by_it():
    pm = budgets()["per_message"]
    part = context.per_message("example-room", OWNER, "owner", LAST, None, budgets(), location.part(loc(), OWNER, LAST))[2]
    assert part.name == "place" and part.budget == pm["parts"]["place"] == 150 and not part.over
    assert sum(pm["parts"].values()) + sum(pm["on_hit"].values()) == pm["cap"]


def install(tmp_path, table=""):
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "yerkd.toml").write_text('[memory]\ntimezone = "America/Toronto"\n' + table)
    (tmp_path / "state").mkdir(exist_ok=True)
    return private


TABLE = f'\n[location]\nfile = "{FIXES}"\nplaces = "{PLACES}"\nstale_after = "3h"\n'


def test_the_daemon_gives_its_owner_rooms_the_part_and_nothing_without_the_table(tmp_path):
    y = Yerkd(install(tmp_path, TABLE), tmp_path / "state")
    assert y.place_for("example-room", LAST + timedelta(minutes=7)).startswith("[place] near home (Example Town)")
    assert y.place_for("no-such-room", LAST) == ""
    bare = Yerkd(install(tmp_path / "bare"), tmp_path / "bare" / "state")
    assert bare.location is None and bare.place_for("example-room", LAST) == ""


def test_the_doctor_says_a_phone_that_stopped_sending_in_a_line_that_reads_the_same_each_day(tmp_path):
    """Two days with no fix is a feed that stopped, never a phone asleep: the daily run names the last fix's day and the
    file's name, the same words each morning, and gives the way out of each cause without a guess at which (what writes the
    file broke, or is off on purpose: an order to start it would be wrong for the second); no line while fixes come, and
    none with no [location] table."""
    fixes = tmp_path / "phone-fixes.jsonl"
    fixes.write_text(json.dumps({"ts_iso": "2026-10-22T12:00:00Z", "lat": 43.8001, "lon": -40.3001, "speed_mps": None}) + "\n")
    at, feed = datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc), loc(fixes)
    line = ("location: no fix from the phone since Oct 22, so no room knows where you are; mend what writes phone-fixes.jsonl "
            "if it broke, or take [location] out of yerkd.toml if it is off on purpose")
    none = ("location: no fix from the phone in none.jsonl, so no room knows where you are; mend what writes it if it broke, "
            "or take [location] out of yerkd.toml if it is off on purpose")
    assert location.stopped(feed, at + timedelta(days=2)) == "" and location.stopped(feed, at + timedelta(hours=9)) == ""
    assert location.stopped(feed, at + timedelta(days=2, minutes=1)) == location.stopped(feed, at + timedelta(days=9)) == line
    assert location.stopped(loc(tmp_path / "none.jsonl"), at) == none and not re.search(r"\bstart", line + none)

    private = install(tmp_path, TABLE.replace(str(FIXES), str(fixes)))

    def said(after, folder=private):
        found = doctor.run(folder, tmp_path / "state", dry=True, now=(at + after).timestamp())
        return [x for x in found if x[2:].startswith("location")]
    assert said(timedelta(days=1)) == [] and said(timedelta(days=3)) == said(timedelta(days=9)) == [f"{words.WORKING} {line}"]
    assert said(timedelta(days=9), install(tmp_path / "bare")) == []


def day_log(tmp_path):
    return tmp_path / "private" / "memory" / "daily" / "2026-10-22.md"


def run(tmp_path, capsys, *extra):
    rc = cli.main(["location", "day", "2026-10-22", "--private", str(tmp_path / "private"), "--state", str(tmp_path / "state"), *extra])
    return rc, capsys.readouterr()


def test_the_day_line_is_one_private_line_of_places_and_a_rerun_replaces_it_where_it_stands(tmp_path, capsys):
    install(tmp_path, TABLE)
    log = memory.DailyLog(day_log(tmp_path).parent, TZ)
    log.capture("example-room", "m1", "owner", "morning", when=datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc))
    log.capture("example-room", "m2", "owner", "noon", when=datetime(2026, 10, 22, 16, 0, tzinfo=timezone.utc))
    rc, out = run(tmp_path, capsys)
    rows = day_log(tmp_path).read_text().splitlines()
    assert rc == 0 and out.out.strip() == rows[-1] and len(rows) == 5
    ln = memory.parse_line(rows[-1])
    assert ln and (ln.time, ln.offset, ln.label, ln.role, ln.body, ln.cls, ln.mid) == (
        "23:40:00", "-04:00", "location", "place", DAY, "private", "location-2026-10-22")
    assert memindex.LINE.match(rows[-1]) and not re.search(r"\d+\.\d{3}", rows[-1])                 # never a coordinate
    text = day_log(tmp_path).read_text()
    family = memory.Reader("family-room", "family-room", owner=False)
    assert memory.allowed_text(memory.Reader("example-room", "example-room", owner=True), day_log(tmp_path), text) == text
    assert DAY not in (memory.allowed_text(family, day_log(tmp_path), text, whole=True) or "")         # no person's room reads it

    log.capture("example-room", "m3", "owner", "evening", when=datetime(2026, 10, 23, 1, 0, tzinfo=timezone.utc))
    before = day_log(tmp_path).read_text()
    assert run(tmp_path, capsys)[0] == 0 and day_log(tmp_path).read_text() == before                 # the same day: idempotent
    later = tmp_path / "later.jsonl"                    # one more fix at home, 23:55: the line moves to it, in place
    later.write_text(FIXES.read_text() + json.dumps({"lat": 43.8001, "lon": -40.3001, "speed_mps": None, "ts_iso": "2026-10-23T03:55:00Z"}) + "\n")
    (tmp_path / "private" / "yerkd.toml").write_text('[memory]\ntimezone = "America/Toronto"\n' + TABLE.replace(str(FIXES), str(later)))
    assert run(tmp_path, capsys)[0] == 0
    after = day_log(tmp_path).read_text().splitlines()
    assert after[:4] == before.splitlines()[:4] and after[5:] == before.splitlines()[5:] and after[5].endswith("[m:m3]")
    assert after[4].startswith("- 23:55:00-04:00 location place: ") and "17:40 to 23:55 home (Example Town)" in after[4]
    assert sum("[m:location-2026-10-22]" in x for x in after) == 1


def test_a_dry_run_writes_nothing_and_no_table_or_no_named_place_writes_nothing(tmp_path, capsys):
    install(tmp_path, TABLE)
    rc, out = run(tmp_path, capsys, "--dry-run")
    assert rc == 0 and DAY in out.out and not day_log(tmp_path).exists()
    assert location.day(loc(), day_log(tmp_path).parent, TZ, date(2026, 10, 20)) == ""
    assert not (day_log(tmp_path).parent / "2026-10-20.md").exists()
    install(tmp_path / "bare")
    rc = cli.main(["location", "day", "2026-10-22", "--private", str(tmp_path / "bare" / "private"), "--state", str(tmp_path / "bare" / "state")])
    assert rc == 1 and "no [location] table" in capsys.readouterr().err
    (tmp_path / "private" / "yerkd.toml").write_text('[memory]\ntimezone = "America/Toronto"\n' + TABLE.replace(str(PLACES), str(tmp_path / "gone.json")))
    rc, out = run(tmp_path, capsys)                     # a places table that names nothing: the nightly job alerts, never a silent night
    assert rc == 1 and "names a place" in out.err and not day_log(tmp_path).exists()
