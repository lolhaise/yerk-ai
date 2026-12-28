"""Checks when a deploy asks the memory its questions. The recall bench, the fixed questions that score the memory's search, takes
four minutes of a deploy on an install's index, so the budget test leaves it out where the newest run of it rested on all that this
one would: the code that searches, the lock file, the memory's settings, the questions and the numbers it is held to
(memory.rests_on, which each run writes in its row). Where any of that moved, or cannot be told, it is asked as before. Everything
here is made up: the checkouts, the private layer, its questions, its index and its runs."""
import contextlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from yerk_ai import cli, config, deploy, memindex, memory
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, load_toml

import test_budget
from test_deploy import on_paper
from test_memory_measured import bench_args, serving
from test_recall_twelve import bench_layer, halves

OTHER = "0123456789ab"          # what a run on other code said
EVENING = (datetime.now(timezone.utc) - timedelta(days=1)).replace(hour=23, minute=0, second=0).isoformat(timespec="seconds")   # yesterday's, in UTC


def made(tmp_path: Path) -> tuple[Path, Path, Path]:
    """What a bench rests on, in folders of the test's own: the live checkout's part of it (test_deploy.on_paper) with its budgets.toml and
    a module no search loads, a private layer whose [deploy] names that checkout, with three question files, and a state folder."""
    tree, priv, state = on_paper(tmp_path)
    for name in ("budgets.toml", "yerk_ai/daemon.py"):
        shutil.copy(REPO / name, tree / name)
    return tree, priv, state


def rests(tree: Path, priv: Path, state: Path, **kw) -> str:
    return memory.rests_on(tree, memory.settings(priv, state), **kw)


def run_of(runs: str | None, days: float = 1.0, top_k: int = 8, **kw) -> dict:
    """A row of the series, `days` old, with what it rested on; None: a row from before a run said so."""
    at = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    return {"at": at, "k": 6, "questions": 10, "top_k": top_k, "blind": [], "kinds": {"recall": {"questions": 10, "top_k": top_k}},
            **({} if runs is None else {"runs": runs}), **kw}


def two_kinds(top_k: int) -> dict:
    """A row's kinds, the recall kind where it was and the self kind at `top_k` (of more questions than any note in budgets.toml names)."""
    return {"recall": {"questions": 10, "top_k": 8}, "self": {"questions": 1000, "top_k": top_k}}


def deployed(monkeypatch, tree: Path, priv: Path, state: Path, rows: list[dict], **now) -> tuple[bool, str]:
    """The budget test as a deploy of `tree` onto that install runs it, the series `rows`, a stand-in in the bench's place (`now`, its
    row's own): whether the bench was asked, and the reason the test was skipped."""
    s, asked = memory.settings(priv, state), []
    serving(s)                                       # a yerk-index that searches by meaning
    s.index_db.touch()
    (s.index_db.parent / "recall-bench.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    monkeypatch.setenv("YERK_PRIVATE", str(priv))
    monkeypatch.setenv("YERK_STATE", str(state))
    monkeypatch.setattr(config, "REPO", tree)
    monkeypatch.setattr(memory, "bench", lambda s: asked.append(s) or {"ok": True, "away": [], **run_of(None, **now)})
    why = ""
    try:
        with contextlib.suppress(OSError, ValueError, KeyError):           # a budgets.toml that does not read: the test fails on it, as before
            test_budget.test_the_real_index_holds_the_recall_bench_ratchet()
    except pytest.skip.Exception as e:
        why = str(e)
    return bool(asked), why


@pytest.mark.parametrize("where, old, new, same", [
    ("tree/yerk_ai/memory.py", "\nKEEP = 1 ", "\nKEEP = 2 ", False),
    ("private/evals/recall-questions.json", '"q": "', '"q": "And ', False),
    ("private/evals/self-questions.json", '"q": "', '"q": "And ', False),
    ("private/evals/episodic-questions.json", None, None, False),
    ("tree/budgets.toml", "\nslack = 1\ndrops = [\n", "\nslack = 2\ndrops = [\n", False),
    ("tree/budgets.toml", "\nslack = 1\ndrops = [\n", '\nslack = 1\ndrops = [\n    "2026-12-17: 104 to 101, made up",\n', False),
    ("private/yerkd.toml", "[deploy]\n", "[memory]\nrecall_chars = 3000\n\n[deploy]\n", False),
    ("tree/yerk_ai/memory.py", "\nKEEP = 1 ", "\n# a comment, and every line under it moved\nKEEP = 1 ", True),
    ("tree/yerk_ai/daemon.py", "\nimport asyncio\n", "\nimport asyncio\nMOVED = 1\n", True),
    ("private/evals/old-questions.json", None, '{"questions": []}', True),
    ("tree/budgets.toml", "\n[recall]\n", "\n[recall]\n# a comment\n", True),
    ("tree/budgets.toml", "\n[files]\n", "\n[files]\nmoved = 1\n", True)],
    ids=["a-line-of-the-search", "a-question", "a-question-of-another-kind", "a-kind-gone", "slack", "a-dated-note", "a-memory-setting", "a-comment",
         "another-module", "a-question-file-nobody-reads", "a-comment-over-the-slack", "another-budget"])
def test_what_a_bench_rests_on_moves_with_the_search_the_questions_and_what_it_is_held_to_alone(tmp_path, where, old, new, same):
    made_up, f = made(tmp_path), tmp_path / where
    was = rests(*made_up)
    assert re.fullmatch(r"[0-9a-f]{12}", was)
    if old is None:
        f.unlink() if new is None else f.write_text(new)
    else:
        assert old in (text := f.read_text())
        f.write_text(text.replace(old, new, 1))
        assert f.suffix != ".toml" or load_toml(f)
    now = rests(*made_up)
    assert re.fullmatch(r"[0-9a-f]{12}", now) and (now == was) == same


def test_a_run_of_other_questions_or_of_three_hits_rests_on_something_else(tmp_path):
    """A row of a run by hand (`--questions FILE`, `-k 3`) is in the same series, and it is no answer about the install's own bench."""
    made_up = made(tmp_path)
    (other := tmp_path / "other" / "recall-questions.json").parent.mkdir()
    other.write_text('{"questions": []}')
    assert len({rests(*made_up), rests(*made_up, k=3), rests(*made_up, questions=other)}) == 3
    shutil.copytree(tmp_path / "private" / "evals", tmp_path / "copied")
    assert rests(*made_up, questions=tmp_path / "copied" / "recall-questions.json") == rests(*made_up)          # the same questions by another path


@pytest.mark.parametrize("where, text", [
    ("private/evals/recall-questions.json", ""), ("private/evals/self-questions.json", ""), ("tree/budgets.toml", None), ("tree/budgets.toml", "[recall\n"),
    ("tree/budgets.toml", "[files]\nchars = 1\n"), ("tree/yerk_ai/memory.py", None), ("tree/yerk_ai/lessons.py", "def f(:\n"), ("tree/uv.lock", None)],
    ids=["the-questions", "another-kinds", "no-budgets", "budgets-that-do-not-parse", "nothing-to-hold-it-to", "a-module-gone",
         "a-module-that-does-not-parse", "no-lock"])
def test_what_does_not_read_is_never_the_same_as_any_run_so_the_bench_is_asked(tmp_path, monkeypatch, where, text):
    """Not the same as a run that could not tell either: its row says "" too."""
    made_up, f, real = made(tmp_path), tmp_path / where, Path.read_bytes

    def refused(p: Path) -> bytes:       # there, and it does not read: said here, since a test run as root reads every file
        if p == f:
            raise PermissionError(13, "made up", str(p))
        return real(p)
    if text is None:
        f.unlink()
    elif text:
        f.write_text(text)
    else:
        monkeypatch.setattr(Path, "read_bytes", refused)
    assert rests(*made_up) == ""
    assert deployed(monkeypatch, *made_up, [run_of("")]) == (True, "")


@pytest.mark.parametrize("rows, asked", [
    (lambda same: [run_of(None, 9), run_of(OTHER, 8), run_of(same, at=EVENING)], False),
    (lambda same: [run_of(same, 7.9)], False),
    (lambda same: [run_of(same, 2), run_of(OTHER)], True),
    (lambda same: [run_of(same, 2), run_of(None)], True),
    (lambda same: [run_of(same, 9)], True),
    (lambda same: [run_of(same, -1)], True),
    (lambda same: [*[run_of(same, 3)] * 4, run_of(same, top_k=5)], True),
    (lambda same: [*[run_of(same, 3, kinds=two_kinds(900))] * 4, run_of(same, kinds=two_kinds(500))], True),
    (lambda same: [run_of(same, blind=["ctrl-units"])], True)],
    ids=["the-same", "the-weekly-run-and-a-day", "other-code", "a-row-that-says-nothing", "nine-days-old", "a-day-to-come", "a-drop",
         "a-drop-of-one-kind", "a-control-missed"])
def test_a_deploy_asks_the_memory_its_questions_unless_the_newest_run_answers_for_it(tmp_path, monkeypatch, rows, asked):
    """The whole rule: the newest row rested on the very same, is eight days old at most, missed no control and is no drop. The reason says
    the day of the run gone by, as the install's own clock has it."""
    made_up = made(tmp_path)
    (f := tmp_path / "private" / "yerkd.toml").write_text(f.read_text() + '\n[memory]\ntimezone = "Pacific/Kiritimati"\n')       # 14 hours ahead of UTC
    series = rows(rests(*made_up))
    got, why = deployed(monkeypatch, *made_up, series)
    day = (datetime.fromisoformat(series[-1]["at"]) + timedelta(hours=14)).strftime("%Y-%m-%d")
    assert got == asked and (why == "" if asked else f"the run of {day} " in why), why


def test_a_run_whose_drop_the_targets_own_note_names_holds_and_is_gone_by(tmp_path, monkeypatch):
    made_up = made(tmp_path)
    (f := tmp_path / "tree" / "budgets.toml").write_text(f.read_text().replace("\ndrops = [\n", '\ndrops = [\n    "2026-12-17: 8 to 5, made up",\n', 1))
    series = [*[run_of(OTHER, 3)] * 4, run_of(rests(*made_up), top_k=5)]
    assert deployed(monkeypatch, *made_up, series)[0] is False


@pytest.mark.parametrize("runs, held", [
    ('{"ok": True, "away": [], "kinds": {"recall": {"top_k": 5}}}', True), ('{"ok": True, "away": [], "kinds": {"recall": {"top_k": 4}}}', True),
    ('{"ok": True, "away": [], "kinds": {"recall": {"top_k": 6}}}', False), ('{"ok": True, "away": [], "kinds": {"self": {"top_k": 5}}}', False),
    ('{"ok": True, "away": ["q1"], "kinds": {"recall": {"top_k": 5}}}', False), ('{"ok": False, "status": "timeout"}', False), ("1 / 0", False), (None, False)],
    ids=["the-index-made-it", "this-code-scores-higher", "this-code-scores-lower", "another-kind", "its-meaning-half-was-away", "its-bench-did-not-finish",
         "its-code-broke", "no-copy-of-it"])
def test_a_drop_the_running_commit_shares_on_this_index_stops_no_deploy_and_a_lower_score_does(tmp_path, monkeypatch, runs, held):
    """The runs before read 8 and this code reads 5. The commit that runs now is asked by its own code, in the copy the deploy keeps of it."""
    tree, priv, state = made(tmp_path)
    if runs:
        (code := tree.with_name(f"{tree.name}{deploy.RUNNING}") / "yerk_ai").mkdir(parents=True)
        (code / "__init__.py").touch()
        (code / "memory.py").write_text(f"def settings(private, state):\n    return [private.name, state.name]\n\n\n"
                                        f"def bench(s):\n    assert s == {[priv.name, state.name]}\n    return {runs}\n")
    with contextlib.nullcontext() if held else pytest.raises(AssertionError, match="top 6 fell to 5 of 10 from 8 in the 4 runs before"):
        assert deployed(monkeypatch, tree, priv, state, [run_of(OTHER, 3)] * 4, top_k=5) == (True, "")


def test_a_deploy_goes_by_the_code_it_would_put_live_never_by_the_live_checkouts(tmp_path, monkeypatch):
    """Two checkouts: the live one, which the newest run was asked of, and the deploy's copy of its target, whose search moved."""
    live, priv, state = made(tmp_path)
    shutil.copytree(live, target := tmp_path / "target")
    (f := target / "yerk_ai" / "memory.py").write_text(f.read_text().replace("\nKEEP = 1 ", "\nKEEP = 2 ", 1))
    old, new = rests(live, priv, state), rests(target, priv, state)
    assert old != new and load_toml(priv / "yerkd.toml")["deploy"]["tree"] == str(live)
    assert deployed(monkeypatch, target, priv, state, [run_of(old)]) == (True, "")                  # the live code was asked, this code never
    assert deployed(monkeypatch, target, priv, state, [run_of(new)])[0] is False                    # this very code was, whatever runs live


def test_each_run_says_what_it_rested_on_as_it_began_and_a_run_left_on_keywords_keeps_no_row(tmp_path, monkeypatch):
    s, rows, qfile = bench_layer(tmp_path)
    halves(monkeypatch, rows[:4], rows[4:24])
    args, series, real = bench_args(s, tmp_path, qfile), tmp_path / "state" / "memory" / "recall-bench.jsonl", memory.bench
    was = memory.rests_on(REPO, s)                   # the install's own: no --questions and no -k
    assert re.fullmatch(r"[0-9a-f]{12}", was) and cli.main(args) == 0
    assert json.loads(series.read_text())["runs"] == was
    assert cli.main([*args, "-k", "3"]) == 0 and json.loads(series.read_text().splitlines()[-1])["runs"] not in ("", was)

    def meanwhile(*a, **kw):                         # a question changed while the run was on
        r = real(*a, **kw)
        qfile.write_text(qfile.read_text().replace('"q1"', '"q1b"'))
        return r
    monkeypatch.setattr(memory, "bench", meanwhile)
    assert cli.main(args) == 0 and json.loads(series.read_text().splitlines()[-1])["runs"] == was != memory.rests_on(REPO, s)
    kept = series.read_bytes()
    monkeypatch.setattr(memory, "bench", lambda *a, **kw: {**real(*a, **kw), "away": ["q2"]})
    assert cli.main(args) == 5 and series.read_bytes() == kept


def test_the_bench_loads_no_module_of_the_package_but_those_its_row_answers_for(tmp_path):
    """A search that came to load a module memory.rests_on does not read could change with no deploy asking the bench."""
    code = ("import sys; from pathlib import Path; from yerk_ai import memindex, memory; s = memory.settings(*map(Path, sys.argv[1:])); "
            "memindex.Index(s.index_db, s.scope).sync(); r = memory.bench(s, days=True); "
            "print(r['top_k'], *(m for m in sys.modules if m.startswith('yerk_ai.')))")
    said = subprocess.run([sys.executable, "-c", code, str(EXAMPLE_PRIVATE), str(tmp_path)], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    assert int(said[0]) >= 6 and {m.removeprefix("yerk_ai.") for m in said[1:]} <= {*memindex.WHOLE, *memindex.PARTS}
