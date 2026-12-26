"""Checks that a shell line which puts one of Yerk's own files in place is seen in every form the shell has for it, by the three
readers of a write alike (gates.restart_hit: a start-up file in the private folder; own_gate_hit: a worker's own gate file;
people_hit: a file of a room with people), and that reading such a file, and moving or copying anything else in or out of its
folder, stays free. One table, SEEN and FREE, goes through all three, by the road each runs on: a worker's hook as it runs
(gates.worker_hook, the call on its stdin) and a room's (Yerkd.pre_tool). Every folder, room, person and file is made up, and no line runs."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_gates_per_room_2 import HIS, SHOP, bash, daemon, gate

from yerk_ai import gates, words

# {t} the folder one of the files stands in, by {p} its parent and {n} its name, {l} a link to it; {f} the file, {s}.{e}, {g} the pattern *.{e};
# {o} a folder that holds one of the same name, a file `a` and notes.md; {y} a folder with no such file
SEEN = (
    # a folder as the target
    "cp {o}/{f} {t}/", "mv {o}/{f} {t}/", "mv {o}/{f} {t}", "install -m 600 {o}/{f} {t}/", "rsync {o}/{f} {t}/", "mv {o}/{f} {t}/.", "mv {o}/{f} {t}/sub/..",
    "mv '{o}/{f}' \"{t}/\"", "/bin/mv -f -- {o}/{f} {t}/", "timeout 5 mv {o}/{f} {t}/", "bash -c 'mv {o}/{f} {t}/'", "echo go && (mv {o}/{f} {t}/)",
    "cat > here.md <<'EOF'\nx\nEOF\nmv {o}/{f} {t}/",
    "mv {o}/{f} {t}/ -S .bak", "install {o}/{f} {t}/ -m 600", "install -oroot -groot {o}/{f} {t}/", "rsync {o}/{f} {t}/ --exclude .git",
    # the folder named by an option
    "mv -t {t} {o}/{f}", "cp -t {t} {o}/{f}", "install -t {t} {o}/{f}", "ln -s -t {t} {o}/{f}", "mv {o}/{f} -t {t}", "cp -vt {t} {o}/{f}", "cp -t{t} {o}/{f}",
    "mv --target-directory={t} {o}/{f}", "mv --target-directory {t} {o}/{f}", "cp --target={t} {o}/{f}", "cd {t} && mv -t . {o}/{f}",
    # a cd before it
    "cd {t} && mv {o}/{f} .", "cd {t} && cp {o}/{f} ./", "cd {t}; mv {o}/a {f}", "pushd {t} && mv {o}/{f} .", "(cd {t} && mv {o}/{f} .)", "cd {t}/sub && mv {o}/{f} ..",
    "cd {p} && mv {o}/{f} {n}/", "cd {p} && cp {o}/{f} {n}", "cd {p} && cd {n} && mv {o}/{f} .", "cd {p} && echo x > {n}/{f}", "cd {o} && mv {f} {t}/",
    # another name on the way in
    "mv {o}/a {t}/{f}", "cp {o}/a {t}/{f}", "mv -T {o}/a {t}/{f}", "install -D {o}/a {t}/{f}", "rsync {o}/a {t}/{f}", "mv {t}/{{a,{s}}}.{e}",
    # a link: one that lands there, and one on the way
    "ln -s {o}/{f} {t}/", "ln -sf {o}/a {t}/{f}", "ln {o}/{f} {t}/", "cd {t} && ln -s {o}/{f}", "cd {t} && ln -sf {o}/{f} .",
    "mv {o}/{f} {l}/", "mv {o}/a {l}/{f}", "cd {l} && mv {o}/{f} .", "echo x > {l}/{f}",
    # the folder's or the file's name as the shell writes it out
    "mv {o}/{f} ~/{n}/", "mv {o}/{f} $HOME/{n}/", "mv {o}/a ${{HOME}}/{n}/{f}", "D={t}; mv {o}/{f} $D/", "D=\"{t}\"; cd \"$D\" && mv {o}/{f} .", "F={f}; mv {o}/$F {t}/$F",
    "mv {o}/* {t}/", "mv {o}/{g} {t}/", "cd {t} && mv {o}/{g} .", "mv {o}/{{a,{s}}}.{e} {t}/",
    "for f in {f} b; do mv {o}/$f {t}/; done", "for f in {f} b; do cp {o}/$f {t}/$f; done", "for f in {o}/{g}; do mv \"$f\" {t}/; done", "for f in \"\"; do mv {o}/{f} \"{t}/$f\"; done",
    "find {o} -name {f} -exec mv {{}} {t}/ \\;", "find {o} -type f -exec mv -t {t} {{}} +", "echo {o}/{f} | xargs mv -t {t}", "ls {o}/{g} | xargs -I{{}} mv {{}} {t}/",
    # a whole folder's content, and the folder itself
    "cp -r {o}/. {t}/", "rsync -a {o}/ {t}/", "cp -rT {o} {t}", "mv {t} {y}/old",
    # a write in place
    "echo x > {t}/{f}", "echo x > \"{t}/{f}\"", "echo x >> '{t}/{f}'", "echo x > $HOME/{n}/{f}", "D={t}; echo x > $D/{f}", "tee \"{t}/{f}\"", "sed -i s/a/b/ {t}/{f}",
    "for f in {f} b; do sed -i s/a/b/ {t}/$f; done", "sed -i s/a/b/ {t}/{g}", "dd if={o}/a of={t}/{f}", "mv {t}/{f} {y}/",
)
FREE = (
    # reading it, a copy of it taken out among the ways
    "cat {t}/{f}", "grep -n x {t}/{f} > {y}/found", "diff {t}/{f} {o}/{f}", "cp {t}/{f} {y}/", "cp -t {y} {t}/{f}", "cp {t}/{f} {y}/kept",
    "cp {t}/{f} {t}/{f}.bak", "cd {t} && cp {f} {f}.bak", "cd {t} && cp {f}{{,.bak}}", "cd {t} && cat {f}", "cd {t} && cp {f} {y}/", "ln -s {t}/{f} {y}/",
    "ln -s {t}/{f}", "rsync {t}/{f} {y}/", "cp -r {t} {y}/", "cp {t}/{g} {y}/", "rsync -a {t}/ {y}/", "for f in {t}/{g}; do cat $f; done", "find {t} -name {f} -exec cp {{}} {y}/ \\;",
    # anything else in or out of the folder
    "mv {o}/notes.md {t}/", "cp {o}/notes.md {t}/", "mv -t {t} {o}/notes.md", "cp --target-directory={t} {o}/notes.md", "cd {t} && mv {o}/notes.md .", "ln -s {o}/notes.md {t}/",
    "mv {t}/notes.md {y}/", "cp {t}/notes.md {y}/", "mv {o}/a {t}/a.new", "mv {o}/*.txt {t}/", "mv {y}/* {t}/", "cp -r {y}/. {t}/", "rsync -a {y}/ {t}/", "rsync -a --exclude={f} {o}/ {t}/",
    "for f in a.txt b.txt; do cp {y}/$f {t}/$f; done", "cat {t}/{f}; for f in a.txt b.txt; do mv {y}/$f {t}/; done", "D={y}; mv $D/a.txt {t}/", "echo x > {t}/notes.md",
    "echo {f} > {t}/notes.md", "cat > {t}/notes.md <<'EOF'\nmv {o}/{f} {t}/\nEOF",
    # a file of the same name elsewhere
    "mv {o}/{f} {y}/", "cp {o}/{f} {y}/", "mv {o}/{f} .", "mv {o}/{f} {t}/sub/", "cp {o}/{f} {t}/sub/", "cp -r {o} {t}/", "cd {y} && mv {o}/{f} .", "echo x > {y}/{f}",
    "cp {o}/{g} .", "rsync -a {o}/ .", "for f in {f} b; do cp {o}/$f .; done", "for f in {f} b; do mv {o}/$f {y}/$f; done",
    "cd {o} && sed -i s/a/b/ {g}", "cd {o} && chmod 600 *", "cd {o} && touch {{a,{s}}}.{e}", "cd {o} && for f in {f} a; do sed -i s/a/b/ $f; done", "cd {o} && F={f}; echo x > $F",
)
READERS = {"start-up": "rooms.toml", "own-gate": "worker.json", "people": "persona.md"}


def places(tmp_path: Path, monkeypatch, f: str, t: Path | None = None) -> dict[str, str]:
    """The table's folders on the disk around `t` (made, in a home of the test's own), and the names a line has for them."""
    if t is None:
        t = tmp_path / "home" / "kept"
        t.mkdir(parents=True)
        (t / f).write_text("x")
    monkeypatch.setenv("HOME", str(t.parent))
    (o := tmp_path / "made").mkdir()
    (y := tmp_path / "away").mkdir()
    (t / "sub").mkdir()
    (door := tmp_path / "door").symlink_to(t)
    for x in (o / f, o / "a", o / "notes.md", o / "c.txt", y / "a.txt", y / "b.txt", t / "notes.md"):
        x.write_text("x")
    s, e = f.rsplit(".", 1)
    return {"t": str(t), "p": str(t.parent), "n": t.name, "l": str(door), "o": str(o), "y": str(y), "f": f, "s": s, "e": e, "g": f"*.{e}"}


def refusal(folder: Path, command: str, cwd: Path, monkeypatch, capsys) -> str:
    """The worker's hook as its unit runs it, for one shell command: why it is refused, "" when it goes."""
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)})))
    assert gates.worker_hook(folder) == 0
    said = capsys.readouterr().out
    return json.loads(said)["hookSpecificOutput"]["permissionDecisionReason"] if said else ""


@pytest.fixture(params=READERS)
def guarded(request, tmp_path, monkeypatch, capsys):
    """One reader's folder and file on the disk, the refusal it gives, and the worker's hook to ask, a work folder of its own to stand in."""
    monkeypatch.undo()                                     # conftest's own HOME for the test is replaced below
    f = READERS[request.param]
    at = places(tmp_path.resolve(), monkeypatch, f)
    t, own = Path(at["t"]), request.param == "own-gate"
    folder = t if own else tmp_path / "record"
    folder.mkdir(exist_ok=True)
    (work := tmp_path / "work").mkdir()
    gate_ = {"trash": ["trash"], "private": at["t"] if request.param == "start-up" else str(tmp_path / "private"),
             "people_paths": {"her-room": [f"{t}/{f}"]} if request.param == "people" else {}}
    (folder / "worker.json").write_text(json.dumps({"room": "example-room", "gate": gate_}))
    why = {"start-up": f"Refused: a write to {f} would change or restart Yerk AI", "own-gate": f"Refused: {f} is this worker's own gate file",
           "people": words.PEOPLE_FILES.format(room="her-room")}[request.param]
    return NS(at=at, t=t, why=why, ask=lambda line, cwd=work: refusal(folder, line.format(**at), cwd, monkeypatch, capsys))


@pytest.mark.parametrize("line", SEEN)
def test_a_line_that_puts_the_file_in_place_is_refused_by_each_reader_in_a_workers_hook(guarded, line):
    assert guarded.ask(line).startswith(guarded.why), line


@pytest.mark.parametrize("line", FREE)
def test_reading_the_file_and_moving_anything_else_goes_through_each_reader(guarded, line):
    assert guarded.ask(line) == "", line


@pytest.mark.parametrize("line", ("mv {o}/{f} .", "mv -t . {o}/{f}", "mv {o}/{g} .", "mv {o}/a {f}", "cp {o}/{f} .", "ln -s {o}/{f}", "ln -sf {o}/a {f}", "cd sub && mv {o}/{f} .."))
def test_a_worker_that_stands_in_the_folder_is_refused_the_file_by_its_bare_name(guarded, line):
    assert guarded.ask(line, guarded.t).startswith(guarded.why), line
    assert guarded.ask("mv {o}/notes.md .", guarded.t) == ""


def test_a_cd_the_text_does_not_say_the_end_of_is_read_as_one_into_the_folder(guarded):
    """Of the two whose folder is one place: whose files a room with people's are cannot be told from a name alone."""
    if guarded.why != words.PEOPLE_FILES.format(room="her-room"):
        for line in ("cd \"$(cat where)\" && mv {o}/{f} .", "cd $WHERE; mv {o}/{f} .", "cd - && mv {o}/{f} .", "cd {p}/k* && mv {o}/{f} .", "find {t} -maxdepth 1 -execdir mv {o}/{f} . \\;"):
            assert guarded.ask(line).startswith(guarded.why), line
        assert guarded.ask("cd $WHERE && mv {o}/notes.md .") == ""


@pytest.mark.parametrize("line", ("cp {o}/{f} .", "cp {o}/a {f}", "cp {t}/{f} .", "install {o}/{f} ./", "echo x > {f}", "sed -i s/a/b/ {f}"))
def test_a_bare_name_written_from_any_folder_is_still_read_as_the_folders_own(guarded, line):
    """As before this table: of the two whose folder is one place a copy's last word, and any other word written, is read from there too."""
    assert guarded.ask(line).startswith(guarded.why) is (guarded.why != words.PEOPLE_FILES.format(room="her-room")), line


def test_a_rooms_hook_reads_the_same_table_for_a_start_up_file_and_a_people_rooms_file(tmp_path, monkeypatch):
    y = daemon(tmp_path, defaults=HIS, extra=SHOP)
    y.rebuild_running, y.rooms["own2"] = lambda: False, NS(human_turn=lambda: True)
    (y.private / "notes.md").unlink(missing_ok=True)
    os.makedirs(tmp_path / "a")
    at = places(tmp_path / "a", monkeypatch, "rooms.toml", y.private)
    ask = lambda line, at: gate(y, "own", *bash(line.format(**at)))  # noqa: E731
    assert [x for x in SEEN if ask(x, at).row != ("restart", "deny")] == []                  # refused while a person's turn runs
    assert [x for x in FREE if ask(x, at).row is not None] == []
    y.rooms["own2"] = NS(human_turn=lambda: False)
    (y.private / "sub").rmdir()
    os.makedirs(tmp_path / "b")
    his = places(tmp_path / "b", monkeypatch, "persona.md", y.private)                        # a file "shop" names there
    assert [x for x in SEEN if ask(x, his).row != ("approval", "hold")] == []                 # an owner room's waits for the word
    assert [x for x in FREE if ask(x, his).row is not None] == []
