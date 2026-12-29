"""Checks that a deploy's recall check (memory.controls, deploy.recalled) never reads a slow memory search as a missing memory: a control whose meaning
search ran out of time is asked again, twice as long each time, inside the check's own time, and so, after a pause, is one asked while yerk-index was down or
still loading; one that never got an answer is late, said apart from one that is gone, and holds the deploy as that does. The searches and their clock are
stand-ins, and so is the wall; no test waits."""
from __future__ import annotations

import io
import json
import os
import subprocess
import time

import pytest
import test_deploy as td

from yerk_ai import cli, deploy, memory, words

NEVER = float("inf")
UP, TOLD = f"{words.PLAIN} the box was too busy to tell", f"{words.PLAIN} the same deploy may be asked again"
DOWN = f"{words.PLAIN} the memory index was not running"


class Memory:
    """Thirteen controls and their index, on a clock that only a search moves. `needs`: the seconds the meaning half takes for a control the exact half
    does not find (NEVER: it never answers); `gone`: those no half finds; `exact`: the seconds an exact search takes, past its deadline a timeout; `down`: each
    span, in seconds of the check, in which yerk-index is not there to ask, so that its answer is that and comes at once."""
    def __init__(self, tmp_path, needs=(), gone=(), exact=0.1, late="index-timeout", down=()):
        self.s = memory.settings(tmp_path / "private", tmp_path / "state", {"timezone": "UTC"})
        self.s.index_db.parent.mkdir(parents=True)
        self.s.index_db.write_text("")                                  # there; the stand-in never opens it
        self.qfile = tmp_path / "questions.json"
        self.qfile.write_text(json.dumps({"questions": [{"id": f"c-{i}", "q": f"where is thing {i}", "answer_tokens": [f"thing{i}"], "control": True} for i in range(13)]}))
        self.needs, self.gone, self.exact, self.late, self.now, self.asked = dict(needs), set(gone), exact, late, 1000.0, []
        self.down, self.slept = down, []

    def find(self, _s, query, k, deadline_s=5.0, wide=True, wait=5.0):
        cid, began = "c-" + query.rsplit(" ", 1)[1], self.now
        self.asked.append((cid, wide, wait if wide else None, round(self.now - 1000.0, 3)))
        assert len(self.asked) < 500, "asked again and again with no pause"
        if self.exact > deadline_s:
            self.now += deadline_s
            return {"ok": False, "status": "timeout", "error": "the index was busy"}
        self.now = began + self.exact
        state, found = "off", cid not in self.needs and cid not in self.gone
        if wide and any(a <= began - 1000.0 < b for a, b in self.down):
            state = "no-index"
        elif wide:
            in_time = self.needs.get(cid, 0.2) <= wait
            self.now = began + (max(self.exact, self.needs.get(cid, 0.2)) if in_time else wait + memory.ASIDE_MORE)
            state, found = ("ok", cid not in self.gone) if in_time else (self.late, found)
        return {"ok": True, "status": "ok", "meaning": state, "hits": [{"path": "/x/notes.md", "text": f"thing{cid[2:]}" if found else "else"}]}

    def sleep(self, s):
        self.slept.append(s)
        self.now += s

    def controls(self):
        return memory.controls(self.s, self.qfile, find=self.find, clock=lambda: self.now, sleep=self.sleep)

    def waits(self, cid):
        """How long the meaning half was given each time `cid` was asked of it."""
        return [w for c, wide, w, _ in self.asked if c == cid and wide]


@pytest.mark.parametrize("late", sorted(memory.SLOW))
def test_a_meaning_search_that_answers_at_the_second_asking_is_a_hit_and_no_found_one_is_asked_twice(tmp_path, late):
    m = Memory(tmp_path, needs={"c-3": 8.0, "c-5": 0.5, "c-9": 30.0}, late=late)
    assert m.controls() == {"of": 13, "hit": 13, "meaning": ["c-3", "c-5", "c-9"], "missed": [], "none": ""}
    assert (m.waits("c-3"), m.waits("c-5"), m.waits("c-9")) == ([5.0, 10.0], [5.0], [5.0, 10.0, 20.0, 40.0])
    assert sum(not wide for _, wide, _, _ in m.asked) == 13 and len(m.asked) == 13 + 2 + 1 + 4                  # each once by the exact half
    assert deploy.recalled(m.controls()) == (True, [f"{words.DONE} recall: 13 of 13 hit (3 by meaning)"])


def test_one_that_never_answers_is_late_and_holds_the_deploy_with_words_of_its_own(tmp_path):
    """Asked again and again, each time with longer, to the end of its time: apart from a miss on the card, holding all the same, and an older deploy,
    which reads the missed alone, holds on it too."""
    m = Memory(tmp_path, needs={"c-5": NEVER, "c-6": NEVER})
    r = m.controls()
    assert r == {"of": 13, "hit": 11, "meaning": [], "missed": ["c-5", "c-6"], "late": ["c-5", "c-6"], "none": ""}
    for cid in ("c-5", "c-6"):
        assert m.waits(cid)[:3] == [5.0, 10.0, 20.0] and m.waits(cid) == sorted(set(m.waits(cid)))
    assert m.now - 1000.0 <= memory.CONTROLS_WAIT
    assert deploy.recalled(r) == (False, [f"{words.PLAIN} recall: 11 of 13 hit", f"{words.PLAIN} no answer in time: c-5, c-6", UP, TOLD])


def test_a_real_miss_is_asked_once_more_and_reads_as_before(tmp_path):
    m = Memory(tmp_path, gone={"c-5"})
    assert m.controls() == {"of": 13, "hit": 12, "meaning": [], "missed": ["c-5"], "none": ""} and m.waits("c-5") == [5.0]
    assert deploy.recalled(m.controls()) == (False, [f"{words.PLAIN} recall: 12 of 13 hit", f"{words.PLAIN} missed: c-5"])


def test_an_index_that_comes_up_while_it_is_asked_for_is_waited_for_and_each_control_found_in_it(tmp_path):
    """A deploy restarts yerk-index, which loads for some twenty seconds; one asked right after it found no index, counted each fact only the meaning half finds as
    gone, and was refused. No index is no answer: one of them is asked again every two seconds, and the others once it is there."""
    m = Memory(tmp_path, needs={"c-3": 0.5, "c-5": 0.5, "c-9": 0.5}, down=[(0, 20.0)])
    assert m.controls() == {"of": 13, "hit": 13, "meaning": ["c-3", "c-5", "c-9"], "missed": [], "none": ""}
    assert set(m.slept) == {memory.BENCH_LOOK} == {2.0} and 20.0 <= m.now - 1000.0 < 26.0
    assert len(m.waits("c-3")) == len(m.slept) + 1 and m.waits("c-5") == m.waits("c-9") == [5.0, 5.0]       # one looks for it, for all of them
    assert deploy.recalled(Memory(tmp_path / "b", needs={"c-3": 0.5}, down=[(0, 20.0)]).controls()) == (True, [f"{words.DONE} recall: 13 of 13 hit (1 by meaning)"])


def test_an_index_that_never_comes_up_holds_the_deploy_and_no_fact_is_said_to_be_gone(tmp_path):
    """Asked for to the end of the check's time, with a pause before each look: refused as ever, an older deploy too, which reads the missed alone."""
    m = Memory(tmp_path, needs={"c-5": 0.5, "c-6": 0.5}, down=[(0, NEVER)])
    r = m.controls()
    assert r == {"of": 13, "hit": 11, "meaning": [], "missed": ["c-5", "c-6"], "late": ["c-5", "c-6"], "away": ["c-5", "c-6"], "none": ""}
    assert 140.0 < m.now - 1000.0 <= memory.CONTROLS_WAIT and set(m.slept) == {2.0} and len(m.waits("c-5")) == len(m.slept) + 1 <= 76
    held, lines = deploy.recalled(r)
    assert not held and lines == [f"{words.PLAIN} recall: 11 of 13 hit", f"{words.PLAIN} no answer in time: c-5, c-6", DOWN, TOLD]
    assert not any("missed" in x or "busy" in x for x in lines) and all(words.width(x) <= words.PHONE for x in lines)


def test_a_fact_an_index_that_is_up_has_lost_is_missed_and_so_is_one_an_index_that_came_up_has_not_got(tmp_path):
    m = Memory(tmp_path / "up", gone={"c-5"})
    assert m.controls() == {"of": 13, "hit": 12, "meaning": [], "missed": ["c-5"], "none": ""} and m.slept == []
    m = Memory(tmp_path / "came", needs={"c-3": 0.5}, gone={"c-5"}, down=[(0, 20.0)])
    r = m.controls()
    assert (r["missed"], r["meaning"], "late" in r, "away" in r) == (["c-5"], ["c-3"], False, False)
    assert deploy.recalled(r)[1][-1] == f"{words.PLAIN} missed: c-5"


def test_an_index_that_goes_away_and_comes_back_and_is_slow_at_first_is_asked_to_its_answer(tmp_path):
    """Away again between two asks, slow once it is back, and one control it is too slow for to the end: each is said as what it was."""
    m = Memory(tmp_path / "a", needs={"c-3": 8.0, "c-5": 0.5}, down=[(0, 10.0), (17.0, 30.0)])
    r = m.controls()
    assert r["missed"] == [] and r["meaning"] == ["c-3", "c-5"] and set(m.slept) == {2.0}
    m = Memory(tmp_path / "b", needs={"c-2": NEVER, "c-5": 0.5}, down=[(140.0, NEVER)])
    m.needs["c-9"] = NEVER
    r = m.controls()
    assert r["missed"] == r["late"] == ["c-2", "c-9"] and r["meaning"] == ["c-5"] and m.now - 1000.0 <= memory.CONTROLS_WAIT


def test_a_card_with_a_late_one_and_one_the_index_was_away_for_says_why_of_each(tmp_path):
    lines = deploy.recalled({"of": 13, "hit": 10, "meaning": [], "missed": ["c-2", "c-5", "c-7"], "late": ["c-2", "c-5"], "away": ["c-5"], "none": ""})[1]
    assert lines == [f"{words.PLAIN} recall: 10 of 13 hit", f"{words.PLAIN} missed: c-7", f"{words.PLAIN} no answer in time: c-2", UP,
                     f"{words.PLAIN} no answer in time: c-5", DOWN]


def test_a_walled_check_sees_an_index_that_started_after_it_did(tmp_path, monkeypatch):
    """Behind the wall no process of the box is seen, and the deploy's word (YERK_INDEX_SEEN) names the index that ran as the check began. One that started since is
    known by what it wrote since: its pid without a port as it loads, then its port. What an index that is gone had written before is no word that it lives."""
    s = memory.settings(tmp_path / "private", tmp_path / "state", {"timezone": "UTC"})
    s.root.mkdir(parents=True)
    (s.root / "notes.md").write_text("the kettle is in the hall\n")
    memory.memindex.Index(s.index_db, s.scope).sync()
    (qfile := tmp_path / "q.json").write_text(json.dumps({"questions": [{"id": "c-1", "q": "where is the stove", "answer_tokens": ["kettle"], "control": True}]}))
    monkeypatch.setattr(memory, "process_runs", lambda pid: False)
    monkeypatch.setenv(memory.INDEX_SEEN, "4242")
    clock, asked, looks = [0.0], [], iter(range(400))                   # each look at the clock counted: never a loop without an end

    def writes(pid, at, **more):
        s.index_status.write_text(json.dumps({"pid": pid, "at": at, **more}))
    writes(4243, time.time() - 5, port=1, embeddings={"key": True, "vectors": 3})        # the last one's, gone in a restart

    def sleep(sec):
        clock[0] += sec
        if clock[0] == 6.0:
            writes(4244, time.time() + 5)
        if clock[0] == 20.0:
            writes(4244, time.time() + 6, port=2, embeddings={"key": True, "vectors": 3})

    def found(req, timeout):
        asked.append((clock[0], req.full_url))
        return io.BytesIO(json.dumps({"ok": True, "hits": []}).encode())
    monkeypatch.setattr("urllib.request.urlopen", found)
    r = memory.controls(s, qfile, clock=lambda: clock[next(looks) * 0], sleep=sleep)
    assert asked == [(20.0, "http://127.0.0.1:2/search")] and r["missed"] == ["c-1"] and "away" not in r        # asked at last, and it has it not


@pytest.mark.parametrize("state", ["provider-error", "failure", "no-key", "empty"])
def test_a_meaning_half_that_is_not_there_or_broke_is_no_slow_one(tmp_path, state):
    """What asking again with longer would not mend reads as it did: missed, asked of that half once."""
    m = Memory(tmp_path, needs={"c-5": NEVER}, late=state)
    assert m.controls()["missed"] == ["c-5"] and "late" not in m.controls() and m.waits("c-5") == [5.0, 5.0]


def test_a_miss_and_a_late_one_at_once_are_each_said_as_what_they_are(tmp_path):
    """One that answers late and has not got it is a miss, however long it took; with one gone, nothing says the same deploy would do."""
    m = Memory(tmp_path, needs={"c-2": NEVER, "c-7": 8.0, "c-8": 8.0}, gone={"c-5", "c-7"})
    r = m.controls()
    assert (r["hit"], r["meaning"], r["missed"], r["late"]) == (10, ["c-8"], ["c-2", "c-5", "c-7"], ["c-2"])
    held, lines = deploy.recalled(r)
    assert not held and lines == [f"{words.PLAIN} recall: 10 of 13 hit (1 by meaning)", f"{words.PLAIN} missed: c-5, c-7",
                                  f"{words.PLAIN} no answer in time: c-2", UP]
    assert all(words.width(x) <= words.PHONE for x in [*lines, TOLD])


@pytest.mark.parametrize("needs, exact", [({f"c-{i}": NEVER for i in range(13)}, 0.1), ({"c-5": NEVER}, 9.0), ({}, 31.0), ({"c-1": 60.0, "c-2": 60.0, "c-3": 60.0}, 0.1)],
                         ids=["all-slow", "exact-slow", "exact-late", "a-minute-each"])
def test_the_check_never_asks_past_its_own_time_whatever_is_slow(tmp_path, needs, exact):
    """150 seconds of the 180 a deploy gives the whole of it, so it always has its answer to print: no search begins that could run past them, and one there
    was no time to ask is late, never missed. The deploy's own limit stays where it was."""
    m = Memory(tmp_path, needs=needs, exact=exact)
    r = m.controls()
    assert m.now - 1000.0 <= memory.CONTROLS_WAIT == 150.0 and m.asked[-1][3] < 150.0
    assert r["missed"] == r.get("late", []) and len(r["missed"]) + r["hit"] == 13 and r["missed"] != []
    given = []
    deploy.recall_check(tmp_path, tmp_path, tmp_path, go=lambda argv, **k: given.append(k["timeout"]) or subprocess.CompletedProcess(argv, 0, "{}\n", ""))
    assert given == [180]


def test_the_search_itself_says_its_meaning_half_ran_out_of_time_by_a_word_the_check_reads(tmp_path, monkeypatch):
    """`ranked`, asked as the check asks it, over a real index: a meaning half out past its time, or that says so, is one of SLOW; the check's own time is
    what it is given."""
    s = memory.settings(tmp_path / "private", tmp_path / "state", {"timezone": "UTC"})
    s.root.mkdir(parents=True)
    (s.root / "notes.md").write_text("the kettle is in the hall\n")
    memory.memindex.Index(s.index_db, s.scope).sync()
    (qfile := tmp_path / "q.json").write_text(json.dumps({"questions": [{"id": "c-1", "q": "where is the stove", "answer_tokens": ["stove"], "control": True}]}))
    waits, clock = [], [0.0]

    def slow(_s, _query, pool=0, deadline_s=0.0):
        waits.append(deadline_s)
        clock[0] += deadline_s
        return "index-timeout", []
    monkeypatch.setattr(memory, "meaning", slow)
    assert memory.controls(s, qfile, clock=lambda: clock[0])["late"] == ["c-1"] and waits[:3] == [5.0, 10.0, 20.0] and clock[0] <= memory.CONTROLS_WAIT
    monkeypatch.setattr(memory, "aside", lambda ask, late: lambda until: late)
    assert memory.ranked(s, "where is the stove")["meaning"] in memory.SLOW < memory.AWAY


def test_a_deploy_with_the_index_away_to_the_end_restarts_nothing_and_says_so(tmp_path, capsys):
    tree, ids = td.repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = td.layer(tmp_path, tree, tests=["tests/test_x.py"])
    f, answers = td.Fake(tree), [Memory(tmp_path / "a", needs={"c-5": 0.5}, down=[(0, NEVER)]).controls(), Memory(tmp_path / "b", needs={"c-5": 0.5}, down=[(0, 20.0)]).controls()]

    def go():
        return deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=td.nap, wall=f.wall, check=lambda *a: answers.pop(0))
    assert go() == 1 and f.restarts == [] and td.where(tree) == ("main", ids[0]) and td.rows(state)[-1][3] == "recall failed"
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.DONE} fast tests passed", f"{words.PLAIN} recall: 12 of 13 hit",
                                                    f"{words.PLAIN} no answer in time: c-5", DOWN, TOLD]
    assert go() == 0 and f.restarts == [ids[1]]


def test_the_controls_are_told_the_index_that_runs_as_they_start_and_not_the_one_that_ran_as_the_checks_did(tmp_path, monkeypatch):
    """The fast tests take their time, and yerk-index may be restarted in it: the pid a walled check goes by is looked up again before the controls' check."""
    tree, _ = td.repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = td.layer(tmp_path, tree)
    (status := state / "memory" / "index.json").parent.mkdir()
    status.write_text(json.dumps({"pid": 4242}))
    monkeypatch.setattr(deploy.scope, "runs", lambda pid: pid in up)
    monkeypatch.delenv(memory.INDEX_SEEN, raising=False)
    up, seen = {4242}, []

    def go(argv, **k):
        seen.append(os.environ.get(memory.INDEX_SEEN))
        up.clear()
        up.add(4243)
        status.write_text(json.dumps({"pid": 4243}))
        return subprocess.CompletedProcess(argv, 0, "", "")

    def check(*a):
        seen.append(os.environ.get(memory.INDEX_SEEN))
        return {"of": 1, "hit": 1, "meaning": [], "missed": [], "none": ""}
    assert deploy.step(tree, priv, state, {"tests": ["tests/test_x.py"]}, go, check)[0] == "" and seen == ["4242", "4243"] and memory.INDEX_SEEN not in os.environ


def test_a_deploy_with_a_late_one_restarts_nothing_and_the_same_deploy_asked_again_goes(tmp_path, capsys):
    tree, ids = td.repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = td.layer(tmp_path, tree, tests=["tests/test_x.py"])
    f, answers = td.Fake(tree), [Memory(tmp_path / "a", needs={"c-5": NEVER}).controls(), Memory(tmp_path / "b", needs={"c-5": 8.0}).controls()]

    def go():
        return deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=td.nap, wall=f.wall, check=lambda *a: answers.pop(0))
    assert go() == 1 and f.restarts == [] and td.where(tree) == ("main", ids[0])
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.DONE} fast tests passed", f"{words.PLAIN} recall: 12 of 13 hit",
                                                    f"{words.PLAIN} no answer in time: c-5", UP, TOLD]
    assert go() == 0 and f.restarts == [ids[1]] and f"{words.DONE} recall: 13 of 13 hit (1 by meaning)" in capsys.readouterr().out
    assert [r[3] for r in td.rows(state)] == ["recall failed", "proven"]


def test_the_command_the_deploy_runs_prints_the_late_ones_and_ends_as_on_a_miss(tmp_path, capsys, monkeypatch):
    m = Memory(tmp_path, needs={"c-5": NEVER})
    monkeypatch.setattr(memory, "controls", lambda s, qfile, k, real=memory.controls: real(m.s, m.qfile, k, m.find, lambda: m.now))
    (tmp_path / "private").mkdir()
    assert cli.main(["recall-bench", "--controls", "--private", str(tmp_path / "private"), "--state", str(tmp_path / "state")]) == 2
    out = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert out["late"] == ["c-5"] and out["missed"] == ["c-5"]
