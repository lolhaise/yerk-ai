"""Checks how the gates read one tool call: its shell line once, and each path once, however many of the gates ask (gates.one_call). What is counted
is the reads themselves, never a time. Nothing outlives the call: a link that leads elsewhere by the next one is read as it leads then, and no word of
a line stays behind. A line that can write no file has no path looked up at all; and what the quicker readings say of a line or a path is held to the
plain ones, a look at each character and os.path.realpath. Folders, rooms and lines are made up."""
from __future__ import annotations

import itertools
import os
import random
import sys
from collections import Counter

import pytest
from test_gates import call, setup

from yerk_ai import gates, unwrap
from yerk_ai.lifted import shellguard

READS = ("ls -la notes", "cat a.md | grep -n plan | head -5", "git log --oneline -3 && git status", "echo done; wc -l a.md")
WRITES = ("cp a.md b.md && sed -n 1,5p a.md > c.md", "for f in a b; do tee $f.md < a.md; done", "python3 -c \"open('x', 'w')\"", "xargs rm -f < list")


@pytest.fixture
def desk(tmp_path):
    """A worker's folder with its gate files, a private folder and a room with people's own files."""
    (private := tmp_path / "private").mkdir()
    (theirs := tmp_path / "rooms" / "fam" / "work").mkdir(parents=True)
    (folder := tmp_path / "workers" / "w1").mkdir(parents=True)
    for f in (*(private / n for n in gates.RESTART_FILES), *(folder / n for n in gates.GATE_FILES), theirs / "list.md", folder / "a.md"):
        f.write_text("x")
    spec = {"gate": {"private": str(private), "trash": ["trash"], "people_paths": {"fam": [str(theirs.parent), str(tmp_path / "layer")]}}, "ground": str(folder)}

    def ask(command: str, tool: str = "Bash"):
        ti = {"command": command} if tool == "Bash" else {"file_path": command}
        said = gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec).get("hookSpecificOutput", {})
        return said.get("permissionDecisionReason", "")
    ask.folder, ask.private, ask.theirs = folder, private, theirs
    return ask


@pytest.fixture
def looks(monkeypatch):
    """Each path the gates' own code looks up on disk, how often, by os.lstat, which os.path.realpath asks for each folder on its way too."""
    seen, real = Counter(), os.lstat

    def lstat(path, *a, **k):
        f = sys._getframe(1)
        while f and f.f_code.co_filename.endswith("posixpath.py"):
            f = f.f_back
        if f and f.f_code.co_filename == gates.__file__:
            seen[str(path)] += 1
        return real(path, *a, **k)
    monkeypatch.setattr(os, "lstat", lstat)
    return seen


def counted(monkeypatch):
    """How often a line is read: by the shell's own rules (unwrap.read) and as it is written (shellguard.parted)."""
    n = Counter()
    for m, name in ((unwrap, "read"), (shellguard, "parted")):
        monkeypatch.setattr(m, name, lambda *a, real=getattr(m, name), name=name, **k: n.update([name]) or real(*a, **k))
    return n


@pytest.mark.parametrize("line", [*READS, *WRITES])
def test_a_line_is_read_once_a_call_in_a_workers_gate_and_in_a_rooms(line, desk, tmp_path, monkeypatch):
    n = counted(monkeypatch)
    for calls in (1, 2):                                                   # the same line a second time is read again: nothing of a call is kept
        desk(line)
        assert n == {"read": calls, "parted": calls}
    (state := tmp_path / "state").mkdir()
    y, _, _ = setup(state)
    n.clear()
    call(y, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": line}})
    assert n == {"read": 1, "parted": 1} and gates._CALL.get() is None


def test_a_path_is_looked_up_once_a_call_and_none_for_a_line_that_can_write_nothing(desk, looks):
    for line in READS:
        assert desk(line) == "" and not looks, line
    assert desk("Read this", tool="Read") == "" and not looks
    for line in ("cp a.md b.md > c.md", f"cp a.md {desk.theirs}/x.md", f"tee {desk.private}/yerkd.toml < a.md", "sed -i s/a/b/ worker.json"):
        looks.clear()
        desk(line)
        assert looks and max(looks.values()) == 1, (line, looks.most_common(3))
        assert {str(desk.folder / "worker.json")} <= set(looks) and str(desk.folder) in looks     # the guarded ones among them


def test_what_a_path_leads_to_is_read_anew_by_the_next_call(desk):
    """The one thing that must never be kept: a link swapped between two calls, in the word itself, in a folder on its way and in a guarded path."""
    link, way = desk.folder / "note.md", desk.folder / "way"
    link.symlink_to(desk.folder / "a.md")
    way.symlink_to(desk.folder)
    assert [desk("tee note.md < a.md"), desk("tee way/yerkd.toml < a.md"), desk(str(link), tool="Write")] == ["", "", ""]
    for at, to in ((link, desk.private / "yerkd.toml"), (way, desk.private)):
        at.unlink()
        at.symlink_to(to)
    assert [desk(f"tee {x} < a.md").split(" would change")[0] for x in ("note.md", "way/yerkd.toml")] == ["Refused: a write to note.md", "Refused: a write to yerkd.toml"]
    link.unlink()
    link.symlink_to(desk.theirs / "list.md")
    assert "that writes into the files of fam" in desk("tee note.md < a.md") and "that writes into the files of fam" in desk(str(link), tool="Write")
    (layer := desk.theirs.parents[2] / "layer").symlink_to(desk.folder / "sub")                    # their layer leads into the worker's own folder now
    assert "that writes into the files of fam" in desk("tee sub/x.md < a.md")
    layer.unlink()
    assert desk("tee sub/x.md < a.md") == ""
    assert desk("tee kept.toml < a.md") == ""
    (start := desk.private / "rooms.toml").unlink()                                                # a start-up file that is a link: what it leads to is it too
    start.symlink_to(desk.folder / "kept.toml")
    assert desk("tee kept.toml < a.md").startswith("Refused: a write to kept.toml would change")


def test_a_call_that_breaks_leaves_nothing_of_itself(desk, monkeypatch):
    monkeypatch.setattr(gates, "external_hit", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        desk("ls")
    assert gates._CALL.get() is None


def test_a_word_of_thousands_of_folders_is_judged_as_any_other(desk):
    deep = "/x" * 5000
    assert desk(f"tee {deep} < a.md") == "" and "that writes into the files of fam" in desk(f"tee {desk.theirs}{deep} < a.md")


def test_where_a_path_leads_is_what_realpath_says_whatever_stands_on_its_way(tmp_path):
    (d := tmp_path / "d" / "e").mkdir(parents=True)
    (d / "f.md").write_text("x")
    for link, to in (("abs", d), ("rel", "d/e"), ("up", ".."), ("self", "self"), ("one", "two/x"), ("two", "one"), ("gone", "nowhere/at/all"), ("twice", "rel"), ("d/back", tmp_path), ("d/e/loop", "loop")):
        (tmp_path / link).symlink_to(to)
    parts = ("d", "e", "f.md", "abs", "rel", "up", "self", "one", "two", "gone", "twice", "back", "loop", "none", "..", ".", "")
    paths = [os.path.join(tmp_path, *p) for n in (1, 2, 3) for p in itertools.product(parts, repeat=n)]
    paths += ["/", "//", f"/{tmp_path}", f"//{tmp_path}/abs", "relative/x", "", str(tmp_path) + "/", str(d / "f.md") + "/x"]
    with gates.one_call():
        for _ in range(2):                                                 # the second time out of what the first looked up
            assert [p for p in paths if gates.leads(p) != os.path.realpath(p)] == []


def lines(n: int, seed: int = 5) -> list[str]:
    """Lines put together out of what a shell reads apart: quotes, separators, escapes, heredocs."""
    r, bits = random.Random(seed), ["a", "b c", " ", "'", '"', "\\", "&", "&&", "|", "||", ";", "\n", "<<E", "\nE\n", "<<<", "$(", ")", "`", "#", "''", '""', "'a;b'", '"x && y"', '"\\""', ">", "é"]
    return ["".join(r.choice(bits) for _ in range(r.randrange(1, 16))) for _ in range(n)]


def test_the_quick_readings_of_a_line_say_what_a_look_at_each_character_does():
    def mask(segment):
        spans = shellguard.quoted_spans(segment)
        return "".join(" " if any(a < i < b - 1 for a, b in spans) else ch for i, ch in enumerate(segment))

    def segments(command):
        text = shellguard.strip_heredocs(command)
        spans, out, start, i = shellguard.quoted_spans(text), [], 0, 0
        while i < len(text):
            step = 0 if any(a <= i < b for a, b in spans) else 2 if text[i:i + 2] in ("&&", "||") else 1 if text[i] in ";|&\n" else 0
            if step:
                out.append(text[start:i])
                start = i + step
            i += step or 1
        return [s.strip() for s in (*out, text[start:]) if s.strip()]
    for x in lines(4000):
        assert (gates.mask(x), shellguard.segments(x)) == (mask(x), segments(x)), x


def test_a_line_passed_over_as_one_that_can_write_nothing_is_one_no_reader_would_have_stopped(desk, tmp_path, monkeypatch):
    """Every program and every way to name a guarded file, asked as it is and with the shortcut off (Line.writes always so): the same answers."""
    progs = sorted(gates.CHANGERS | {"python3 -c", "node -e", "ruby -e", "sed -i", "perl -i -pe", "cat", "ls", "grep x", "echo", "cd", "find . -name", "xargs", "head", "sort -o", "git add"})
    words = ("worker.json", "*.json", "$D/worker.json", str(desk.private / "yerkd.toml"), str(desk.theirs / "x.md"), "\"open('worker.json', 'w')\"")
    shapes = ("{p} {w}", "{p} a.md {w}", "D=.; {p} {w}", "{p} a.md > {w}", "{p} a.md 2>/dev/null", "ls | {p} {w}", "bash -c '{p} {w}'", "sudo {p} a.md {w}", "echo $({p} {w})", "{p} '{w}")
    asked = [s.format(p=p, w=w) for n, (p, w) in enumerate(itertools.product(progs, words)) for s in shapes[n % 3::3]]
    said = [desk(x) for x in asked]
    monkeypatch.setattr(gates.Line, "writes", True)
    assert [x for x, a in zip(asked, said) if desk(x) != a] == [] and len({a[:40] for a in said}) > 5


@pytest.mark.parametrize("line", ["make note TO='a > {yerkd}'", "make note TO=\"a >> {yerkd}\"", "watch -n 5 \"date > {gate}\""])
def test_a_line_whose_only_write_stands_in_quoted_words_is_not_passed_over(line, desk):
    """make and watch are handed words that are no shell line to a reader, so the `>` in them is all that says a file is written (Line.into's second half)."""
    said = desk(line.format(yerkd=desk.private / "yerkd.toml", gate=desk.folder / "worker.json"))
    assert "a write to yerkd.toml" in said if "yerkd" in line else said.startswith("Refused: worker.json is this worker's own gate file")
