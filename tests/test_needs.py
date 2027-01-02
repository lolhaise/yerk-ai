"""Checks needs, the way a room that cannot do what it was asked files the missing ability for a builder to add. A room that
hits a wall files what it needed (the `need` tool: one line, a proposal of kind `need` on the day's rules-proposals page,
numbered with curate's, and one line in the machine room); the same ability filed again is folded into the open need, never
a second builder; `yerk needs build DAY N` turns it into a builder worker's brief on [needs] account; `yerk needs list` says
each one's state and `yerk needs done DAY N PR` marks it merged. Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from test_pictures import Rec, Units
from test_remember import daemon

from yerk_ai import cli, context, curate, mcp_server, needs, pipeline, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, budgets

ASK = ("what does the picture in this post say", "web_fetch of the post: its text and the picture's address, no way to look at it",
       "see a picture in a post")
FLYER = ("what is on this flyer", "web_fetch of the page: a login wall", "see pictures in posts")


def ops(tmp_path: Path, *rooms: str):
    """The test daemon with a machine room that keeps its lines, and systemd-run recorded, nothing run."""
    y = daemon(tmp_path, *rooms)
    y.room_confs["ops-room"] = {**y.room_confs["example-room"], "role": "machine", "id": "ops-room-id"}
    y.daily.rooms["ops-room"] = ("ops-room-id", "private")
    rec = Rec()
    y.add_room("ops-room", rec)
    y.workers.launcher = Units()
    y.conf["needs"] = {"auto": False}                  # the hand road; the pipeline's own tests are test_needs_pipeline.py
    return y, rec


def need(y, room: str, asked: str, tried: str, needed: str, shadow: str = "") -> dict:
    return asyncio.run(y.tool_need(room, asked, tried, needed, shadow))


def merges(monkeypatch, sha: str = "c" * 40) -> None:
    """`yerk needs done` finds its merge, `sha` made a minute ago (pipeline.by_hand, read against a history of its own in
    test_needs_live.py), so a test of a road after the merge needs no history."""
    monkeypatch.setattr(pipeline, "by_hand", lambda private, named, pr, since: {"ok": True, "sha": sha, "at": time.time() - 60})


def listed(tmp_path: Path, capsys) -> list[str]:
    assert cli.main(["needs", "list", "--state", str(tmp_path)]) == 0
    return capsys.readouterr().out.splitlines()


def test_a_room_files_one_line_on_the_days_page_and_the_machine_room_hears_it_in_one_line(tmp_path):
    y, rec = ops(tmp_path)
    r = need(y, "example-room", *ASK)
    day, page = r["day"], y.memory.root / needs.FOLDER / f"{r['day']}.md"
    assert r["ok"] and (r["n"], r["count"], r["folded"], r["state"]) == (1, 1, False, "filed")
    assert r["next"] == words.FILED_NEXT.format(clause=words.NEED_CLAUSE) and list(r)[-1] == "next"
    assert "\n## 1. need: see a picture in a post\n\nSTATE: filed, asked 1 time\n\n" in page.read_text()
    rows = [x for x in page.read_text().splitlines() if x.startswith("- ")]
    assert len(rows) == 1 and rows[0].startswith("- example-room, ") and rows[0].endswith(
        f": asked: {ASK[0]}; tried: {ASK[1]}; needed: {ASK[2]} [m:m-1]")
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=ASK[2], day=day)]
    assert len(rec.lines[0].splitlines()) == 1 and rec.lines[0].startswith(f"{words.WORKING} need 1 from example-room")
    assert {oct(p.stat().st_mode & 0o777) for p in (page, y.state / needs.STORE)} == {"0o600"}
    # what a room did anyway rides on its own line behind [shadow]; a retried call files once and is said once
    lease = ("read the scanned lease", "Read on the PDF: no text layer", "read a scanned PDF", "asked the owner to type it out")
    assert need(y, "example-room", *lease)["n"] == 2 and need(y, "example-room", *lease)["again"]
    assert "; needed: read a scanned PDF; did anyway: asked the owner to type it out [shadow] [m:m-1]" in page.read_text()
    assert len(rec.lines) == 2 and needs.find(needs.load(y.state), day, 2)["asks"][0]["shadow"] == lease[3]
    assert need(y, "example-room", "post a reel", "", "upload a video")["ok"] is False and len(rec.lines) == 2


def spoil(y, how: str) -> bytes:
    """The store made unreadable `how`, as a crash or a hand edit leaves it; what is there now, to compare after."""
    f = y.state / needs.STORE
    if how == "a directory":
        f.unlink()
        f.mkdir()
        return b"a directory"
    f.write_text(f.read_text()[:-9] if how == "not json" else '{"needs": []}')
    return f.read_bytes()


def there(y) -> bytes:
    f = y.state / needs.STORE
    return b"a directory" if f.is_dir() else f.read_bytes()


@pytest.mark.parametrize("how", ["not json", "not a list", "a directory"])
def test_a_store_that_cannot_be_read_refuses_a_filing_an_update_a_build_and_done_and_writes_nothing(tmp_path, capsys, how):
    y, rec = ops(tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    page = y.memory.root / needs.FOLDER / f"{day}.md"
    was, shown = spoil(y, how), page.read_text()
    r = need(y, "example-room", *FLYER)                              # a second need, as a room files it
    assert list(r) == ["ok", "error"] and r["ok"] is False and r["error"].startswith(f"needs: {y.state / needs.STORE} cannot be read (")
    assert there(y) == was and page.read_text() == shown
    assert needs.refused(needs.update(y.memory, y.state, day, 1, {"state": "merged"})) and there(y) == was
    assert asyncio.run(y.need_build({"day": day, "n": 1}))["ok"] is False and y.workers.launcher.calls == []
    assert cli.main(["needs", "list", "--state", str(tmp_path)]) == 1 and str(y.state / needs.STORE) in capsys.readouterr().err
    assert cli.main(["needs", "done", day, "1", "7", "--state", str(tmp_path), "--private", str(y.private)]) == 1
    assert str(y.state / needs.STORE) in capsys.readouterr().err and there(y) == was and page.read_text() == shown
    assert len(rec.lines) == 1                                       # the first need's line only
    if how == "a directory":
        (y.state / needs.STORE).rmdir()
    else:
        (y.state / needs.STORE).unlink()
    assert need(y, "example-room", *FLYER)["ok"]                     # a missing store files as before


def test_the_need_tool_is_preloaded_and_the_mechanics_say_file_it_in_place_of_a_workaround(tmp_path):
    y = daemon(tmp_path)
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    assert list(tools["need"].inputSchema["properties"]) == ["asked", "tried", "needed", "shadow"]
    assert "mcp__yerk__need" in y.spec_for("example-room").settings["permissions"]["allow"]
    text = context.MECHANICS.read_text().strip()
    line = next(x for x in text.splitlines() if "`need`" in x)
    assert "never build a workaround" in line and "`shadow`" in line and "[shadow]" in line
    assert context.chars(text) < budgets()["session_start"]["appended"]["mechanics"]


def test_the_brief_from_a_need_carries_every_ask_the_repo_and_the_shape_of_done():
    row = {"day": "2026-10-23", "n": 4, "ability": ASK[2], "state": "filed", "asks": [
        {"room": "example-room", "at": "2026-10-23 09:36", "mid": "m-1", "asked": ASK[0], "tried": ASK[1], "needed": ASK[2], "shadow": ""},
        {"room": "her-room", "at": "2026-10-23 11:02", "mid": "m-7", "asked": FLYER[0], "tried": FLYER[1], "needed": FLYER[2],
         "shadow": "asked her to describe it"}]}
    b = needs.brief(row, Path("/srv/yerk-ai"))
    assert b.startswith('# Yerk: build "see a picture in a post" for every room (need 4 of 2026-10-23)\n\n')
    assert f"{needs.filed(row['asks'][0])}\n{needs.filed(row['asks'][1])}\n" in b and ", 2 times:" in b
    assert "needed: see pictures in posts; did anyway: asked her to describe it [shadow] [m:m-7]" in b
    assert "Repo /srv/yerk-ai " in b and "worktree add <your folder>/wt -b need-2026-10-23-4 main" in b and "abilities.toml" in b
    assert "Never merge, push, open a PR or deploy" in b and "`branch need-2026-10-23-4 at <short sha>: <what it adds>`" in b and "gh pr" not in b
    assert "the full suite green" in b and "no tool call after it" in b and "\N{EM DASH}" not in b
    assert "docs/GUIDE.md, no count, under the section it belongs to" in b                # two builds never meet on a figure or a shared top
    assert "a new file changes/need-2026-10-23-4.md holding this change's block (never an edit of CHANGELOG.md; " in b and b.count("CHANGELOG") == 1
    assert needs.TASKS[3] == "GUIDE, changes, abilities"
    assert "is a placeholder, never one from the asks above" in b         # a room's asks carry real names; the repo never does
    assert "The repository is public: a fixture is an invented sentence" in b and "never who asked, when, where or in which words" in b


def test_the_brief_says_what_a_phrase_is_for_and_that_no_line_repeats_what_an_ask_quotes():
    b = needs.brief(SUITE_ROW, Path("/srv/yerk-ai"))
    done = b.split("## What done looks like\n")[1].split("\n\n## Leave alone")[0].splitlines()
    assert done[1].endswith(" ticket number or address. Nothing an ask puts in double quotes goes into a line of yours in those words, the text of an "
                            "error message too: the push is held for it.")
    assert done[2].endswith(" and the abilities.toml entry. An `asked_as` phrase there is how a person or a room asks for this ability and for nothing "
                            "else, since a need that holds it is handed this ability first: never the text of an error, which other causes print too, "
                            "and never one bare word.")


# The suite in parts (tests/suite.py): what each brief tells a need's worker to run, and where.
SUITE_ROW = {"day": "2026-03-04", "n": 2, "ability": "read a bus timetable", "state": "filed", "pr": 9, "branch": "need-2026-03-04-2",
             "head": "b" * 40, "asks": [{"room": "example-room", "at": "2026-03-04 10:00", "mid": "m-1", "asked": "when is the next bus",
                                         "tried": "a web search", "needed": "read a timetable", "shadow": ""}]}
CHECKER = "/opt/checks/pr-check"


def test_a_builders_brief_runs_the_suite_in_parts_one_run_at_a_time_and_plain_pytest_only_on_a_tree_without_the_launcher():
    for check in ("", CHECKER):
        b = needs.brief(SUITE_ROW, Path("/srv/yerk-ai"), check)
        assert "Repo /srv/yerk-ai (package yerk_ai, tests in tests/, `uv run python tests/suite.py` runs them all in parts). Work in a git " in b
        assert ("the full suite green (`uv run python tests/suite.py`, its exit status read, never through `| tail`; one run of it at a time, "
                "and the pr-check runs it itself; a part killed for memory, once more with `--parts 2`; a tree without tests/suite.py, cut "
                "before it, `uv run pytest -q`); ruff and mypy clean. ") in b
        assert b.count("uv run pytest") == 1 and b.count("`uv run python tests/suite.py`") == 3 - bool(check), check


def test_a_fix_workers_brief_reproduces_the_failure_with_the_suite_in_parts_on_that_python():
    f = needs.fix_brief(SUITE_ROW, Path("/srv/yerk-ai"), "", "- ci/test (3.13): failure")
    assert ("Reproduce it first (the suite in parts, on that Python through `uv run --python X python tests/suite.py` when uv has it). "
            "Fold origin/main in first when the branch is behind it.") in f


def test_the_check_line_asks_each_note_weaker_answered_and_without_a_checker_names_the_suite_in_parts():
    assert needs.checked(CHECKER) == ("Before your last commit run `/opt/checks/pr-check <your worktree>` and fix until it prints ALL PASS; answer "
                                      "each line it prints that begins `NOTE weaker:` in one sentence in REPORT.md.")
    assert needs.checked("") == ("Before your last commit run the full suite (`uv run python tests/suite.py`), ruff and mypy in your worktree and "
                                 "fix until all three are clean.")


def test_a_cold_read_and_a_fold_worker_name_no_suite_command_beyond_the_check_line_and_the_wait_line():
    for check in ("", CHECKER):
        for wait in ("", "hold-wrapper"):
            for text in (needs.read_brief(SUITE_ROW, Path("/srv/yerk-ai"), check, wait=wait),
                         needs.fold_brief(SUITE_ROW, Path("/srv/yerk-ai"), check, wait=wait)):
                assert needs.checked(check) in text and needs.waits(wait) in text
                rest = text.replace(needs.checked(check), "").replace(needs.waits(wait), "")
                assert "pytest" not in rest and "suite.py" not in rest, rest


def test_a_builders_brief_quoting_a_path_its_unit_hides_starts_and_tells_the_builder_in_its_prompt(tmp_path, capsys):
    """need_build reads no start answer but its id: the builder hears of the path in PROMPT.md, and the build goes on."""
    y, rec = ops(tmp_path, "example-room")
    y.workers.launcher = launcher = Units()
    workers.Systemd.__init__(launcher, y.state, (y.state / "rooms",))      # the daemon's launcher: every room's folder hidden
    names = [a.name for a in y.accounts]
    y.conf["needs"] = {"account": names[-1], "auto": False}
    other = y.state / "rooms" / "example-room" / "work" / "scan.png"
    day = need(y, "example-room", f"read the scan {other}", "no ocr tool", "read a scanned page")["day"]
    r = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 1}}))
    assert r["ok"] and r["unseen"] == [str(other)] and len(launcher.calls) == 1
    assert f"- Not there for you, since your unit hides them: {other}. " in (Path(r["staging"]) / "PROMPT.md").read_text()


def test_build_starts_one_builder_on_the_needs_account_and_its_end_sets_the_state_list_and_done_follow(tmp_path, capsys, monkeypatch):
    y, rec = ops(tmp_path, "example-room", "her-room")
    units, names = y.workers.launcher, [a.name for a in y.accounts]
    y.conf["curate"], y.conf["needs"] = {"account": names[0]}, {"account": names[-1], "auto": False}
    day = need(y, "example-room", *ASK)["day"]
    assert listed(tmp_path, capsys) == [f"{day} 1 filed: {ASK[2]} (asked 1 time)"]
    assert asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 9}})) == {
        "ok": False, "error": words.NEED_NONE.format(day=day, n=9)}
    r = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 1}}))
    assert r["ok"] and (r["room"], r["account"], r["cap_minutes"]) == ("ops-room", names[-1], needs.CAP) and len(units.calls) == 1
    d = Path(r["staging"])
    assert json.loads((d / "worker.json").read_text())["need"] == {"day": day, "n": 1} and set(rec.cards) == {"ops-room"}
    assert (d / "BRIEF.md").read_text() == needs.brief(needs.find(needs.load(y.state), day, 1), REPO)
    assert (d / "TASKS.md").read_text().splitlines()[0] == "- [ ] worktree on its own branch"
    assert listed(tmp_path, capsys) == [f"{day} 1 building {r['id']}: {ASK[2]} (asked 1 time)"]
    # the same ability from a room across the wall rides it: a need of its own, no second builder; build refuses a second
    f = need(y, "her-room", *FLYER)
    assert (f["n"], f["count"], f["folded"]) == (2, 1, False) and len(units.calls) == 1
    assert rec.lines[-1] == words.NEED_RIDES.format(n=2, room="her-room", ability=FLYER[2], m=1)
    assert asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 1}})) == {
        "ok": False, "error": words.NEED_BUSY.format(n=1, state=f"building {r['id']}")}
    (d / "REPORT.md").write_text(f"PR 123: web_image reads a picture in a post\nbranch need-{day}-1 at abc1234\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert rec.lines[-1] == words.NEED_PR.format(n=1, pr=123, ability=ASK[2]) and y.ledger.worker_get(r["id"])["relay"] == "skipped"
    assert f"{day} 1 PR 123: {ASK[2]} (asked 1 time)" in listed(tmp_path, capsys)            # each line read by its number
    text = (y.memory.root / needs.FOLDER / f"{day}.md").read_text()
    assert "STATE: PR 123, asked 1 time" in text and text.count("\n## 1. need: ") == 1       # each change rewrites its one block
    merges(monkeypatch)
    assert cli.main(["needs", "done", day, "1", "123", "--state", str(tmp_path), "--private", str(EXAMPLE_PRIVATE)]) == 0
    assert capsys.readouterr().out.strip() == f"need 1 of {day}: merged, PR 123"
    assert f"{day} 1 merged, PR 123: {ASK[2]} (asked 1 time)" in listed(tmp_path, capsys)   # after the open rider
    # a wall met again after the merge is a new need, never a rider of a rider; a builder that ends with no branch files it
    # again, to be built again
    again = need(y, "example-room", *ASK)
    assert (again["n"], again["folded"]) == (3, False)
    r2 = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 3}}))
    (Path(r2["staging"]) / "REPORT.md").write_text("no branch: the suite would not run\n")
    (Path(r2["staging"]) / "exit.json").write_text(json.dumps({"result": "exit-code", "code": "exited", "status": "1"}))
    asyncio.run(y.workers.complete(r2["id"]))
    assert rec.lines[-1].startswith(f"{words.NOT_DONE} need 3: its builder ") and rec.lines[-1].endswith(f"; filed again: {ASK[2]}")
    assert any(x.startswith(f"{day} 3 filed, last build {r2['id']}: ") for x in listed(tmp_path, capsys))
    r3 = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 3}}))
    assert r3["ok"] and len(units.calls) == 3
    # a report that says "no branch" built nothing, whatever PR or branch its why names, on a clean exit too
    (Path(r3["staging"]) / "REPORT.md").write_text(f"no branch: PR 98 already does it, so branch need-{day}-3 was never made\n")
    (Path(r3["staging"]) / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r3["id"]))
    assert any(x.startswith(f"{day} 3 filed, last build {r3['id']}: ") for x in listed(tmp_path, capsys))


def test_a_persons_room_files_a_need_about_its_own_files_only_never_one_naming_another_rooms(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    other = tmp_path / "rooms" / "example-room" / "work" / "notes.md"
    for tok in (str(other), "../../example-room/work/notes.md", "rooms/example-room/work/notes.md", "~/.ssh/id_ed25519"):
        assert need(y, "her-room", "read the notes", f"Read {tok}: refused", "read another room's notes") == {
            "ok": False, "line": words.NEED_NOT_YOURS.format(path=words.no_paths(tok))}
    assert needs.load(y.state) == [] and rec.lines == [] and not (y.memory.root / needs.FOLDER).exists()
    own = tmp_path / "rooms" / "her-room" / "work" / "inbox" / "m-3" / "lease.pdf"
    assert need(y, "her-room", "read my lease", f"Read {own} and ./inbox/m-3/lease.pdf: no text layer", "read a scanned PDF")["ok"]
    theirs = tmp_path / "rooms" / "her-room" / "work" / "notes.md"
    o = need(y, "example-room", "read the notes", f"Read {theirs}: a scan", "read a scanned PDF")   # the owner's room rides it
    assert (o["n"], o["folded"]) == (2, False)


def test_curates_rewrite_of_the_page_keeps_each_need_its_number_and_its_block(tmp_path, monkeypatch):
    y, rec = ops(tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    fake = [{"n": i, "kind": "cut", "label": f"rule {i}", "edits": [["f", i, f"- rule {i}", ""]], "why": "w", "rows": 0,
             "evidence": "e", "saved": 10 - i} for i in (1, 2)]
    fake[1]["needs"], fake[1]["why"] = [1], "it fits once 1 are applied"   # a prerequisite moves with the number it names
    monkeypatch.setattr(curate, "propose", lambda *a: (fake, [], {}))
    took, real = [], curate.memory.daily_lock                  # the rewrite holds the needs' lock, so a need filed meanwhile waits
    monkeypatch.setattr(curate.memory, "daily_lock", lambda p: took.append(p) or real(p))
    out = curate.rules(y.private, y.state, y.memory, False, time.time(), post=lambda p: {"ok": True})
    assert [q["n"] for q in out["proposals"]] == [2, 3] and out["proposals"][1]["needs"] == [2] and took == [y.memory.daily]
    page = Path(out["file"]).read_text()
    assert "\n## 2. cut: rule 1 (-9 chars)\n" in page and "\n## 3. cut: rule 2 (-8 chars)\n" in page
    assert "\nWHY: it fits once 2 are applied\n" in page and out["proposals"][1]["why"] == "it fits once 2 are applied"
    assert f"\n## 1. need: {ASK[2]}\n\nSTATE: filed, asked 1 time\n" in page and out["day"] == day
    assert [q["n"] for q in json.loads((y.state / curate.PROPOSED).read_text())["proposals"]] == [2, 3]
    assert need(y, "example-room", "post a reel", "no upload tool", "upload a video")["n"] == 4     # past every number of the day
    page = Path(out["file"]).read_text()
    assert "\n## 2. cut: rule 1 (-9 chars)\n" in page and f"\n## 1. need: {ASK[2]}\n" in page and "\n## 4. need: upload a video\n" in page
    assert curate.PROPOSALS == needs.FOLDER


def test_a_new_need_never_takes_a_number_an_earlier_need_held_whatever_its_day(tmp_path):
    """Numbers restarted each day until 2026-11-11, so two needs were both need 81: a new need goes past its day's page and
    past every number a need on record holds; its day and number still name it everywhere."""
    y = daemon(tmp_path)
    noon = [datetime(2026, 11, d, 12, tzinfo=timezone.utc).timestamp() for d in (9, 10, 11)]
    first = needs.file(y.memory, y.state, "example-room", "m-1", *ASK, now=noon[0], mine=y.owner)
    later_day = datetime.fromtimestamp(noon[1], timezone.utc).astimezone(y.memory.tz).date().isoformat()
    assert later_day != first["day"] and not (y.memory.root / needs.FOLDER / f"{later_day}.md").exists()   # its page is empty
    later = needs.file(y.memory, y.state, "her-room", "m-2", "post a reel", "no upload tool", "upload a video", now=noon[1], mine=y.owner)
    assert (first["n"], later["day"], later["n"]) == (1, later_day, 2) and needs.find(needs.load(y.state), later_day, 2)["ability"] == "upload a video"
    # a day whose page already holds curate's proposals past every need's number: the need still goes past the page
    third = datetime.fromtimestamp(noon[2], timezone.utc).astimezone(y.memory.tz).date().isoformat()
    (y.memory.root / needs.FOLDER / f"{third}.md").write_text("".join(f"\n## {i}. cut: rule {i}\n" for i in range(1, 6)))
    memo = needs.file(y.memory, y.state, "example-room", "m-3", "what does this voice memo say", "no audio tool", "hear a voice memo", now=noon[2], mine=y.owner)
    assert (memo["day"], memo["n"]) == (third, 6) and "\n## 5. cut: rule 5\n" in (y.memory.root / needs.FOLDER / f"{third}.md").read_text()


def twins(y) -> None:
    """The record as numbers that restarted each day left it: need 81 on two days (one live, one held), need 82 on one."""
    ask = {"room": "example-room", "at": "2026-11-09 09:00", "mid": "m-0", "asked": ASK[0], "tried": ASK[1], "needed": ASK[2], "shadow": ""}
    rows = [{"day": "2026-11-09", "n": 81, "ability": ASK[2], "state": "live", "pr": 40, "asks": [ask]},
            {"day": "2026-11-10", "n": 81, "ability": "read a scanned PDF", "state": "held", "why": "a reason",
             "asks": [ask | {"at": "2026-11-10 09:00", "needed": "read a scanned PDF"}]},
            {"day": "2026-11-10", "n": 82, "ability": "upload a video", "state": "filed", "asks": [ask | {"at": "2026-11-10 10:00", "needed": "upload a video"}]}]
    (y.state / needs.STORE).write_text(json.dumps(rows))


def test_a_number_two_needs_hold_is_said_with_its_day_and_one_only_one_holds_reads_as_before(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    twins(y)
    f = need(y, "example-room", "read my lease", "Read on the PDF: no text layer", "read scanned PDFs")   # m-1, not twins' m-0
    assert (f["day"], f["n"], f["folded"]) == ("2026-11-10", 81, True)
    assert rec.lines[-1] == words.NEED_AGAIN.format(n="81 of 2026-11-10", room="example-room", count=2, ability="read a scanned PDF")
    assert need(y, "example-room", "post a reel", "no upload tool", "upload a video")["n"] == 82    # 82 is one need's alone
    assert rec.lines[-1] == words.NEED_AGAIN.format(n=82, room="example-room", count=2, ability="upload a video")
    assert asyncio.run(y.control({"needs": {"action": "build", "day": "2026-11-09", "n": 81}})) == {
        "ok": False, "error": words.NEED_BUSY.format(n="81 of 2026-11-09", state="live, PR 40")}
    r = asyncio.run(y.control({"needs": {"action": "build", "day": "2026-11-10", "n": 81}}))
    assert r["ok"] and asyncio.run(y.control({"needs": {"action": "build", "day": "2026-11-10", "n": 81}})) == {
        "ok": False, "error": words.NEED_BUSY.format(n="81 of 2026-11-10", state=f"building {r['id']}")}
    (Path(r["staging"]) / "REPORT.md").write_text("PR 123: it reads a scanned PDF\n")
    (Path(r["staging"]) / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(r["id"]))
    assert rec.lines[-1] == words.NEED_PR.format(n="81 of 2026-11-10", pr=123, ability="read a scanned PDF")
    new = need(y, "example-room", "what does this voice memo say", "no audio tool", "hear a voice memo")
    assert rec.lines[-1] == words.NEED_FILED.format(n=new["n"], room="example-room", ability="hear a voice memo", day=new["day"])


def test_one_ability_said_twice_is_one_need_and_two_abilities_are_two():
    assert needs.same("see a picture in a post", "see pictures in posts") and needs.same("read a scanned PDF", "read scanned PDFs")
    assert needs.same("see a picture in a post", "see the picture in a tweet's post")
    assert not needs.same("see a picture in a post", "upload a video") and not needs.same("read a scanned PDF", "send an email")
    assert not needs.same("", "see a picture")
    assert needs.same("read a PDF", "read a scanned PDF from an email") and not needs.same("see", "see a picture")   # inside, 2+ words


def test_a_needs_record_keeps_each_worker_it_has_had_for_a_hidden_units_kin(tmp_path):
    # [workers] home (2026-11-24): a hidden need worker sees the same need's other workers' folders, read-only, by the ids its
    # record keeps (workers.Systemd._kin), one file read at a start, never a scan of every worker's folder
    y, rec = ops(tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    for w in ("b11111", "", "r22222", "b11111", "f33333"):
        needs.update(y.memory, y.state, day, 1, {"worker": w})
    assert needs.find(needs.load(y.state), day, 1)["workers"] == ["b11111", "r22222", "f33333"]
