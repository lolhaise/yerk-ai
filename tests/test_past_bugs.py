"""The checks past bugs left behind (past_bugs.py), run over the package; for each, the mistake as it was made and what comes near it and is right;
then the faults they found on main the day they were written, each held here by what it cost."""
import ast
import json
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import past_bugs
from past_bugs import CHECKS, LOOKED
from yerk_ai import config, doctor, engine, jobs, memory, meters, setup, usage
from yerk_ai.config import OWNER_AUDIENCE, json_to_change, set_aside

REPO = Path(__file__).resolve().parents[1]
# Let through by hand: check -> (file, the line as it stands, why). Three a check at the most: a fourth says the check is wrong, or the code is.
LET = {"shared_name": [("yerk_ai/deploy.py", 'part = at / "before.sqlite.part"',
                        "SQLite writes this copy itself, so no write_private; one name on purpose, so what a killed deploy left is written over, never kept")]}


@pytest.fixture(scope="module")
def found():
    """Every check's hits on the package: (check, file, the line, what it says)."""
    LOOKED.clear()
    got = []
    for f in sorted([*(REPO / "yerk_ai").rglob("*.py"), *(REPO / "plugins").rglob("*.py")]):
        if "node_modules" not in f.parts:
            source = f.read_text()
            tree, lines = ast.parse(source), source.splitlines()
            got += [(k, f.relative_to(REPO).as_posix(), ln, lines[ln - 1].strip(), said) for k, check in CHECKS.items()
                    for ln, said in check(f.relative_to(REPO).as_posix(), source, tree)]
    return got


@pytest.mark.parametrize("check", CHECKS)
def test_no_past_mistake_is_made_again(found, check):
    let = [(f, line) for f, line, _ in LET.get(check, [])]
    assert not (bad := [f"{f}:{ln}: {said}" for k, f, ln, line, said in found if k == check and (f, line) not in let]), "\n".join(bad)


@pytest.mark.parametrize("check", CHECKS)
def test_each_check_still_has_something_to_look_at_and_lets_through_only_what_is_there(found, check):
    """A check whose shape the code has left behind passes for good and holds nothing; so does a line let through that is gone."""
    let = LET.get(check, [])
    assert LOOKED[check] > 0, f"{check} looked at nothing: its shape is gone from the code, so mend the check or take it out"
    assert len(let) <= 3 and all(why for _, _, why in let)
    assert not (gone := [x[:2] for x in let if (check, *x[:2]) not in {(k, f, line) for k, f, _, line, _ in found}]), gone


def hits(check, source):
    source = textwrap.dedent(source)
    return [ln for ln, _ in CHECKS[check]("made/up.py", source, ast.parse(source))]


STORE = '''
    def load(state):
        try:
            rows = json.loads((state / STORE).read_text())
        except (OSError, ValueError):
            return []
        return [r for r in rows if isinstance(r, dict)]
'''
READ = 4                                                                   # the line a hit names: the read, where the mend goes


@pytest.mark.parametrize("why, source", [
    ("the needs' store: one row filed over all the rest", STORE + '''
    def file(state, row):
        rows = load(state)
        rows.append(row)
        write_private(state / STORE, json.dumps(rows))
'''),
    ("the texting cursor: read when made, written by another method", '''
    class Link:
        def __init__(self): self.cursor = {}; self.read()
        def read(self):
            try:
                self.cursor = json.loads((self.folder / "cursor.json").read_text())["cursor"]
            except (OSError, ValueError, KeyError):
                self.cursor = {}
        def save(self, chat, row):
            self.cursor[chat] = row
            write_private(self.folder / "cursor.json", json.dumps({"cursor": self.cursor}))
'''),
    ("the hold's record: a suppress, then a copy of it changed", '''
    def kept(state):
        with contextlib.suppress(OSError, ValueError):
            return json.loads((state / KEPT).read_text())
        return {}
    async def tick(state, on):
        new = dict(kept(state))
        new["held"] = on
        await asyncio.to_thread(write_private, state / KEPT, json.dumps(new))
'''),
    ("taken for no file at all, and a first one written", STORE + '''
    def first(state, who):
        if not (rec := load(state)):
            rec = [{"first": who}]
        write_private(state / STORE, json.dumps(rec))
'''),
    ("handed to the module's own writer", STORE + '''
    def keep(folder, rows):
        write_private(folder / STORE, json.dumps(rows))
    def drop(state, n):
        rows = load(state)
        keep(state, [r for r in rows if r["n"] != n])
'''),
    ("a guard round the door that answers nothing for a file it could not open", '''
    def add(state, k):
        d = {}
        with suppress(OSError):
            d = json_to_change(state / STORE)
        write_private(state / STORE, json.dumps({**d, k: 1}))
'''),
])
def test_a_file_that_cannot_be_read_and_is_written_back_is_red_at_its_read(why, source):
    [line] = hits("unread_written_back", source)
    assert "json.loads(" in (said := textwrap.dedent(source).splitlines()[line - 1]) or "json_to_change(" in said, why


@pytest.mark.parametrize("why, source", [
    ("a missing file told from a bad one, which raises", '''
    def load(state):
        try:
            return json.loads((state / STORE).read_text())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            raise Unreadable(state / STORE) from e
    def file(state, row):
        write_private(state / STORE, json.dumps([*load(state), row]))
'''),
    ("read to be looked at, and never written", STORE + '''
    def show(state):
        return "\\n".join(r["name"] for r in load(state))
'''),
    ("written only when something was read", STORE + '''
    def drop(state, n):
        if not (rows := load(state)):
            return False
        write_private(state / STORE, json.dumps([r for r in rows if r["n"] != n]))
        return True
'''),
    ("another file written with it", STORE + '''
    def page(state):
        write_private(state / PAGE, json.dumps(load(state)))
'''),
    ("written whole anew, whatever the old one held", STORE + '''
    def stamp(state, now):
        was = load(state)
        log.info("%d before", len(was))
        write_private(state / STORE, json.dumps([{"at": now}]))
'''),
    ("the bad one set aside first", STORE + '''
    def first(state, who):
        if not (rec := load(state)):
            set_aside(state / STORE)
            rec = [{"first": who}]
        write_private(state / STORE, json.dumps(rec))
'''),
])
def test_what_comes_near_an_unread_file_written_back_is_quiet(why, source):
    assert hits("unread_written_back", source) == [], why


GUARD = '''
    LOST = (aiohttp.ClientError, OSError, asyncio.TimeoutError)
    async def recover(self):
        for cid, room in self.rooms.items():
            try:
                await self.catch_up(cid, room)
            except discord.HTTPException as e:
                log.warning("%s", e)
'''


@pytest.mark.parametrize("why, source, lines", [
    ("a dropped connection goes past it and ends the loop", GUARD, [5]),
    ("the same, as a suppress", '''
    async def close(m):
        with contextlib.suppress(discord.HTTPException):
            await m.delete()
''', [3]),
    ("an OSError named, and aiohttp's own forgotten: a download cut short is neither", GUARD.replace("except discord.HTTPException", "except (discord.HTTPException, OSError)"), [5]),
    ("the drops named beside it", GUARD.replace("except discord.HTTPException", "except (discord.HTTPException, *LOST)"), []),
    ("the drops in a clause of their own", GUARD.replace("            except discord", "            except LOST:\n                raise\n            except discord"), []),
    ("every error", GUARD.replace("discord.HTTPException", "Exception"), []),
    ("one answer alone, what else comes meant to go on", GUARD.replace("discord.HTTPException", "discord.NotFound"), []),
    ("nothing awaited in it", GUARD.replace("await self.catch_up(cid, room)", "why = self.refusal(cid)"), []),
])
def test_a_discord_guard_that_a_dropped_connection_goes_past_is_red(why, source, lines):
    assert hits("answers_alone", source) == lines, why


def test_one_temporary_name_for_every_writer_is_red_and_one_of_its_own_is_not():
    """A login the owner saved and one a room made at that instant: one temporary file between them, one's password under the other's word."""
    old = '''
    def write(file, text):
        tmp = file.with_name(f".{file.name}.tmp")
        tmp.write_text(text)
        os.replace(tmp, file)
'''
    assert hits("shared_name", old) == [3]
    assert hits("shared_name", old.replace('.tmp")', '.{os.getpid()}.{n}.tmp")').replace("{n}", "{uuid4()}")) == []
    assert hits("shared_name", old.replace("os.replace(tmp, file)", "return tmp")) == []
    alone = old.replace("tmp.write_text(text)", "fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)")
    assert hits("shared_name", alone) == []                                # the second of two is refused
    assert hits("shared_name", alone.replace("fd =", "tmp.unlink(missing_ok=True)\n        fd =")) == [3]     # but not where the name is cleared for it


def test_each_failure_says_what_to_write_instead():
    said = {k: v for k, v in vars(past_bugs).items() if k in ("UNREAD", "ANSWERS", "SHARED")}
    assert len(said) == len(CHECKS) and all(": " in v and "\n" not in v for v in said.values())
    for word in ("json_to_change", "set_aside", "write_private"):      # each door they send a builder to is there
        assert callable(getattr(config, word))


# What they found on main that day.

BAD = '{"alpha": {"session_id": "s-a", "account": "one"}, "beta": {"sess'       # a table cut off in the middle, as a lost write leaves it


def aside(path):
    """What was kept of a bad file, by its bytes."""
    return [p.read_text() for p in path.parent.glob(f"{path.name}.unread-*")]


def test_a_file_that_is_written_back_is_empty_only_where_there_is_none(tmp_path, caplog):
    f = tmp_path / "kept.json"
    assert json_to_change(f) == {} and json_to_change(f, list) == [] and not list(tmp_path.iterdir())
    f.write_text('{"a": 1}')
    assert json_to_change(f) == {"a": 1} and aside(f) == []
    assert json_to_change(f, list) == [] and aside(f) == ['{"a": 1}'] and not f.exists()       # whole, and not what it should be
    f.write_text("")                                                      # what a power cut leaves
    assert json_to_change(f) == {} and sorted(aside(f)) == ["", '{"a": 1}']
    assert len(caplog.messages) == 2 and all("kept as kept.json.unread-" in m for m in caplog.messages)
    f.mkdir()                                                             # there, and not to be opened: nothing is written over it
    with pytest.raises(OSError):
        json_to_change(f)
    assert f.is_dir() and set_aside(tmp_path / "none.json") is False


def sessions(state):
    engine.SessionTable(state / "sessions.json").bind("gamma", "s-c", "one")
    return state / "sessions.json"


def readings(state):
    meters.Meters(state / "meters.json").seen("one", {})
    return state / "meters.json"


def live_readings(state):
    account = type("A", (), {"name": "one"})()
    usage.keep([account], state, {}, read_one=lambda a: {"five_hour": {"pct": 1.0}})
    return state / usage.FILE


def checked(state):
    doctor.save(state, 1.0, [])
    return state / doctor.LAST


def switched(state):
    setup.keep_journal(state, {**setup.journal(state), "gamma": {"files": []}})
    return state / setup.JOURNAL


def lines_to_say(state):
    setup.told(state, [{"room": "gamma"}], "the line")
    return state / setup.TOLD


@pytest.mark.parametrize("write", [sessions, readings, live_readings, checked, switched, lines_to_say])
def test_a_state_file_that_does_not_read_is_kept_when_the_next_write_comes(tmp_path, write):
    """Each was taken for an empty one, and the next write left its own row alone: every other room's session, account, entry and line gone."""
    f = write(tmp_path)
    f.write_text(BAD)
    write(tmp_path)
    assert aside(f) == [BAD] and json.loads(f.read_text())                # what it held is kept beside it, and the new one is whole


def test_a_session_table_that_cannot_be_opened_is_never_written_over(tmp_path):
    (tmp_path / "sessions.json").mkdir()
    with pytest.raises(OSError):
        sessions(tmp_path)
    assert (tmp_path / "sessions.json").is_dir() and not list(tmp_path.glob("sessions.json.*json*"))


FAMILY = {"id": "r-id", "privacy": "family", "people": [7]}


def test_a_record_of_who_a_room_answered_that_does_not_read_is_the_owners_never_the_present_audiences(tmp_path):
    """Read as no record, it said every line with no mark was said to whoever the room answers now: words said when the owner was alone in
    it came back to a person added since. And the next sighting wrote that down for good."""
    now, then = datetime(2026, 1, 7, 12, tzinfo=timezone.utc), datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
    who, file = config.audience("r", FAMILY), memory.heard_file(tmp_path, "r-id")
    unmarked = memory.parse_line("- 09:30:00+00:00 r#r-id owner: the present is in the shed [c:room] [m:x1]")
    assert memory.heard_now(tmp_path, "r-id", config.audience("r", {**FAMILY, "people": []}), at=then) == "first"
    assert memory.heard_now(tmp_path, "r-id", who, at=now) == "changed"
    before = file.read_text()
    assert not memory.heard(unmarked, "2026-01-02", memory.hearing(tmp_path, "r", FAMILY))       # as it reads: not said to them
    file.write_text(before[:40])
    assert memory.heard_record(tmp_path, "r-id") is None and memory.hearing(tmp_path, "r", FAMILY).held == ((OWNER_AUDIENCE, ""),)
    assert memory.heard_then(tmp_path, "r-id", now.timestamp() + 60) == ""
    assert not memory.heard(unmarked, "2026-01-02", memory.hearing(tmp_path, "r", FAMILY))
    later = now + timedelta(days=1)
    assert memory.heard_now(tmp_path, "r-id", who, at=later) == "changed" and aside(file) == [before[:40]]
    assert memory.hearing(tmp_path, "r", FAMILY).held == ((OWNER_AUDIENCE, ""), (who, later.isoformat(timespec="seconds")))
    assert memory.heard_now(tmp_path, "r-id", who, at=later) == "same"
    file.unlink()                                                                       # none at all is a room not seen yet, as before
    assert memory.hearing(tmp_path, "r", FAMILY).held == ((who, ""),)


def test_a_room_the_owner_is_alone_in_keeps_its_lines_when_that_record_does_not_read(tmp_path):
    """The near miss: nobody else was ever told them, so its own room still remembers what was said there, before the next sighting and after it."""
    alone, then = {"id": "r-id"}, datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
    unmarked = memory.parse_line("- 09:30:00+00:00 r#r-id owner: the present is in the shed [c:room] [m:x1]")
    assert config.audience("r", alone) == OWNER_AUDIENCE and memory.heard_now(tmp_path, "r-id", OWNER_AUDIENCE, at=then) == "first"
    (file := memory.heard_file(tmp_path, "r-id")).write_text(cut := file.read_text()[:40])
    assert memory.heard(unmarked, "2026-01-02", memory.hearing(tmp_path, "r", alone))
    memory.heard_now(tmp_path, "r-id", OWNER_AUDIENCE, at=then + timedelta(days=9))
    assert memory.heard(unmarked, "2026-01-02", memory.hearing(tmp_path, "r", alone)) and aside(file) == [cut]
    memory.heard_now(tmp_path, "r-id", config.audience("r", FAMILY), at=then + timedelta(days=10))         # and a person let in since is told none of it
    assert not memory.heard(unmarked, "2026-01-02", memory.hearing(tmp_path, "r", FAMILY))


def test_a_job_whose_taking_does_not_read_is_the_owners_never_the_present_audiences(tmp_path):
    """It read as a job with no taking, so the next start stamped it for whoever its room answers that day, and its output went to them."""
    job = jobs.make_job("water", jobs.fields_for("script", "*-*-* 09:00", "true", "r", "UTC"))
    gen, folder = jobs.take(tmp_path, "water", job), tmp_path / "jobs" / "water"
    jobs.stamp(tmp_path, "water", "r", "the owner alone", gen)
    (folder / jobs.TAKEN).write_text('{"generation": "')
    new = jobs.take(tmp_path, "water", job)
    assert new != gen and jobs.taken(tmp_path, "water") == new and aside(folder / jobs.TAKEN) == ['{"generation": "']
    assert (had := jobs.stamped(tmp_path, "water", "r")) == OWNER_AUDIENCE
    assert engine.answers(had, config.audience("r", {})) and not engine.answers(had, config.audience("r", FAMILY))      # still told where the owner is alone
    jobs.end(tmp_path, "water")
    jobs.take(tmp_path, "water", job)                                      # a taking with none before it: nobody's word on file, as ever
    assert jobs.stamped(tmp_path, "water", "r") == ""
