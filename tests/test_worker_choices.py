"""Checks a worker's own choices on their way to its room before the owner sees the work. Every worker but a room with people's is told to
write down what its brief did not settle, in a file beside its report; that file goes to the worker's record as the report does; the relay
says in one line inside its cap how many there are and what the room does with them; `worker` report and wait give the list. With no such
file, an empty one, a folder or a link at its name, or one a room with people's worker wrote, all of that is as it was to the byte.
A made-up kitchen's menus, its folders under pytest's own."""
import asyncio
import json
import os
import time
from pathlib import Path

import pytest
from test_people_workers import go, people
from test_style import room_safe
from test_worker_ground import BRIEF, cards, crew, disk, later, stood
from test_worker_problem import CLEAN, until
from test_workers import CHOICES, Busy, Record, Taken, setup, unlisted  # noqa: F401

from yerk_ai import words, workers

LIST = ("# Choices\n\n- Type: a serif for the dishes, could have been the sans of the sign outside; it reads better at arm's length.\n"
        "- Order: by price, could have been by course; the brief says guests ask for the price.\n- Left out: the wine, since no list of it was given.\n")
ASK = ('[tell the room the outcome in your own voice{under}, ending with the line "-# report saved: `yerk worker report abc123`"; '
       "no file path and no exit code; {where}; do not paste it]")
WHOLE = ASK.format(under=", under 1,500 characters", where="it is all here, so there is no file to open")
PART = ASK.format(under=", under 1,500 characters", where="the rest is in the report")
UNCAPPED = ASK.format(under="", where="it is all here, so there is no file to open")
SAID = ("[the worker wrote down {} its brief did not settle: read the list with `worker` report before you show the work, and mend first what goes "
        "against what the owner has said they like; tell the owner of one at most, and only when it is the owner's to make; never paste the list]")
AGAIN = "\n" + words.RELAY_AGAIN


def ended(folder, report="The menu is set\n\ntwo pages, both sides\n", spec=None):
    """A worker that ended clean and left `report`, its record in `folder`: (its row, its end)."""
    folder.mkdir(exist_ok=True)
    (folder / "REPORT.md").write_text(report)
    if spec is not None:
        (folder / "worker.json").write_text(json.dumps(spec))
    row = {"id": "abc123", "room": "kitchen", "account": "one", "model": "m", "cap": 900.0, "started": 1000.0, "staging": str(folder),
           "report": str(folder / "REPORT.md"), "tasks": str(folder / "TASKS.md")}
    return row, {"exit": "done", "finished": 1180.0, "result": report.splitlines()[0], "has_report": True, "result_code": "success", "status": "0", "oom_kill": 0}


# 1: the worker is told
def test_every_worker_is_told_right_after_its_reports_line_to_write_its_choices_down_but_a_room_with_peoples(tmp_path, monkeypatch):
    p, plates, start = people(tmp_path, monkeypatch), disk(tmp_path, monkeypatch), {"action": "start", "brief": "Set the menu in type."}
    p.y.workers.conf.per_account = 9
    mine, quick, theirs = go(p.y.tool_worker("work-room", start), p.y.tool_worker("work-room", {**start, "card": False}), p.y.tool_worker("family-room", start))
    p.y.workers.conf.scratch = p.units.scratch = plates.scratch
    there, = go(p.y.tool_worker("work-room", start))                                  # one that stands on the workers' disk writes it there
    assert Path(there["ground"]).parent == plates.scratch and "ground" not in mine
    for out in (mine, quick, there):
        at, lines = Path(out.get("ground", out["staging"])), (Path(out["staging"]) / "PROMPT.md").read_text().splitlines()
        n = next(i for i, x in enumerate(lines) if x.startswith(f"- Write your report to {at / 'REPORT.md'}. Its first line is the one-line result"))
        assert lines[n + 1] == CHOICES.format(at / "CHOICES.md") and "\n".join(lines).count("CHOICES.md") == 1
    told = (Path(theirs["staging"]) / "PROMPT.md").read_text()
    assert theirs["ok"] and "- Write your report to " in told and "CHOICES" not in told and "The room that started you reads it" not in told


# 2: the file travels with the report
def test_the_list_goes_to_the_record_by_the_reports_own_rule_and_only_a_file_does(tmp_path):
    record, ground = stood(tmp_path / "state", tmp_path / "plates")
    mine, kept = ground / "CHOICES.md", record / "CHOICES.md"

    def carried(want):
        workers.carry(record)
        assert (kept.read_text() if kept.exists() else None) == want
        later(mine, kept)
    carried(None)                                                                    # nothing made for anyone to look at
    mine.mkdir()
    carried(None)
    mine.rmdir()
    mine.symlink_to("/etc/hostname")
    carried(None)
    mine.unlink()
    os.mkfifo(mine)
    carried(None)
    mine.unlink()
    mine.write_text(LIST)
    carried(LIST)
    mine.write_text("")                                                              # emptied by a write that found no space
    carried(LIST)
    mine.write_text(LIST + "- Colour: green.\n")
    carried(LIST + "- Colour: green.\n")
    kept.write_text("- the disk was full\n")                                         # written straight to the record, after the ground's
    carried("- the disk was full\n")


def test_a_list_that_cannot_be_copied_keeps_neither_the_report_nor_the_tasks_from_the_record(tmp_path):
    record, ground = stood(tmp_path / "state", tmp_path / "plates")
    for name in ("REPORT.md", "TASKS.md", "CHOICES.md"):
        (ground / name).write_text(f"{name} of the ground\n")
    (record / "CHOICES.md").mkdir()
    with pytest.raises(OSError):
        workers.carry(record)
    assert [(record / x).read_text() for x in ("REPORT.md", "TASKS.md")] == ["REPORT.md of the ground\n", "TASKS.md of the ground\n"]


def test_a_list_written_while_its_worker_runs_is_in_the_record_at_once_for_report_and_moves_no_card(setup, tmp_path, monkeypatch):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    async def run():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        w.begin(asyncio.get_running_loop())
        out = await w.start("kitchen", BRIEF, tasks=["set the menu"])
        before = [*setup.chan.cards]
        (Path(out["ground"]) / "CHOICES.md").write_text(LIST)                         # nothing else is written: this write alone brings it
        await until(lambda: (Path(out["staging"]) / "CHOICES.md").exists())
        got = await w.handle("kitchen", {"action": "report", "id": out["id"]})
        assert setup.chan.cards == before and len(cards(setup, out["id"])) == 1
        return got
    got = asyncio.run(run())
    assert (got["state"], got["choices"], got["text"]) == ("running", LIST, "")


# 3: the room is told, once, where it is asked to tell the owner
def test_the_relay_says_how_many_choices_there_are_and_what_the_room_does_with_them_after_its_ask(tmp_path):
    row, end = ended(tmp_path / "abc123")
    head = '[worker abc123 finished] finished clean, 3 min of 15\nfirst line: "The menu is set"\nthe report, all of it:\nThe menu is set\n\ntwo pages, both sides\n'
    (tmp_path / "abc123" / "CHOICES.md").write_text(LIST)
    text = workers.relay_text(row, end, 1500)
    assert text == f"{head}{WHOLE}\n{SAID.format('3 choices')}"
    assert workers.relay_text(row, end, 0) == f"{head}{UNCAPPED}\n{SAID.format('3 choices')}"
    line = text.splitlines()[-1]
    assert room_safe(line) == [] and words.no_paths(line) == line and "CHOICES.md" not in text and str(tmp_path) not in text and "serif" not in text


@pytest.mark.parametrize(("text", "said"), [
    ("1. Type: a serif.\n2) Order: by price.\n- Colour: green.\n* No wine.\n+ A border.\n\u2022 Two pages.\n10.\tThe tenth.\n", "7 choices"),
    ("- Type: a serif.\r\n- Order: by price.\r\n", "2 choices"),
    ("- Type: a serif.", "1 choice"),
    ("# Choices\n\nWhat the brief left open:\n\n1. Type: a serif.\n   - could have been: the sans\n   - why: it reads better\n2. Order: by price.\n", "2 choices"),
    ("Type: a serif, not the sans.\nOrder: by price, not by course.\n", "choices"),                               # no marks: no figure
    ("12 point type, not 10.\n1.5 lines apart, not 1.\n-5 per cent off no price.\n**Order**: by price.\n---\n", "choices"),     # words that begin so are no marks
    ("- \n-\n1.\n- Type: a serif.\n", "1 choice"),                                   # a mark with nothing after it names none
], ids=["each mark", "a line end of two", "one", "a choice's own bullets", "no marks", "words that begin so", "marks alone"])
def test_a_choice_is_a_line_a_number_or_a_bullet_opens_and_with_none_no_figure_is_said(tmp_path, text, said):
    row, end = ended(tmp_path / "abc123")
    (tmp_path / "abc123" / "CHOICES.md").write_bytes(text.encode())
    assert workers.relay_text(row, end, 1500).endswith(f"{WHOLE}\n{SAID.format(said)}")


def test_a_report_past_the_cap_gives_way_to_the_line_and_to_the_told_again_line_at_1500_characters_and_with_no_cap(tmp_path):
    lines = "".join(f"dish {i:02d} of the menu, set as the brief has it\n" for i in range(60))
    row, end = ended(tmp_path / "abc123", "Sixty dishes set\n" + lines)
    (tmp_path / "abc123" / "CHOICES.md").write_text("".join(f"{i}. Choice {i}, and why.\n" for i in range(1, 23)))
    head = '[worker abc123 finished] finished clean, 3 min of 15\nfirst line: "Sixty dishes set"\n'
    for tail in ("", AGAIN):
        part = workers.relay_text(row, end, 1500, tail)
        close = f"\n...\n{PART}\n{SAID.format('22 choices')}{tail}"
        shown = part.removeprefix(f"{head}the report begins:\nSixty dishes set\n").removesuffix(close)
        assert part == f"{head}the report begins:\nSixty dishes set\n{shown}{close}" and 1500 - 60 < len(part) <= 1500        # no more given way than a line of it
        assert shown and lines.startswith(shown + "\n")
        assert workers.relay_text(row, end, 0, tail) == f"{head}the report, all of it:\nSixty dishes set\n{lines}{UNCAPPED}\n{SAID.format('22 choices')}{tail}"


def test_at_every_report_size_the_relay_is_what_it_is_with_no_list_at_a_cap_shorter_by_the_line_and_then_the_line(tmp_path):
    row, end = ended(folder := tmp_path / "abc123")
    line = "\n" + SAID.format("3 choices")
    shorter, seen = 1500 - len(line), set()
    for n in range(200, 420):                                                        # the sizes round the cap, one line of three characters apart
        (folder / "REPORT.md").write_text("The menu is set\n" + "ab\n" * n)
        for tail in ("", AGAIN):
            (folder / "CHOICES.md").unlink(missing_ok=True)
            was = workers.relay_text(row, end, shorter, tail).replace(words.under(shorter), words.under(1500))
            (folder / "CHOICES.md").write_text(LIST)
            text = workers.relay_text(row, end, 1500, tail)
            assert text == was.removesuffix(tail) + line + tail and len(text) <= 1500, (n, tail)
            seen.add((tail, "\n...\n" in text, "the report, all of it:\n" in text))
    assert {(t, cut, not cut) for t in ("", AGAIN) for cut in (True, False)} <= seen     # whole at some of them and cut at others, told again or not


def test_the_room_is_told_once_in_its_relay_and_once_more_when_a_restart_cut_that_one(setup):  # noqa: F811
    s = setup
    unlisted(s, "abc123", 60, exit={**CLEAN, "ended": round(time.time() - 1, 3)})
    (s.tmp / "workers" / "abc123" / "CHOICES.md").write_text(LIST)
    old = s.make({"r": Busy()})
    asyncio.run(old.complete("abc123"))
    (first,) = old.waiting["r"]
    assert first.text.endswith(f"{WHOLE}\n{SAID.format('3 choices')}") and first.text.count("[the worker wrote down") == 1
    assert first.must == "-# report saved: `yerk worker report abc123`"               # what its reply carries: the report's line alone
    s.ledger.inbound_set("relay-abc123", state="running", attempts=1)
    taken = Taken(s.ledger)
    asyncio.run(s.make({"r": taken}).reattach())
    (msg,) = taken.asked
    assert msg.text == first.text + AGAIN and msg.attempt == 1


# 4: report and wait give the list
def test_report_and_wait_give_the_list_to_the_room_of_a_worker_with_no_card_which_has_no_relay(setup):  # noqa: F811
    async def run():
        w = setup.make({"r": Busy()}, launcher=Record(setup.tmp))
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", BRIEF, card=False)
        d = Path(out["staging"])
        (d / "REPORT.md").write_text("The menu is set\n")
        (d / "CHOICES.md").write_text(LIST)
        (d / "stdout.jsonl").write_text(json.dumps({"type": "result", "result": "It is set."}) + "\n")
        (d / "exit.json").write_text(json.dumps(CLEAN))
        got = await w.handle("r", {"action": "wait", "id": out["id"]})
        return out["id"], got, await w.handle("r", {"action": "report", "id": out["id"]}), w.waiting
    wid, got, report, waiting = asyncio.run(run())
    assert got == {**report, "said": "It is set."} and (got["text"], got["choices"], got["said"]) == ("The menu is set\n", LIST, "It is set.")
    assert "choices_trimmed" not in got
    assert setup.ledger.worker_get(wid)["relay_note"] == workers.NO_CARD and not waiting.get("r")


def test_a_long_list_is_cut_where_the_reports_text_is_and_counted_whole_and_each_read_of_it_is_the_daemons_guarded_one(setup, monkeypatch):  # noqa: F811
    unlisted(setup, "abc123", 60, exit=CLEAN)
    d, reads, real = setup.tmp / "workers" / "abc123", [], workers.own_file
    many = "".join(f"- Dish {i:03d}: set in green, could have been in black; the sign outside is green, as the brief says.\n" for i in range(100))
    (d / "REPORT.md").write_text(many)
    (d / "CHOICES.md").write_text(many)

    def own_file(folder, *parts, most, tail=False):
        reads.append((parts[-1], most))
        return real(folder, *parts, most=most, tail=tail)
    monkeypatch.setattr(workers, "own_file", own_file)
    got = workers.report(setup.ledger, "abc123")
    assert len(many) > 9000 and got["choices"] == got["text"] == many[:6000] and got["trimmed"] is got["choices_trimmed"] is True
    row, end = ended(d)                                                              # a short report beside it: only the list is cut, and that is said
    assert workers.report(setup.ledger, "abc123") == {**got, "first_line": "The menu is set", "text": (d / "REPORT.md").read_text(), "trimmed": False}
    assert workers.relay_text(row, end, 1500).endswith(SAID.format("100 choices"))
    assert {m for n, m in reads if n == "CHOICES.md"} == {4 * 6000 + 4} <= {m for n, m in reads if n == "REPORT.md"}


# 5: nothing else moves
def looks(ledger, row, end):
    """All a room, its owner and a person read of an ended worker, to the byte."""
    return [workers.relay_text(row, end, 1500), workers.relay_text(row, end, 1500, AGAIN), workers.relay_text(row, end, 0), workers.relay_line(row),
            workers.card_text(row, [(True, "set the menu")], end, now=2000.0), json.dumps(workers.report(ledger, row["id"]))]


@pytest.mark.parametrize("what", ["empty", "blank", "marks", "folder", "link", "fifo", "people"])
def test_with_no_list_of_its_own_the_relay_the_reports_answer_and_the_card_are_as_they_were_to_the_byte(setup, tmp_path, what):  # noqa: F811
    unlisted(setup, "abc123", 60)
    d = setup.tmp / "workers" / "abc123"
    row, end = ended(d, spec={"id": "abc123", "room": "kitchen", **({"people": True} if what == "people" else {})})
    before, at = looks(setup.ledger, row, end), d / "CHOICES.md"
    assert list(json.loads(before[-1])) == ["ok", "id", "state", "report", "job", "first_line", "text", "trimmed", "unit", "exit_detail", "staging", "account",
                                            "model", "worktrees", "branches"] and before[0].endswith(f"both sides\n{WHOLE}")
    (tmp_path / "elsewhere.md").write_text(LIST)
    {"empty": lambda: at.write_text(""), "blank": lambda: at.write_text(" \n\t\n"), "marks": lambda: at.write_text("#\n\n- \n- \n---\n"), "folder": at.mkdir,
     "link": lambda: at.symlink_to(tmp_path / "elsewhere.md"), "fifo": lambda: os.mkfifo(at), "people": lambda: at.write_text(LIST)}[what]()
    assert looks(setup.ledger, row, end) == before
    if at.is_dir():
        at.rmdir()
    else:
        at.unlink()
    (d / "worker.json").write_text(json.dumps({"id": "abc123", "room": "kitchen"}))
    at.write_text(LIST)                                                              # a list of its own there: the two texts it goes in, and no other
    now = looks(setup.ledger, row, end)
    assert [a == b for a, b in zip(now, before, strict=True)] == [False, False, False, True, True, False]


def test_a_room_with_peoples_worker_that_wrote_one_unasked_is_told_and_read_as_ever(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Set the menu in type."}))
    d = Path(out["staging"])
    (d / "REPORT.md").write_text("The menu is set\n")
    (d / "CHOICES.md").write_text(LIST)
    (d / "exit.json").write_text(json.dumps(CLEAN))
    _, got = go(p.y.workers.complete(out["id"]), p.y.tool_worker("family-room", {"action": "report", "id": out["id"]}))
    (msg,) = p.y.workers.waiting["family-room"]
    assert "wrote down" not in msg.text and msg.text.endswith(WHOLE.replace("abc123", out["id"])) and got["ok"] and "choices" not in got
    assert got["text"] == "The menu is set\n" and LIST not in json.dumps(got)


def test_a_run_whose_last_message_is_exactly_no_reply_stays_quiet_with_a_list_beside_it(setup):  # noqa: F811
    s, w = setup, setup.make({"r": Busy()})
    for wid in ("quiet1", "quiet2"):
        unlisted(s, wid, 60, exit={**CLEAN, "ended": round(time.time() - 1, 3)})
        (s.tmp / "workers" / wid / "stdout.jsonl").write_text(json.dumps({"type": "result", "result": words.NO_REPLY}) + "\n")
    (s.tmp / "workers" / "quiet2" / "CHOICES.md").write_text(LIST)
    for wid in ("quiet1", "quiet2"):
        asyncio.run(w.complete(wid))
        assert (s.ledger.worker_get(wid)["relay"], s.ledger.worker_get(wid)["relay_note"]) == ("skipped", "the worker answered NO_REPLY")
    plain, listed = (t for _, t, _, _ in s.chan.settled)
    assert not w.waiting.get("r") and s.ledger.inbound_get("relay-quiet2") is None and listed == plain.replace("quiet1", "quiet2")
