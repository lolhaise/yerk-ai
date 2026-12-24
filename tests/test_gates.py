"""Checks the rule-based gates, checks in code, never a model, that block or hold a room's risky commands and send back a reply that
falls short. The cases (DESIGN 8, decision 18): each gate's control set passes untouched and its blocked case is blocked; the parser
reads quotes and heredocs the way the shell does; the approval gate holds and releases once; the tamper row; the silent-ending
bounce once and only once; the stub bounce on both of 2026-10-21's filed-instead-of-answered turns; the note bounce on 2026-10-29's
plan-before-the-answer reply; the decision 25 rule's fixture; the hooks' own time measured over a real local HTTP round trip."""
import asyncio
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from yerk_ai import card, evidence, gates, hooks, mcp_server, memindex, memory, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.lifted.clock import clock_line
from fake_channel import ConsoleChannel
from yerk_ai.engine import SessionTable
from yerk_ai.room import DIRECTIVE, NOTE_CHARS, SHAPE, YOU, Inbound

S = gates.Settings(trash=("trash",))
CONTROL_SHELL = [                                   # known-good commands: no gate may touch one
    "ls -la", "git status", "git rm --cached old.txt", "npm rm left-pad", "grep -rn 'rm -rf' .", 'echo "rm a.txt"',
    "echo rm is a word", 'git commit -m "rm the old file, mkfs notes"', "cat > notes.md <<'EOF'\nrm a.txt\nmkfs.ext4 x\nEOF",
    "python -m pytest -q", "sed -n 1,20p yerk_ai/gates.py", "trash -- old.txt", "find . -name '*.pyc'",
    "printf '%s' 'a > /dev/sda'", "kill -9 12345", "systemctl --user status yerkd-test", "git push --dry-run",
    "curl -s http://127.0.0.1:8080/health", 'bash -c "echo ok"', "uv run mypy yerk_ai",
]


def test_the_control_commands_pass_every_shell_gate_untouched(tmp_path):
    priv = tmp_path / "private"
    blocks = [c for c in CONTROL_SHELL if gates.check_shell(c, str(tmp_path), S)
              or gates.restart_hit("Bash", {"command": c}, priv)
              or (gates.external_hit("Bash", {"command": c}, "r", gates.Settings()) and c != "git push --dry-run")]
    assert blocks == []                              # zero blocks on the control set (decision 18)
    assert gates.external_hit("Bash", {"command": "git push --dry-run"}, "r", gates.Settings())  # named, documented


def test_quote_aware_parsing_a_quoted_rm_a_heredoc_rm_and_rm_as_a_word_are_not_deletes():
    for text in ['echo "rm -rf build"', "grep -n 'rm -f' x.py", "cat > f.sh <<EOF\nrm -rf build\nEOF",
                 "cat <<-'END'\n\trm a\n\tEND", "echo the rm command deletes", 'git commit -m "rm x; rm y"']:
        assert not any(gates.is_delete(a) for _, a, _ in gates.shell(text)), text
    assert [a[0] for _, a, _ in gates.shell("cd /tmp && rm a; echo 'x;y' | wc -l")] == ["cd", "rm", "echo", "wc"]
    assert gates.shell("sudo -u me rm -f a")[0][1] == ["rm", "-f", "a"]


def test_a_plain_delete_is_rewritten_to_the_trash_with_the_same_paths(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b c.txt").write_text("x")
    (tmp_path / "d").mkdir()
    v = gates.check_shell("rm a.txt 'b c.txt'", str(tmp_path), S)
    assert v and v.decision == "rewrite" and v.new_input == {"command": "trash -- a.txt 'b c.txt'"}
    assert v.output()["hookSpecificOutput"]["updatedInput"] == {"command": "trash -- a.txt 'b c.txt'"}
    assert "permissionDecision" not in v.output()["hookSpecificOutput"]      # the room's permissions still decide
    assert gates.check_shell("rm -r d", str(tmp_path), S).new_input == {"command": "trash -- d"}
    assert gates.check_shell("unlink a.txt", str(tmp_path), S).new_input == {"command": "trash -- a.txt"}
    assert gates.check_shell("rm -f a.txt gone.txt", str(tmp_path), S).new_input == {"command": "trash -- a.txt"}
    assert gates.check_shell("rm -f gone.txt", str(tmp_path), S).new_input == {"command": "true"}
    for shape in ("rm d", "rm *.txt", "cd /tmp && rm a.txt", "rm $F", "rm gone.txt"):
        assert gates.check_shell(shape, str(tmp_path), S).decision == "deny", shape     # never run as rm
    assert v.line == ""                                                  # the room is not told


MOVE = r"mkdir -p -- (?P<dirs>.+?)(?P<mvs>(?: && mv -T -- \S+ \S+)+)"     # a room's delete as gates.moved writes it


def in_trash(work, cmd):
    """Each (path moved, where it went) of a room's rewritten delete, its trash folder checked: <work>/.trash/<day>/<time>-<id>/."""
    m = re.fullmatch(MOVE, cmd)
    assert m, cmd
    pairs = [tuple(x.split(" ")) for x in m["mvs"].split(" && mv -T -- ")[1:]]
    for _, to in pairs:
        assert re.match(rf"{re.escape(str(work))}/\.trash/\d{{4}}-\d{{2}}-\d{{2}}/\d{{6}}-[0-9a-f]{{6}}/", to), to
    return pairs


def shell_run(cmd, cwd, env=None):
    """The rewritten command as a room's shell runs it: bash, in its folder, with a limit it must finish inside."""
    return subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True, text=True, timeout=10, env=env)


def test_a_rooms_plain_delete_moves_into_its_own_trash_in_the_work_folder_and_can_be_taken_back(tmp_path):
    (work := tmp_path / "work").mkdir()
    work = work.resolve()                                                        # the move names real paths
    (work / "notes").mkdir()
    (work / "draft.txt").write_text("a draft")
    (work / "notes" / "list.md").write_text("- one")
    (work / "old").mkdir()
    (work / "old" / "a.txt").write_text("x")
    (work / "keep.txt").write_text("k")
    for c, gone in (("rm -f draft.txt", "draft.txt"), ("rm notes/list.md", "notes/list.md"), ("rm -r old", "old")):
        v = gates.check_shell(c, str(work), S, root=str(work), work_trash=True)
        assert v and v.gate == "trash" and v.decision == "rewrite" and v.line == "", c         # the room is not told
        assert "permissionDecision" not in v.output()["hookSpecificOutput"]                    # its permissions still decide
        [(src, to)] = in_trash(work, v.new_input["command"])
        assert src == str(work / gone) and to.endswith(f"/{gone}") and "the work folder's own trash" in v.reason
        assert shell_run(v.new_input["command"], work).returncode == 0 and not (work / gone).exists()
        assert Path(to).exists() and v.names == Path(gone).name
    assert sorted(p.name for p in work.glob(".trash/*/*/*")) == ["draft.txt", "notes", "old"]
    assert next(work.glob(".trash/*/*/notes/list.md")).read_text() == "- one"                  # its place under the work folder kept
    assert next(work.glob(".trash/*/*/old/a.txt")).read_text() == "x" and (work / "keep.txt").exists()
    assert gates.check_shell("rm -f gone.txt", str(work), S, root=str(work), work_trash=True).new_input == {"command": "true"}
    v = gates.check_shell("rm -r notes notes/x.md keep.txt", str(work), S, root=str(work), work_trash=True)   # notes/x.md: not there
    assert v.decision == "deny"
    (work / "notes" / "x.md").write_text("y")
    v = gates.check_shell("rm -r notes notes/x.md keep.txt", str(work), S, root=str(work), work_trash=True)
    assert [Path(a).name for a, _ in in_trash(work, v.new_input["command"])] == ["notes", "keep.txt"]   # x.md goes with its folder
    for shape in ("rm d", "rm *.txt", "cd /tmp && rm keep.txt", "rm $F", "rm gone.txt", "rm keep.txt 2>/dev/null"):
        assert gates.check_shell(shape, str(work), S, root=str(work), work_trash=True).decision == "deny", shape


def test_a_rooms_trash_command_moves_into_its_own_trash_and_never_waits_on_the_owners_trash(tmp_path):
    """The wall: a room's `rm -f` was refused with "run it as `trash -- PATH`", and trash-cli's `trash` then never returned, since
    the owner's Trash is read-only in a room's sandbox and trash-cli retries its .trashinfo without end. In a room neither the
    refusal nor the rewrite names the trash command now, and the room's own `trash` is read as the plain delete it is."""
    work, home = tmp_path / "work", tmp_path / "home"
    work.mkdir()
    work = work.resolve()
    (work / "note.txt").write_text("a note")
    (work / "folder").mkdir()
    (home / ".local" / "share" / "Trash" / "info").mkdir(parents=True)
    (home / ".local" / "share" / "Trash" / "info").chmod(0o555)                  # read-only, as a room's sandbox mounts it
    for c in ("trash -- note.txt", "trash-put folder"):                          # trash-cli's own take a folder whole
        v = gates.check_shell(c, str(work), S, root=str(work), work_trash=True)
        assert v and v.decision == "rewrite" and not v.new_input["command"].startswith("trash"), c
        env = {**os.environ, "HOME": str(home), "XDG_DATA_HOME": str(home / ".local" / "share")}
        assert shell_run(v.new_input["command"], work, env).returncode == 0      # done inside the limit, never a wait
    assert not (work / "note.txt").exists() and not (work / "folder").exists()
    assert sorted(p.name for p in work.glob(".trash/*/*/*")) == ["folder", "note.txt"]
    assert list((home / ".local" / "share" / "Trash" / "info").iterdir()) == []
    v = gates.check_shell("rm -f note.txt; ls", str(work), S, root=str(work), work_trash=True)    # a shape it cannot rewrite
    assert v.decision == "deny" and "`rm -r -- PATH ...`" in v.reason and "trash --" not in v.reason
    none = gates.Settings(trash=())                                              # no trash command on the machine at all
    (work / "again.txt").write_text("x")
    assert gates.check_shell("rm again.txt", str(work), none, root=str(work), work_trash=True).decision == "rewrite"
    assert gates.check_shell("trash -- again.txt", str(work), S) is None         # a worker's own trash command runs as written


def test_a_rooms_delete_of_its_trash_or_the_work_folder_or_through_a_link_out_is_refused(tmp_path):
    work, out = tmp_path.resolve() / "work", tmp_path.resolve() / "elsewhere"
    (work / "sub").mkdir(parents=True)
    out.mkdir()
    (work / "a.txt").write_text("x")
    (work / "sub" / "b.txt").write_text("y")
    v = gates.check_shell("rm a.txt", str(work), S, root=str(work), work_trash=True)
    assert shell_run(v.new_input["command"], work).returncode == 0
    day = next(work.glob(".trash/*")).name
    for c in ("rm -r .trash", f"rm -r .trash/{day}", "rm -r ."):
        v = gates.check_shell(c, str(work), S, root=str(work), work_trash=True)
        assert v and v.decision == "deny", c
    assert gates.check_shell("rm -r .trash", str(work), S, root=str(work), work_trash=True).reason == gates.KEPT
    assert next(work.glob(".trash/*/*/a.txt")).exists()                          # nothing in the trash went for good
    (out / "link").symlink_to(work / "sub" / "b.txt")                            # a link outside that points back in
    (work / "door").symlink_to(out)
    v = gates.check_shell("rm door/link", str(work), S, root=str(work), work_trash=True)
    assert v.decision == "deny" and "a path out of it" in v.reason and (out / "link").is_symlink()
    trash = work / ".trash"
    os.rename(trash, tmp_path / "moved-trash")
    trash.symlink_to(out)                                                        # a .trash that is a link: nowhere to go
    v = gates.check_shell("rm sub/b.txt", str(work), S, root=str(work), work_trash=True)
    assert v.decision == "deny" and ".trash in the work folder is not a folder" in v.reason and (work / "sub" / "b.txt").exists()
    trash.unlink()
    (trash / day).parent.mkdir()
    (trash / day).symlink_to(out)                                                # and so is a day's folder there that is a link
    v = gates.check_shell("rm sub/b.txt", str(work), S, root=str(work), work_trash=True)
    assert v.decision == "deny" and f".trash/{day} in the work folder is not a folder" in v.reason and not list(out.glob("*/b.txt"))


def test_no_delete_the_gate_reads_reaches_a_rooms_trash_whatever_the_tool_and_one_below_it_runs_as_before(tmp_path):
    """git, rmdir, rsync and zip run as written inside a work folder, but in a room not into its trash, nor from the folder that
    holds it (git clean's folder, rsync's destination): only the nightly sweep empties the trash."""
    work = tmp_path.resolve() / "work"
    for d in (".trash/2026-11-20/101500-0a1b2c", "empty", "repo"):
        (work / d).mkdir(parents=True)
    (work / "link").symlink_to(work / ".trash" / "2026-11-20")
    for c in ("rsync -a --delete empty/ .trash/", "rsync -a --delete empty/ .", "git clean -fdx", "git rm -r .trash",
              "rmdir .trash/2026-11-20/101500-0a1b2c", "zip -m a.zip .trash/2026-11-20", "find . -name x -delete", "rm -r .",
              "rm -r link/101500-0a1b2c", "shred .trash/2026-11-20/x"):
        v = gates.check_shell(c, str(work), S, root=str(work), work_trash=True)
        assert v and v.decision == "deny" and v.reason == gates.KEPT, c
    assert (work / ".trash" / "2026-11-20" / "101500-0a1b2c").is_dir()
    for c in ("git -C repo clean -fdx", "rsync -a --delete empty/ repo/", "rmdir empty"):
        assert gates.check_shell(c, str(work), S, root=str(work), work_trash=True) is None, c
    assert gates.check_shell("git clean -fdx", str(work), S, root=str(work)) is None      # a worker's folder: as before


def test_a_rooms_delete_by_a_dot_name_or_of_a_link_inside_its_trash_is_refused_and_one_name_twice_keeps_both(tmp_path):
    """From the deeper check: `.` or `..` as a path's last name is the folder itself and is refused, never handed to mv; a
    link inside the trash, named by its own name, is the trash's and stays; and deletes of one name one after the other each
    get a folder of their own, so a later one never lands on an earlier one's copy."""
    work = tmp_path.resolve() / "work"
    (work / "sub" / "deep").mkdir(parents=True)
    for c, cwd in (("rm -r sub/.", work), ("rm -r deep/..", work / "sub"), ("rm -rf sub/deep/.", work)):
        v = gates.check_shell(c, str(cwd), S, root=str(work), work_trash=True)
        assert v and v.decision == "deny" and "the work folder itself or a path out of it" in v.reason, c
    held = work / ".trash" / "2026-11-20" / "101500-0a1b2c"
    held.mkdir(parents=True)
    (held / "door").symlink_to(work / "sub")                                     # a link in the trash to a folder of the room's
    v = gates.check_shell("rm .trash/2026-11-20/101500-0a1b2c/door", str(work), S, root=str(work), work_trash=True)
    assert v.decision == "deny" and v.reason == gates.KEPT and (held / "door").is_symlink()
    for text in ("one", "two", "three"):                                         # the same name, three times in a row
        (work / "a.txt").write_text(text)
        v = gates.check_shell("rm a.txt", str(work), S, root=str(work), work_trash=True)
        assert shell_run(v.new_input["command"], work).returncode == 0
    assert sorted(p.read_text() for p in work.glob(".trash/*/*/a.txt")) == ["one", "three", "two"]


def test_hardline_commands_never_run_and_their_quotes_are_prose(tmp_path):
    for c in ("rm -rf ~", "sudo rm -rf /", "rm -rf /etc", "mkfs.ext4 /dev/sda1", "dd if=x of=/dev/sda",
              "cat x > /dev/nvme0n1", ":(){ :|:& };:", "kill -9 -1", "shutdown -h now"):
        v = gates.check_shell(c, str(tmp_path), S)
        assert v and v.gate == "hardline" and v.decision == "deny", c
    for c in ('echo "rm -rf ~"', "echo 'mkfs is scary'", "printf '%s' 'x > /dev/sda'", "echo ':(){ :|:& };:'"):
        assert gates.check_shell(c, str(tmp_path), S) is None, c


def test_a_hardline_command_is_refused_in_every_shape_a_shell_runs_it(tmp_path):
    # cleanup F5-15: the hardline rules read what would really run too (runs), not only the segments the old splitter finds
    for c in ("timeout 5 kill -9 -1", "bash -c 'kill -9 -1'", "/sbin/reboot", "echo $(shutdown -h now)", "xargs -a pids kill -9 -1",
              "doas mkfs.ext4 /dev/sdb", "sh -c 'rm -rf /'", "timeout 9 rm -rf ~"):
        v = gates.check_shell(c, str(tmp_path), S)
        assert v and v.gate == "hardline" and v.decision == "deny", c
    for c in ('bash -c "echo kill -9 -1"', "timeout 5 kill -9 12345", "sh -c 'git log --format=%s | grep reboot'",
              "git commit -q -m \"$(cat <<'EOF'\nshutdown now waits for the turn\nkill -9 -1 is refused\nEOF\n)\""):
        v = gates.check_shell(c, str(tmp_path), S)
        assert not (v and v.gate == "hardline"), c


class Rec(ConsoleChannel):
    def __init__(self) -> None:
        super().__init__()
        self.notes: list[str] = []

    async def notify(self, room: str, text: str) -> list[str]:
        self.notes.append(text)
        return ["n"]


def gated(y, conf):
    """The daemon's gates as yerkd.toml [gates] `conf` gives them at its start, each room's own list cut from them again as the
    start cuts it (Yerkd.room_gates), with `gates_off` in `conf` each owner room's list: a test that sets them after the start."""
    for c in (c for c in y.room_confs.values() if "gates_off" in conf and str(c.get("privacy", "owner")) == "owner"):
        c["gates_off"] = list(conf["gates_off"])
    y.gates = gates.settings({k: v for k, v in conf.items() if k != "gates_off"})
    y.room_gates = {n: replace(y.gates, external=gates.room_external(y.gates.external, c)) for n, c in y.room_confs.items()}


def setup(tmp_path, conf=None):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    if conf is not None:
        gated(y, conf)
    y.gates.trash = ("trash",)
    ch = Rec()
    room = y.add_room("example-room", ch)
    SessionTable(tmp_path / "sessions.json").bind("example-room", "sid-g", "one")
    return y, room, ch


async def posted(y):
    """All the daemon still posts beside an answer it gave has gone out: its own list of it (Yerkd.later) is empty."""
    async with asyncio.timeout(20):
        while y.later:
            await asyncio.gather(*list(y.later))


def call(y, payload):
    async def go():
        out = await y.hook({"session_id": "sid-g", **payload})
        await posted(y)                               # the notice is posted beside the answer
        y.flush_times()                               # and the timing rows are written in batches
        return out
    return asyncio.run(go())


def human_turn(room, text="what does the parser do?", sender="owner"):
    room.busy, room.turn_key = True, "tk-1"
    room.inflight = [Inbound("m1", sender, text)]


def test_the_trash_rewrite_through_the_hook_says_nothing_to_the_room_unless_the_trash_fails(tmp_path):
    y, room, ch = setup(tmp_path)
    work = tmp_path / "rooms" / "example-room" / "work"
    work.mkdir(parents=True)
    work = work.resolve()
    (work / "old.txt").write_text("x")
    out = call(y, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "tu1", "cwd": str(work),
                   "tool_input": {"command": "rm old.txt", "description": "delete it"}})
    new = out["hookSpecificOutput"]["updatedInput"]
    assert new["description"] == "delete it" and in_trash(work, new["command"])[0][0] == str(work / "old.txt")  # its own trash
    assert ch.notes == []
    call(y, {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_use_id": "tu1", "duration_ms": 12,
             "error": f"Exit code 1\nmv: cannot move '{work}/old.txt' to '{work}/.trash/x/old.txt': Permission denied",
             "tool_input": new})
    assert ch.notes == [f"{words.NOT_DONE} not deleted: old.txt\nthe trash said: Permission denied"]   # its reason, no path
    rows = y.ledger.rows(10, "gates")
    assert [(r["gate"], r["decision"]) for r in rows] == [("trash", "failed"), ("trash", "rewrite")]


def test_a_command_with_no_description_is_asked_for_one_and_runs_as_it_would_have(tmp_path):
    y, room, ch = setup(tmp_path)                 # all its row on the card can say is the bare line (card.step), so the hook asks
    note = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": words.STEP_UNSAID}}   # no decision, no new input

    def pre(tool, ti, **more):
        return call(y, {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, **more})
    for ti in ({"command": "ls"}, {"command": "ls", "description": ""}, {"command": "ls", "description": None},
               {"command": "ls", "description": " ` `\n"}):
        assert pre("Bash", ti) == note and card.step("Bash", ti) == words.STEP["bash"], ti
    for ti in ({"command": "ls", "description": "listing the folder"}, {"command": "ls", "description": "x"}):
        assert pre("Bash", ti) == {} and card.step("Bash", ti) != words.STEP["bash"], ti      # said: nothing is added
    assert pre("Read", {"file_path": str(tmp_path / "a.txt")}) == {} == pre("mcp__yerk__recall", {"query": "q"})   # a command alone
    held = pre("Bash", {"command": "git push origin main"})["hookSpecificOutput"]              # a gate's word is the whole answer
    assert held == {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": held["permissionDecisionReason"]}
    work = tmp_path / "rooms" / "example-room" / "work"
    work.mkdir(parents=True)
    (work / "old.txt").write_text("x")
    moved = pre("Bash", {"command": "rm old.txt"}, cwd=str(work.resolve()))["hookSpecificOutput"]      # and so is a rewrite's
    assert "updatedInput" in moved and moved["additionalContext"] != words.STEP_UNSAID
    assert [(r["gate"], r["decision"]) for r in y.ledger.rows(10, "gates")] == [("trash", "rewrite"), ("approval", "hold")]   # a note is no gate's row
    assert len(ch.notes) == 1 and "held" in ch.notes[0]                                         # and the room is told nothing of one
    assert words.STEP["bash"] in words.STEP_UNSAID and "`description`" in words.STEP_UNSAID and len(words.STEP_UNSAID) < 260


# the clock note (2026-12-20): a call that writes a clock time later than now runs, and is told the time now beside its result.
# A room is handed one [clock] line as its message comes; in one install a turn ran on for minutes and its notes set down steps
# by times the clock had not reached. Each room's clock is pinned (pinned): no test here reads the real one through the note.
TORONTO = ZoneInfo("America/Toronto")


def pinned(y, *at):
    """y.room_now replaced by a fixed time on Saturday 2026-12-05 in a made-up room's zone; the list of its reads beside it."""
    now, reads = datetime(2026, 12, 5, *at, tzinfo=TORONTO), []

    def room_now(name):
        reads.append(name)
        return now
    y.room_now = room_now
    return now, reads


def pre_call(y, tool, ti):
    return call(y, {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti})


def clock_note(now):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": words.CLOCK_AHEAD.format(clock=clock_line(now))}}


def test_a_work_note_written_ahead_of_the_clock_is_told_the_time_now_and_runs(tmp_path):
    y, room, ch = setup(tmp_path)                   # one command near a turn's end, its steps set down by times not yet come
    now, _ = pinned(y, 11, 26, 58)
    ti = {"command": "cat >> notes.md <<'EOF'\n## Rank check\n- at 11:28 it ranked third\n- at 11:29 the list moved\n"
                     "- At 11:32 it held, about three minutes\nEOF", "description": "adding the rank check to the notes"}
    assert gates.ahead("Bash", ti, now) == [2, 3, 6]
    assert pre_call(y, "Bash", ti) == {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": words.CLOCK_AHEAD.format(
        clock="[clock] Saturday 2026-12-05 11:26 EST")}}                                       # no decision, no new input: it runs
    assert y.ledger.rows(10, "gates") == [] and ch.notes == []                                # no gate's row; the room is told nothing
    assert [(r["event"], r["outcome"]) for r in y.ledger.rows(10, "hook_calls")] == [("PreToolUse", "context")]


def test_a_block_headed_ahead_of_its_writing_is_told_the_time_now(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 10, 50, 10)
    ti = {"file_path": str(tmp_path / "notes.md"), "content": "## 10:55\n- the board read green\n- two rows were added\n"}
    assert gates.ahead("Write", ti, now) == [5] and pre_call(y, "Write", ti) == clock_note(now)


def test_a_planned_time_goes_ahead_never_refused_and_the_note_allows_it(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 13, 0, 0)
    plan = {"file_path": str(tmp_path / "plan.md"), "content": "The call is at 2:30."}           # 14:30, the nearer: past the hour
    assert gates.ahead("Write", plan, now) == [] and pre_call(y, "Write", plan) == {}
    soon = {**plan, "content": "The call is at 13:20."}                                       # by its words a plan, all the same noted
    out = pre_call(y, "Write", soon)
    assert gates.ahead("Write", soon, now) == [20] and out == clock_note(now) and "permissionDecision" not in json.dumps(out)
    assert "planned ahead stands" in out["hookSpecificOutput"]["additionalContext"]


def test_a_time_inside_a_link_is_no_time_written(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 11, 26, 58)
    linked = {"file_path": str(tmp_path / "seen.md"), "content": "- the clip: https://example.com/v?t=11:40 (its second half)\n"}
    assert gates.ahead("Write", linked, now) == [] and pre_call(y, "Write", linked) == {}
    plain = {**linked, "content": "- the clip at 11:40 (its second half)\n"}
    assert gates.ahead("Write", plain, now) == [14] and pre_call(y, "Write", plain) == clock_note(now)


def test_a_version_number_is_no_clock_time(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 11, 26, 58)
    ti = {"command": "echo 'pinned to 11.28'", "description": "saying the pinned version"}
    assert gates.ahead("Bash", ti, now) == [] and pre_call(y, "Bash", ti) == {}
    ti = {**ti, "command": "echo 'pinned to 11:28'"}
    assert gates.ahead("Bash", ti, now) == [2] and pre_call(y, "Bash", ti) == clock_note(now)


def test_a_time_passed_or_one_minute_ahead_gets_nothing(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 11, 26, 58)
    for said, minutes in (("at 11:20", []), ("at 11:27", []), ("at 11:28", [2]), ("at 12:26", [60]), ("at 12:27", [])):   # the grace, the ceiling
        ti = {"file_path": str(tmp_path / "log.md"), "content": f"- {said} the queue was read\n"}
        assert gates.ahead("Write", ti, now) == minutes and pre_call(y, "Write", ti) == (clock_note(now) if minutes else {}), said


def test_a_date_beside_a_time_names_its_day_and_a_dates_day_is_never_an_hour(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 12, 0, 0)
    for text, minutes in (("Dec 5 12:40 checked", [40]), ("2026-12-06 12:40", []), ("2026-12-05T12:40", [40]), ("on Dec 12 30 people came", [])):
        ti = {"file_path": str(tmp_path / "log.md"), "content": text}
        assert gates.ahead("Write", ti, now) == minutes and pre_call(y, "Write", ti) == (clock_note(now) if minutes else {}), text


def test_a_bare_command_that_writes_ahead_gets_both_notes_in_one_answer(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 11, 26, 58)
    assert pre_call(y, "Bash", {"command": "echo '- at 11:40 the list moved' >> notes.md"}) == {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "additionalContext": words.STEP_UNSAID + "\n" + words.CLOCK_AHEAD.format(clock=clock_line(now))}}


def test_a_gates_word_stays_the_whole_answer_when_the_call_writes_a_time_ahead(tmp_path):
    y, room, ch = setup(tmp_path)
    now, reads = pinned(y, 11, 26, 58)
    ti = {"command": 'git commit -m "at 11:40" && git push origin main', "description": "pushing the fix"}
    assert gates.ahead("Bash", ti, now) == [14]                                               # the note was due
    held = pre_call(y, "Bash", ti)["hookSpecificOutput"]                                     # and the hold's word is the whole answer
    assert held == {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": held["permissionDecisionReason"]}
    assert "read as this call came" not in json.dumps(held) and reads == []                  # the clock is read on the note's road only


def test_only_the_text_a_call_writes_is_read_for_a_time(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 11, 26, 58)
    job = {"action": "add", "name": "board", "kind": "note", "when": "2026-12-05 11:50", "what": "Look at the board again."}
    for tool, ti in (("mcp__yerk__schedule", job),                                           # its `when` is the job's time: a plan
                     ("mcp__yerk__remember", {"text": "The review of the board.", "due": "2026-12-05 11:50"}),
                     ("Read", {"file_path": str(tmp_path / "11:40.md")}),
                     ("Write", {"file_path": str(tmp_path / "a.py"), "content": 'START = "11:40"\n'}),   # a code file's times are literals
                     ("Edit", {"file_path": str(tmp_path / "notes.md"), "old_string": "- at 11:40 the list moved",
                               "new_string": "- at 11:40 the list moved twice"}),                   # a time it keeps is no time it writes
                     ("mcp__yerk__send", {"text": "at 11:40 the list moved"})):                    # a post, no record of the room's own
        assert gates.ahead(tool, ti, now) == [] and pre_call(y, tool, ti) == {}, tool
    for tool, ti in (("mcp__yerk__schedule", {**job, "what": "Look again: at 11:40 the list moved."}),
                     ("mcp__yerk__remember", {"text": "at 11:40 the list moved"})):
        assert gates.ahead(tool, ti, now) == [14] and pre_call(y, tool, ti) == clock_note(now), tool


def test_the_clock_note_opens_with_the_time_now_and_allows_a_plan(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 11, 26, 58)
    said = pre_call(y, "Write", {"file_path": str(tmp_path / "log.md"), "content": "- at 11:40 the list moved\n"})["hookSpecificOutput"]
    said = said["additionalContext"]                                                          # as the room is told it
    assert said == words.CLOCK_AHEAD.format(clock=clock_line(now)) and said.startswith(clock_line(now) + ", read as this call came.")
    assert "planned ahead stands" in said and "Nothing here needs a reply" in said
    assert not any(w in said.lower() for w in ("refus", "do not", "never", "wrong"))
    assert len(words.CLOCK_AHEAD.format(clock=clock_line(datetime(2026, 12, 9, 11, 26, tzinfo=TORONTO)))) < 300     # a Wednesday


def test_mechanics_says_a_call_writing_a_later_time_is_answered_with_the_time_now():
    assert Path(gates.__file__).with_name("mechanics.md").read_text().splitlines()[2] == (
        "- Each room message has a `[clock]` line (work out relative times from it; it is the time the message came, and a call that "
        "writes a later time is answered with the time now) and a `[message]` line (room, sender, privacy class).")


def test_a_call_with_no_time_is_answered_as_before_and_starts_nothing(tmp_path, monkeypatch):
    y, room, ch = setup(tmp_path)
    now, reads = pinned(y, 11, 26, 58)

    def started(*a, **k):
        raise AssertionError(f"a process was started: {a[:1]}")
    monkeypatch.setattr(subprocess, "run", started)
    monkeypatch.setattr(subprocess, "Popen", started)
    page = "- the list moved on, and the board read\n" * 25000                                # no time in it, and no cap on what is read
    for tool, ti in (("Bash", {"command": "ls", "description": "listing the folder"}), ("Read", {"file_path": str(tmp_path / "long.md")}),
                     ("Write", {"file_path": str(tmp_path / "long.md"), "content": page})):
        reads.clear()
        assert pre_call(y, tool, ti) == {} and len(reads) <= 1, tool                           # the clock read once a call at most
    reads.clear()
    out = pre_call(y, "Write", {"file_path": str(tmp_path / "long.md"), "content": page + "at 11:40 it moved"})   # its last line
    assert out != {} and out == clock_note(now) and len(reads) <= 1
    assert len(page) == 1_000_000 and not gates.clock_minutes(page, now)


def test_the_rooms_now_is_read_in_its_own_zone(tmp_path):
    y, room, ch = setup(tmp_path)
    y.room_confs["east-room"], y.room_confs["plain-room"] = {"timezone": "America/Toronto"}, {}
    assert y.room_now("example-room").tzinfo == ZoneInfo("UTC")                                  # its rooms.toml
    assert y.room_now("east-room").tzinfo == TORONTO and y.room_now("plain-room").tzinfo == ZoneInfo("UTC")
    assert abs(y.room_now("east-room").timestamp() - time.time()) < 60


def test_a_time_past_midnight_written_before_it_is_ahead(tmp_path):
    y, room, ch = setup(tmp_path)
    now, _ = pinned(y, 23, 59, 0)
    for said in ("at 12:05 AM", "at 00:05"):
        ti = {"file_path": str(tmp_path / "log.md"), "content": f"- {said} the backup ran\n"}
        assert gates.ahead("Write", ti, now) == [6] and pre_call(y, "Write", ti) == clock_note(now), said


def test_a_zones_offset_after_a_time_is_no_time_of_its_own(tmp_path):
    y, room, ch = setup(tmp_path)                    # "+05:30" and "+00:00" name a zone, never 5:30 or midnight
    for at, text in (((17, 0, 0), "2026-12-05 21:30:00+05:30 the export ran"), ((23, 30, 0), "04:30:00+00:00 the export ran")):
        now, _ = pinned(y, *at)
        ti = {"file_path": str(tmp_path / "log.md"), "content": text}
        assert gates.ahead("Write", ti, now) == [] and pre_call(y, "Write", ti) == {}, text
    now, _ = pinned(y, 17, 0, 0)                     # the same time with a space before it is still read
    assert gates.ahead("Write", {"file_path": str(tmp_path / "log.md"), "content": "at 17:30 the export ran"}, now) == [30]


def test_a_restart_causing_write_is_refused_during_a_human_turn_or_a_rebuild_and_passes_otherwise(tmp_path):
    y, room, ch = setup(tmp_path)
    write = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": "w1",
             "tool_input": {"file_path": str(EXAMPLE_PRIVATE / "yerkd.toml"), "content": "[http]\nport = 1\n"}}
    assert call(y, write) == {}                                   # nothing running: it goes ahead
    human_turn(room)
    out = call(y, write)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "would restart Yerk AI" in out["permissionDecisionReason"]
    assert ch.notes == [f"{words.NOT_DONE} not done: a write to yerkd.toml\nit would restart Yerk AI\n"
                        f"{words.IN_PROGRESS}"]
    room.busy, room.inflight = False, []
    y.rebuild_running = lambda: True
    assert call(y, write)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert ch.notes[-1].endswith(words.REBUILDING)
    for control in ({"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / "notes.toml")}},
                    {"tool_name": "Bash", "tool_input": {"command": f"grep -n port {EXAMPLE_PRIVATE}/yerkd.toml", "description": "x"}},
                    {"tool_name": "Bash", "tool_input": {"command": "systemctl --user status yerkd", "description": "x"}}):
        assert call(y, {"hook_event_name": "PreToolUse", **control}) == {}
    assert call(y, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                    "tool_input": {"command": "systemctl --user restart yerkd"}})["hookSpecificOutput"]
    for line in ch.notes:
        assert all(words.width(x) <= words.PHONE for x in line.splitlines()), line


def test_a_shell_write_to_a_start_up_file_in_a_nested_shell_or_by_its_relative_name_is_refused_during_a_human_turn(tmp_path):
    y, room, ch = setup(tmp_path)                 # cleanup F5-09: the restart rule reads the write as it would run, in its folder
    human_turn(room)
    for command, cwd in ((f'bash -c "echo x >> {EXAMPLE_PRIVATE}/rooms.toml"', tmp_path), ("sed -i s/a/b/ yerkd.toml", EXAMPLE_PRIVATE)):
        out = call(y, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)})
        assert out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny", command
    assert len(ch.notes) == 2 and all(words.IN_PROGRESS in line for line in ch.notes)


def test_the_approval_gate_holds_then_the_owners_word_releases_it_once_ledgered_either_way(tmp_path):
    y, room, ch = setup(tmp_path)
    push = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
    out = call(y, push)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"].startswith("Held: a public post")
    assert ch.notes == [f"{words.WORKING} held: a public post\nsay approve here to let it run once\n"
                        "```\ngit push origin main\n```"]                # the exact call the word would release
    room.busy, room.inflight = True, [Inbound("m2", "test-webhook", "approve")]    # not an approver by default
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    assert call(y, push)["hookSpecificOutput"]["permissionDecision"] == "deny"     # still held
    room.inflight = [Inbound("m3", "owner", "Approve.")]                    # the owner's word, in the running turn
    ctx = call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "Approve."})["hookSpecificOutput"]
    assert "[approval] owner said approve" in ctx["additionalContext"]
    assert call(y, push) == {}                                            # released, once
    assert call(y, push)["hookSpecificOutput"]["permissionDecision"] == "deny"     # the next one is held again
    got = [(r["gate"], r["decision"]) for r in reversed(y.ledger.rows(20, "gates"))]
    assert got == [("approval", "hold"), ("approval", "hold"), ("approval", "approved"), ("approval", "release"),
                   ("approval", "hold")]
    for control in ("git status", "git commit -m x", "echo 'git push'"):
        assert call(y, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": control, "description": "x"}}) == {}
    assert call(y, {"hook_event_name": "PreToolUse", "tool_name": "mcp__yerk__send",
                    "tool_input": {"room": "example-room", "text": "hi"}}) == {}       # its own room: not external
    assert call(y, {"hook_event_name": "PreToolUse", "tool_name": "mcp__yerk__send",
                    "tool_input": {"room": "family", "text": "hi"}})["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_held_call_is_told_to_finish_what_does_not_wait_for_the_word():
    """The word may come while the turn still runs and releases the call there (the test above), so ending the turn at once only stopped the work around it.
    No second action meanwhile: with two held, a plain go-ahead releases neither and a bare approve the newer one."""
    model, _ = gates.held("a public post", "git push", "approve", exact="git push origin main")
    assert model == ("Held: a public post (`git push`) is an external action and runs only after the owner says `approve` in this room. The room has been "
                     "shown its exact text; do not repeat it. Finish what needs no such word and try no second external action yet, then end the turn with "
                     "one short line that says what waits, and try the same action again once the word is said.")


def test_a_bare_approve_never_approves_a_text_hold_and_the_rooms_other_hold_still_is(tmp_path):
    """texting-5: a held text's hold is filed in the report room's name (rule text-thread) and only a word on its card releases
    it; a bare `approve` there approves the room's newest other hold as before, and never a text, older or newer."""
    y, room, ch = setup(tmp_path)
    text = y.ledger.hold_add("example-room", "text-thread", "a text to Alex", 0, call="mcp__yerk__text {}")
    room.busy, room.inflight = True, [Inbound("m3", "owner", "approve")]
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    assert y.ledger._select("SELECT approved FROM approvals WHERE id = ?", (text,)) == [{"approved": None}]
    push = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
    assert call(y, push)["hookSpecificOutput"]["permissionDecision"] == "deny"
    y.ledger.hold_add("example-room", "text-thread", "a text to Beta", 0, call='mcp__yerk__text {"x": 1}')   # newer than the push
    room.inflight = [Inbound("m4", "owner", "approve")]
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    assert call(y, push) == {}                                            # the push, released once
    assert [r["approved"] for r in y.ledger._select("SELECT * FROM approvals WHERE rule = 'text-thread'", ())] == [None, None]


def test_an_approval_releases_exactly_the_held_call_once_and_a_word_without_the_rooms_binding_counts_for_nothing(
        tmp_path):
    y, room, ch = setup(tmp_path)
    work = tmp_path / "rooms" / "example-room" / "work"
    work.mkdir(parents=True)

    def pre(command, cwd=None):
        p = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command, "description": "x"}}
        return call(y, {**p, "cwd": cwd} if cwd else p)

    def held(out):
        return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def word(sid="sid-g", **extra):
        call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve", "session_id": sid, **extra})
    assert held(pre("git push origin main"))
    room.busy, room.inflight = True, [Inbound("m9", "owner", "approve")]     # the owner said it in this turn
    word("sid-posted", cwd=str(work))      # a posted word: the room found by its folder, not by its bound session
    assert held(pre("git push origin main"))                              # nothing was approved
    word()                                 # the room's own session: approved
    word()                                 # the same message again: no second approval
    assert held(pre("git push origin feature"))                           # another call, same rule: held
    assert held(pre("git push origin main", cwd="/tmp"))                  # the same text from another folder: held
    assert pre("git  push 'origin' main") == {}                           # the held call, normalised: released once
    assert held(pre("git push origin main"))                              # and not again
    room.busy, room.inflight = False, []                                  # the turn is over
    word()
    assert held(pre("git push origin feature"))
    rows = y.ledger._select("SELECT * FROM approvals ORDER BY id", ())
    main, feature = "git push origin main", "git push origin feature"
    assert [(r["call"], r["cwd"] == str(work), bool(r["approved"]), bool(r["released"])) for r in rows] == [
        (main, True, True, True), (main, True, False, False), (feature, True, False, False),     # the word approves the hold that
        (main, False, False, False), (main, True, False, False), (feature, True, False, False)]  # was there when it was written
    assert [r["decision"] for r in y.ledger.rows(30, "gates")].count("approved") == 1


def test_a_tools_approval_holds_whatever_folder_the_shell_is_in_and_a_shell_commands_only_in_its_own(tmp_path):
    """need 78 of 2026-11-09: a call held with the shell in one folder and tried again from another, as a session resumed
    after a /compact is, back in its work folder. A tool's input is its whole call, so the word releases it there; a shell
    command's words do another thing in another folder (gates.bound_to), so its word holds only where it was held."""
    y, room, ch = setup(tmp_path)
    work = tmp_path / "rooms" / "example-room" / "work"
    send = {"tool_name": "mcp__yerk__send", "tool_input": {"room": "example-quiet", "text": "hi"}}
    push = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}

    def pre(c, cwd):
        return call(y, {"hook_event_name": "PreToolUse", **c, "cwd": str(cwd)})

    def held(out):
        return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def word(mid):
        room.busy, room.inflight = True, [Inbound(mid, "owner", "approve")]
        call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    assert held(pre(send, work / "repo"))
    word("m1")
    assert pre(send, work) == {} and held(pre(send, work / "repo"))       # released from another folder, once
    assert held(pre(push, work / "repo"))
    word("m2")
    assert held(pre(push, work)) and pre(push, work / "repo") == {}        # a command: only from its own folder
    assert gates.bound_to("Bash", "/x") == "/x" and gates.bound_to("mcp__yerk__text", "/x") is None
    assert [r["decision"] for r in reversed(y.ledger.rows(20, "gates"))] == [
        "hold", "approved", "release", "hold", "hold", "approved", "hold", "release"]


def test_approvers_and_external_rules_come_from_yerkd_toml(tmp_path):
    s = gates.settings({"approvers": ["owner", "test-webhook"], "word": "Go",
                        "external": {"deploy": {"tool": "^Bash$", "command": r"^fly\s+deploy\b", "what": "a deploy"}}})
    assert gates.is_word("go!", "test-webhook", s) and gates.is_word("go now", "owner", s)     # the word leads
    assert not gates.is_word("now go", "owner", s) and not gates.is_word("go", "stranger", s)
    own = replace(s, external=gates.room_external(s.external, {"privacy": "owner", "gates_off": ["public-post"]}))
    assert gates.external_hit("Bash", {"command": "git push"}, "r", own) is None
    assert gates.external_hit("Bash", {"command": "fly deploy --now"}, "r", own)[:2] == ("deploy", "a deploy")
    d = gates.Settings()
    for c in ("git -C repo push origin main", "cd repo && git --git-dir=.git push", "gh -R me/x pr create -t y"):
        assert gates.external_hit("Bash", {"command": c}, "r", d)[0] == "public-post", c
    for c in ("git -C repo status", "git log --format=push", "gh pr list"):
        assert gates.external_hit("Bash", {"command": c}, "r", d) is None, c


def test_config_change_writes_a_tamper_row_and_never_blocks(tmp_path):
    y, room, ch = setup(tmp_path)
    f = tmp_path / "settings.json"
    f.write_text('{"hooks": {"Stop": []}}\n')
    ev = {"hook_event_name": "ConfigChange", "source": "project_settings", "file_path": str(f)}
    assert call(y, ev) == {}
    f.write_text('{"hooks": {}}\n{"x": 1}\n')
    assert call(y, ev) == {}
    first, second = reversed(y.ledger.rows(5, "tamper"))
    assert first["sha_before"] is None and first["diff_lines"] == 1 and first["who"] == "example-room:?"
    assert second["sha_before"] and second["sha_after"] != first["sha_after"] and second["diff_lines"] == 3
    assert second["source"] == "project_settings" and second["file"] == str(f) and len(second["diff_sha"]) == 64
    assert "hooks" not in (tmp_path / "tamper").iterdir().__next__().read_text()     # line hashes, never text


def test_a_silent_working_turn_bounces_once_and_only_once_and_a_landed_reply_is_not_sent_again(tmp_path):
    y, room, ch = setup(tmp_path)
    human_turn(room, "did the deploy finish?")
    room.evidence.observe({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "systemctl --user status x"}}]}})
    stop = {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": ""}
    out = call(y, stop)
    assert out["decision"] == "block" and '"did the deploy finish?"' in out["reason"]
    assert call(y, {**stop, "stop_hook_active": True}) == {}                  # Claude Code's own once-guard
    assert call(y, stop) == {}                                                # and ours: once per result
    assert [r["rule"] for r in y.ledger.rows(5, "gates")] == ["silent-ending"]
    room._new_card()                                                          # the next result of the turn
    human_turn(room, "and the backup?")
    room.turn_key = "tk-2"
    y.ledger.delivery_plan("tk-2:0", "example-room", "reply", "it finished at noon")
    y.ledger.delivery_set("tk-2:0", state="sent", message_id="900")
    assert call(y, stop) == {}                                                # something landed: not silent
    assert y.ledger.delivery_plan("tk-2:0", "example-room", "reply", "it finished at noon")["state"] == "sent"
    room.turn_key, room.silent_bounced = "tk-3", False
    assert call(y, {"hook_event_name": "Stop", "stop_hook_active": False}) == {}   # key absent: unknown, allow
    assert call(y, {**stop, "last_assistant_message": "Done, it finished."}) == {}
    room.inflight = [Inbound("r1", "yerk", "relay: worker 1 finished")]
    assert call(y, stop) == {}                                                # the harness's own turn


# The stub rule's two turns, invented, each on the same side of every line the rule draws (STUB_CHARS, twice the final's
# length, words.FILED) as the turns it was built on: first a turn is sent a run's result, reads it, works it out, files it
# and ends on "Filed." (what it worked out never reaches the room); then, asked why, it writes the answer above the call,
# files the rule and ends on the rule line.
REPORT_STEPS = [("say", "The export is back with two rows fewer than last week's. Looking at which two before saying more."),
                ("call", "Read"), ("call", "Bash"), ("call", "Bash"), ("call", "mcp__yerk__remember")]
FILED_ONLY = "Filed. The rest is done too: the invite is sent, the slides are drafted, and only the export job is still running."
ANSWER_ABOVE = [("say", "Because the summary came first and the table never did. Both times the full table was open, and both "
                        "times a line on what it meant went out in its place, and that line missed the column that mattered. "
                        "The table was the answer, and it took a second ask to get it.\n\nFrom here a result goes out as its "
                        "table first, then one line on it if it needs one. Filing that as the rule."), ("call", "mcp__yerk__remember")]
RULE_LINE = "From now on every room puts the table first and its reading after, in one line."


def stream(room, *steps):
    """One result's stream as the room reads it: the previous result ends, then ("say", text) a text block, ("fold", text)
    a message folded in and replayed, and ("call", name) a tool call with its result, in order."""
    room.evidence.observe({"type": "result", "subtype": "success"})
    for i, (kind, value) in enumerate(steps):
        if kind in ("say", "fold"):
            room.evidence.observe({"type": "assistant", "message": {"content": [{"type": "text", "text": value}]}}
                                  if kind == "say" else {"type": "user", "isReplay": True, "message": {"content": value}})
            continue
        room.evidence.observe({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": f"s{i}", "name": value, "input": {}}]}})
        room.evidence.observe({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"s{i}", "content": '{"ok": true}'}]}})


def test_a_final_that_only_reports_a_filing_bounces_once_and_so_does_an_answer_left_above_the_call(tmp_path):
    """The stub rule: both turns bounce, each once, each bounce a shadow row `stub` the morning diff counts; a plain
    short reply after a filing call stands, so does one opening "Noted" (a whole answer, bounced that day while
    "noted" was an opener word), and so does a final whose result's last call ran something."""
    y, room, ch = setup(tmp_path)
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    human_turn(room)
    stream(room, *REPORT_STEPS)
    out = call(y, {**stop, "last_assistant_message": FILED_ONLY})
    assert out["decision"] == "block" and '"Filed. The rest is done too: the invite is sent' in out["reason"]
    assert "Write the whole answer as your final message now" in out["reason"]
    assert call(y, {**stop, "stop_hook_active": True, "last_assistant_message": FILED_ONLY}) == {}   # Claude Code's guard
    assert call(y, {**stop, "last_assistant_message": FILED_ONLY}) == {}                             # and ours: once
    room._new_card()                                                          # the next result
    stream(room, *ANSWER_ABOVE)
    assert call(y, {**stop, "last_assistant_message": RULE_LINE})["decision"] == "block"
    rows = [r["detail"] for r in reversed(y.ledger.rows(20, "shadow")) if r["rule"] == "stub"]
    assert rows == [f"{len(FILED_ONLY)} characters after the remember call, opening as a filing",
                    f"{len(ANSWER_ABOVE[0][1])} characters above the remember call, {len(RULE_LINE)} after it"]
    assert y.ledger.shadow_rules(0, time.time() + 1)["stub"] == 2             # the morning diff's count
    for steps, final in (([("say", "Checking the calendar."), ("call", "mcp__yerk__remember")], "Got it, 9:30 then."),
                         ([("say", "Logging that."), ("call", "mcp__yerk__remember")],
                          "Noted, and that moves the review to Thursday with the same three people on it."),
                         ([("say", "Filing it, then the build."), ("call", "mcp__yerk__remember"), ("call", "Bash")],
                          "The build is green.")):
        room._new_card()
        stream(room, *steps)
        assert call(y, {**stop, "last_assistant_message": final}) == {}, final
    room._new_card()                                  # an answer above a message folded in is lost all the same
    stream(room, ANSWER_ABOVE[0], ("fold", "and keep it to one line"), ("call", "mcp__yerk__remember"))
    assert call(y, {**stop, "last_assistant_message": "Got it, one line from now on."})["decision"] == "block"


def test_a_no_reply_final_is_never_bounced_and_an_empty_one_still_is(tmp_path):
    """watch-note: NO_REPLY is the whole answer of a room reading along with nothing to add (room.py posts nothing), so no Stop
    rule sends it back: not the silent-ending rule, which still bounces an empty final once, and not the stub rule after a
    filing, which still bounces an answer written above the call (the second turn)."""
    y, room, ch = setup(tmp_path)
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    human_turn(room, "squats felt heavy today")
    stream(room, *ANSWER_ABOVE)                         # a long text above a filing call, then the final
    assert call(y, {**stop, "last_assistant_message": "NO_REPLY\n"}) == {}
    out = call(y, {**stop, "last_assistant_message": ""})
    assert out["decision"] == "block" and '"squats felt heavy today"' in out["reason"]
    room._new_card()
    stream(room, *ANSWER_ABOVE)
    assert call(y, {**stop, "last_assistant_message": RULE_LINE})["decision"] == "block"
    assert [r["rule"] for r in y.ledger.rows(5, "gates")] == ["silent-ending"]


# The note rule's fixtures, invented in the shapes measured over 2,571 finals: a reply with its plan above the answer, the
# correction after it, an answer about a colleague (its first two paragraphs), advice to the owner on their own message and a
# rulebook tag alone. A name is only ever in a second paragraph, and the rule reads the first.
PLAN_ABOVE = ("They are reading the plan back to check it. Confirm in one line and fix the one slip: the meeting moved to "
              "the east hall, the time stays. Landed: a yes and the fix, nothing more.\n\n"
              "Nearly. The time is the same, but the meeting is in the east hall now, not the west one, since the west hall "
              "is booked for the fair that week. So the plan reads right with the hall changed.")
OWN_CORRECTION = ("The line above was my own working, sent by mistake; please skip it.\n\n"
                  "The plan is right with one change: the meeting is in the east hall, at the same time.")
ABOUT_A_COLLEAGUE = ("They want the parcel sent on Monday to land before Friday. That is all they asked for, start to end.\n\n"
                     "From the shop file: the shop has 300 example boxes and 12 are out.")
ADVICE_FINAL = "Keep your reply to two lines: the date and the ask, then stop.\n\nHe reads it on his phone between meetings."
TAG_FINAL = "\"Landed: 'Yes. Save.'\" style: confirm and move."


def test_a_note_to_itself_before_the_answer_bounces_once_and_an_answer_that_only_looks_like_one_stands(tmp_path):
    """The note rule (seen live: a turn with no thinking wrote its plan for the reply above the answer, and the room
    posted both): the reply bounces once, a shadow row `note` the morning diff counts, and so does a rulebook tag alone; the
    model's own correction, an answer about a colleague, advice to the owner on their own message and NO_REPLY stand."""
    y, room, ch = setup(tmp_path)
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    human_turn(room)
    assert len(PLAN_ABOVE.split("\n\n")[0]) <= NOTE_CHARS and "\n\n" in PLAN_ABOVE      # a note the rule reads, an answer after it
    assert call(y, {**stop, "stop_hook_active": True, "last_assistant_message": PLAN_ABOVE}) == {}   # Claude Code's guard
    out = call(y, {**stop, "last_assistant_message": PLAN_ABOVE})
    note = PLAN_ABOVE.split("\n\n")[0]
    assert out["decision"] == "block" and f'("{" ".join(note.split())[:80]}")' in out["reason"]
    assert "Thinking is where that goes" in out["reason"] and "Write the answer alone as your final message now" in out["reason"]
    assert call(y, {**stop, "last_assistant_message": PLAN_ABOVE}) == {}                            # and ours: once
    room._new_card()                                                          # the next result: one paragraph, a tag
    assert call(y, {**stop, "last_assistant_message": TAG_FINAL})["decision"] == "block"
    rows = [r["detail"] for r in reversed(y.ledger.rows(20, "shadow")) if r["rule"] == "note"]
    assert rows == [f"a {len(note)}-character note before the answer: a directive and a shape word, and a rulebook tag",
                    f"a {len(TAG_FINAL)}-character note before the answer: a rulebook tag"]
    assert y.ledger.shadow_rules(0, time.time() + 1)["note"] == 2             # the morning diff's count
    advice = ADVICE_FINAL.split("\n\n")[0]
    assert DIRECTIVE.search(advice) and SHAPE.search(advice) and YOU.search(advice)   # it stands on "your" alone
    for steps, final in (([], OWN_CORRECTION), ([("call", "Read")], ABOUT_A_COLLEAGUE),   # that turn read the file it cites
                         ([], ADVICE_FINAL), ([], words.NO_REPLY), ([], TAG_FINAL + " " + "x" * NOTE_CHARS)):
        room._new_card()
        stream(room, *steps)
        assert call(y, {**stop, "last_assistant_message": final}) == {}, final
    assert y.ledger.shadow_rules(0, time.time() + 1)["note"] == 2


def test_session_start_posts_a_reset_line_only_when_a_new_session_replaced_one(tmp_path):
    y, room, ch = setup(tmp_path)
    work = str(tmp_path / "rooms" / "example-room" / "work")
    call(y, {"hook_event_name": "SessionStart", "source": "startup", "session_id": "s1", "cwd": work})
    assert ch.notes == []                                                     # the first session ever
    call(y, {"hook_event_name": "SessionStart", "source": "resume", "session_id": "s1", "cwd": work})
    assert ch.notes == []
    call(y, {"hook_event_name": "SessionStart", "source": "startup", "session_id": "s2", "cwd": work})
    assert ch.notes == []                                                     # s1 never answered: nothing lost
    y.ledger.record(room="example-room", session_id="s2", outcome="ok")
    call(y, {"hook_event_name": "SessionStart", "source": "clear", "session_id": "s3", "cwd": work})
    assert ch.notes == [f"{words.NOTHING} {words.RESET}"]
    assert [(r["gate"], r["decision"]) for r in reversed(y.ledger.rows(5, "gates"))] == [
        ("session", "reset-quiet"), ("session", "reset")]
    hk = hooks.settings_for("http://127.0.0.1:9/hook")
    assert {k for k, v in hk.items() if v[0]["hooks"][0]["type"] == "command"} == {     # never http: a sandboxed
        "UserPromptSubmit", "Stop", "PreToolUse", "PostToolUse", "PostToolUseFailure", "ConfigChange", "SessionStart", "PreCompact"}


def test_session_start_posts_no_reset_line_for_a_room_moved_on_purpose(tmp_path):
    """yerk room freshen: a new session that starts while the room's seed waits (seed.json) is the move's, not a session lost. The
    row says moved and nothing is posted, also at a second move after a way back, whose mark still names the session the room went
    back from; with the seed taken, a later new session is a session lost again, though the move's record (moved.json) still stands."""
    y, room, ch = setup(tmp_path)
    folder = tmp_path / "rooms" / "example-room"
    folder.mkdir(parents=True, exist_ok=True)
    seed = json.dumps({"from": "s1", "copy": "c1", "summary": "what was said", "last_reply": "", "tail": "", "made": 1.0})

    def start(sid, source="startup"):
        call(y, {"hook_event_name": "SessionStart", "source": source, "session_id": sid, "cwd": str(folder / "work")})

    def record(**more):                                                       # the way back's record, as the room keeps it 14 days
        (folder / "moved.json").write_text(json.dumps({"from": "s1", "copy": "c1", "to": "", "at": 1.0, **more}))

    start("s1")
    y.ledger.record(room="example-room", session_id="s1", outcome="ok")
    record()
    (folder / "seed.json").write_text(seed)                                   # the move is made: its seed waits
    assert room._seeding()                                                    # as the room itself reads it
    start("s2")                                                               # the fresh session it seeds; s1 had answered
    assert ch.notes == []
    y.ledger.record(room="example-room", session_id="s2", outcome="ok")
    (folder / "seed.json").unlink()                                           # taken at s2's first answer
    record(to="s2", since=2.0)
    start("s1", "resume")                                                     # the way back: a resume leaves the mark on s2
    record(at=3.0)
    (folder / "seed.json").write_text(seed)                                   # a second move
    start("s3")
    assert ch.notes == []
    y.ledger.record(room="example-room", session_id="s3", outcome="ok")
    (folder / "seed.json").unlink()
    record(at=3.0, to="s3", since=4.0)                                        # the move stands, its seed taken
    start("s4")                                                               # no seed waits: a session lost, told as ever
    assert ch.notes == [f"{words.NOTHING} {words.RESET}"]
    assert [(r["gate"], r["decision"]) for r in reversed(y.ledger.rows(5, "gates"))] == [
        ("session", "moved"), ("session", "moved"), ("session", "reset")]


def test_post_tool_use_adds_each_calls_time_and_failure_to_the_evidence_ledger(tmp_path):
    y, room, ch = setup(tmp_path)
    human_turn(room)
    room.evidence.observe({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/x/a.md"}},
        {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "pytest -q"}}]}})
    call(y, {"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_use_id": "t1", "duration_ms": 7})
    call(y, {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_use_id": "t2", "duration_ms": 4187,
             "error": "Exit code 1\n1 failed"})
    room.evidence.observe({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": "text"},
        {"type": "tool_result", "tool_use_id": "t2", "content": "1 failed"}]}})
    rows = y.ledger._select("SELECT e.*, t.ms, t.failed, t.error FROM evidence e LEFT JOIN tool_times t "   # each call's time
                            "ON e.tool_use_id = t.tool_use_id WHERE e.turn = ? ORDER BY e.id", ("tk-1",))  # and failure
    assert [(r["tool"], r["ms"], r["failed"]) for r in rows] == [("Read", 7, 0), ("Bash", 4187, 1)]
    assert rows[1]["error"].startswith("Exit code 1")


# decision 25: the check is the read
GREPS = [("Grep", {"pattern": "approval", "path": "yerk_ai"}), ("Bash", {"command": "grep -rn approve yerk_ai"}),
         ("Grep", {"pattern": "hold"})]


def turn_of(calls):
    ev = evidence.Evidence()
    for i, (tool, ti) in enumerate(calls):
        ev.observe({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"c{i}", "name": tool,
                                                                  "input": ti}]}})
        ev.observe({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"c{i}",
                                                             "content": "out"}]}})
    return ev


def test_the_first_fixture_nothing_implements_it_with_only_greps_is_flagged_and_with_a_test_run_is_not():
    reply = "I looked through the code for the approval gate. Nothing implements it."
    flagged = evidence.check_claims(reply, turn_of(GREPS), ())
    assert flagged == [("claim", 'behaviour: "Nothing implements it."; tools this turn: Grep x2, Bash(grep) x1')]
    ran = turn_of([*GREPS, ("Bash", {"command": "cd /repo && python -m pytest -q tests/test_gates.py"})])
    assert evidence.check_claims(reply, ran, ()) == []


def test_the_claim_rule_through_shadow_stop_is_ledgered_and_never_blocks(tmp_path):
    y, room, ch = setup(tmp_path)
    human_turn(room, "is the approval gate built?")
    room.evidence = turn_of(GREPS)
    out = call(y, {"hook_event_name": "Stop", "stop_hook_active": False,
                   "last_assistant_message": "Checked: nothing implements it."})
    assert out == {}                                                          # shadow: never a block
    rows = [r for r in y.ledger.rows(10, "shadow") if r["rule"] == "claim"]
    assert len(rows) == 1 and 'behaviour: "Checked: nothing implements it."' in rows[0]["detail"]
    assert "tools this turn: Grep x2, Bash(grep) x1" in rows[0]["detail"]


def test_a_figure_the_room_posted_earlier_in_its_session_counts_as_read_and_what_the_check_never_read_does_not(tmp_path):
    """The live shape: a room's session posted 99.99% and 148,290 in a reply, and
    its turns repeated 99.99% into the next morning, flagged each time as on file in another notes folder or another room's reply.
    A figure the room posted in a reply earlier in the same session counts as read: the Stop check read that reply. What
    the check never read does not count, so its first saying after is checked: narration written before a tool call (in
    the transcript, never posted), the room's note, its send and a failed turn's notice (filed as its own day-log lines, on
    file there and nowhere else), this turn's own reply (posted before its check runs), a reply of an earlier session, and
    a new session's first quote."""
    y, room, ch = setup(tmp_path)
    at = datetime.fromisoformat

    def posted(key, sid, t, text, kind="reply"):  # a part the channel posted: its ledger row, its day-log line, its turn
        if "-s" not in key:                       # a send's key is its turn's, then -s
            y.ledger.record(room="example-room", session_id=sid, turn_key=key, started=t - 30)
        y.ledger.delivery_plan(f"{key}:0", "example-room", kind, text)
        y.ledger.delivery_set(f"{key}:0", state="sent", created=t)
        y.daily.capture("example-room", key, "yerk", text, when=datetime.fromtimestamp(t, timezone.utc))
    posted("t0", "sid-f", at("2026-10-19T21:00:00-04:00").timestamp(), "Run one came in at 4,015 kg.")
    posted("t1", "sid-g", at("2026-10-19T22:21:01-04:00").timestamp(), "Scale two is the best run yet: 148,290 kg against "
           "the weighbridge's 148,304.83, so 99.99% of it.")
    posted("t1-s1", "sid-g", at("2026-10-19T22:21:30-04:00").timestamp(), "The shelf is 2,390 mm.", kind="send")
    posted("t2", "sid-g", at("2026-10-19T22:26:00-04:00").timestamp(), "Not answered: run two stopped at 1,725 rows.", kind="notice")
    y.daily.capture("example-room", "n1", memory.NOTE, "the long shelf is 1,105 mm", when=at("2026-10-19T22:22:00-04:00"))
    y.daily.capture("other-room", "o1", "yerk", "3,260 and 1,472 here too", when=at("2026-10-19T22:30:00-04:00"))   # no line of its own
    memindex.Index(y.memory.index_db, y.memory.scope).sync()
    tool = {"type": "tool_use", "id": "tu1", "name": "Read", "input": {"file_path": "/x/run-two.csv"}}
    (tmp_path / "sid-g.jsonl").write_text("".join(json.dumps(   # Claude Code's rows, stamped in UTC, the last one being written
        {"type": kind, "timestamp": f"{at(t).astimezone(timezone.utc):%Y-%m-%dT%H:%M:%S.000Z}",
         "message": {"role": kind, "content": [{"type": "text", "text": text}, *calls] if kind == "assistant" else text}}) + "\n"
        for t, kind, text, calls in [("2026-10-19T21:53:55-04:00", "user", "how did fable v2 do?", []),
                                     ("2026-10-19T22:20:40-04:00", "assistant", "Checking 3,260 first.", [tool]),
                                     ("2026-10-19T22:21:00-04:00", "assistant", "Scale two: 148,290 kg, 99.99% of the weighbridge.", [])])
        + '{"type": "assistant", "timest')

    def flagged(reply, since, key, sid="sid-g"):
        human_turn(room, "and how close is it?")
        room.turn_key, room.evidence = key, evidence.Evidence()
        room.evidence.started = at(since).timestamp()
        posted(key, sid, room.evidence.started + 20, reply)          # the reply is in the room before its Stop check runs
        last = max([r["id"] for r in y.ledger.rows(1, "shadow")], default=0)
        call(y, {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": reply, "session_id": sid,
                 "transcript_path": str(tmp_path / f"{sid}.jsonl")})
        return sorted(re.match(r"quoted (.+?), on file at", r["detail"])[1] for r in y.ledger.rows(50, "shadow")
                      if r["id"] > last and r["rule"] == "figure")
    assert flagged("Still 99.99% and 148,290 kg. The long shelf is 1,105 mm, then 3,260 and 1,472 and 2,390 and 4,015 and 1,725.",
                   "2026-10-19T22:44:30-04:00", "tk-a") == ["1,105", "1,472", "1,725", "2,390", "3,260", "4,015"]
    assert flagged("99.99% still, the long shelf 1,105 mm, and 3,260 and 2,390.", "2026-10-20T10:34:30-04:00", "tk-b") == []
    SessionTable(tmp_path / "sessions.json").bind("example-room", "sid-h", "one")
    assert flagged("99.99% still.", "2026-10-20T11:00:00-04:00", "tk-c", "sid-h") == ["99.99%"]   # a new session's first saying


CONTROL_REPLIES = [   # known-good replies with the turn that made them: none may be flagged
    ("The tests pass: 12 passed in 1.4 s.", [("Bash", {"command": "python -m pytest -q"})]),
    ("The daemon is running, up since 14:02.", [("Bash", {"command": "yerk status"})]),
    ("We decided to ship the gates in shadow first.", [("mcp__yerk__recall", {"query": "gates decision"})]),
    ("The file says the port is 8471.", [("Read", {"file_path": "/x/yerkd.toml"})]),
    ("It could be the cache; I would check the ledger first.", []),
    ("Want me to run the probe?", []),
    ("Morning. Three things are due today, the first at 10:00.", [("mcp__yerk__recall", {"query": "due"})]),
    ("Sure, here is a shorter version of that line.", []),
    ("The gate blocks it: the test above shows the refusal.", [("Bash", {"command": "pytest -q -k refusal"})]),
    ("Nothing to do here; the room is quiet.", []),
    ("Not implemented yet, from memory, not checked.", []),
    ("Probably still running; I have not looked.", []),
    ("Answer questions, write, plan, and do code work in the working folder.", []),   # the live control's one
]                                                                                     # false alarm, now fixed


def test_the_claim_rule_raises_no_false_alarm_on_the_control_replies():
    hits = [(r, f) for r, calls in CONTROL_REPLIES for f in evidence.check_claims(r, turn_of(calls), ())]
    assert hits == []


# the hooks' own time: a fake Claude Code posting a turn's events to the real endpoint over local HTTP
@pytest.fixture
def served(tmp_path):
    import uvicorn
    y, room, ch = setup(tmp_path)
    app = mcp_server.build(y, y.port, y.hook).streamable_http_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=y.port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield y, room
    server.should_exit = True
    t.join(5)


def post(port, payload):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/hook", json.dumps(payload).encode(),
                                 {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_hook_overhead_per_turn_is_under_150_ms_at_the_95th_percentile(served):
    """The 95th percentile is of the work done, both ends' threads (the process's own time): beside other runs the clock on the wall
    counts theirs too. What a hook waits for is no work, and a wait in every turn shows in the middle turn on the wall."""
    y, room = served
    work = y.state / "rooms" / "example-room" / "work"
    per_turn, done = [], []
    for n in range(20):
        human_turn(room, f"question {n}")
        room.turn_key = f"turn-{n}"
        room.seen[f"question {n}"] = room.inflight[0]
        t0, w0 = time.monotonic(), time.process_time()
        post(y.port, {"hook_event_name": "UserPromptSubmit", "session_id": "sid-g", "prompt": f"question {n}"})
        for i, cmd in enumerate(("ls", "git status", "grep -rn x .")):
            tid = f"{n}-{i}"
            post(y.port, {"hook_event_name": "PreToolUse", "session_id": "sid-g", "tool_name": "Bash", "cwd": str(work),
                          "tool_use_id": tid, "tool_input": {"command": cmd}})
            post(y.port, {"hook_event_name": "PostToolUse", "session_id": "sid-g", "tool_name": "Bash",
                          "tool_use_id": tid, "duration_ms": 3})
        post(y.port, {"hook_event_name": "Stop", "session_id": "sid-g", "stop_hook_active": False,
                      "last_assistant_message": f"Answer {n}."})
        per_turn.append((time.monotonic() - t0) * 1000)
        done.append((time.process_time() - w0) * 1000)
    p95, middle = sorted(done)[18], sorted(per_turn)[9]   # nearest ranks of 20
    time.sleep(0.2)
    y.flush_times()
    per = [ms for _, ms in y.ledger.db.execute("SELECT turn, sum(ms) FROM hook_calls WHERE turn != '' GROUP BY turn ORDER BY 2")]
    assert len(per) == 20 and y.ledger.db.execute("SELECT count(*) FROM hook_calls").fetchone()[0] == 160
    assert p95 < 150 and middle < 150 and per[9] < 150, (p95, middle, per)      # per: the hooks' own time per turn, every event summed


# the board rule (2026-10-21: the owner rooms' status board went out in a person's room); a synthetic board, no one's words
BOARD_FINAL = "\n".join(["Two of the three are set; the third waits on this room.",
                         "☑ The library reminder is set for Monday at 10am",
                         "☐ 🟦 The follow-up check goes in on my next turn",
                         "⛔ 🟨 **Photo album:** this room can't make files yet. Unblocks: allow files here",
                         "> The prints are saved in your notes",
                         "-# 🟦 me · 🟨 you"])
PLAIN_FINAL = ("Two of the three are set: the library reminder comes Monday at 10am, and the follow-up check goes in "
               "next. The photo album has to wait until this room can make files.")


def test_a_status_board_in_a_room_with_people_bounces_once_and_never_in_an_owner_room_while_the_list_is_empty(tmp_path):
    """The board rule: a final with the board's marks in a room with people bounces once, as a shadow row `board`; plain
    sentences stand, and an owner room's board never bounces while [gates] retired_marks is empty, its default."""
    y, room, ch = setup(tmp_path)
    assert y.gates.retired == ()
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    human_turn(room)
    assert call(y, {**stop, "last_assistant_message": BOARD_FINAL}) == {}                       # the owner's room, no list
    room.conf = {**room.conf, "people": [7]}                    # a person besides the owner
    room._new_card()
    assert room.card.people == ""                                             # its card the owner rooms' shape (card-default)
    human_turn(room, "is the library one set?", sender="person")
    out = call(y, {**stop, "last_assistant_message": BOARD_FINAL})
    assert out["decision"] == "block" and "two or three plain sentences" in out["reason"]
    assert "4 lines with a checklist mark, the colour key or what unblocks it" in out["reason"]
    assert call(y, {**stop, "stop_hook_active": True, "last_assistant_message": BOARD_FINAL}) == {}   # Claude Code's guard
    assert call(y, {**stop, "last_assistant_message": BOARD_FINAL}) == {}                            # and ours: once
    rows = [r["detail"] for r in reversed(y.ledger.rows(20, "shadow")) if r["rule"] == "board"]
    assert rows == ["4 lines with a checklist mark, the colour key or what unblocks it"]
    assert y.ledger.shadow_rules(0, time.time() + 1)["board"] == 1             # the morning diff's count
    room._new_card()                                                          # the next result
    human_turn(room, "and the album?", sender="person")
    assert call(y, {**stop, "last_assistant_message": PLAIN_FINAL}) == {}
    for line in BOARD_FINAL.splitlines()[1:4] + ["- ☐ a dashed item", "it unblocks: the files"]:
        assert words.BOARD_LINE.search(line), line
    for line in ("> The prints are saved in your notes", "Book it in mid-July, about two months ahead.", "A 🟦 blue door"):
        assert not words.BOARD_LINE.search(line), line


# the retired-marks rule ([gates] retired_marks), in every room without people; a synthetic list, no one's words: the marks
# after a list number, where BOARD_LINE never looks, and a colour key under the list
MARKS = {"retired_marks": ["☐", "☑", "🟦", "🟨"]}
SQUARES_FINAL = "\n".join(["Where the move stands:",
                           "1. 🟦 **Van booked.** It comes Saturday at 9am",
                           "2. 🟨 **Keys back.** The old keys go to the office by Friday",
                           "-# 🟦 me · 🟨 you"])
NUMBERED_FINAL = "\n".join(SQUARES_FINAL.splitlines()[:3])                     # the same list with no key line
LIST_FINAL = "1. **Van booked.** I booked it for Saturday at 9am.\n2. **Keys back.** You take the old keys to the office by Friday."


def test_a_retired_mark_bounces_once_in_an_owner_room_and_once_in_the_machine_room_when_the_list_holds_one(tmp_path):
    """The retired-marks rule: with [gates] retired_marks set, a final holding one of them in a room without people bounces
    once before it is posted, as a shadow row `retired`; the second attempt goes out as written, and a plain list stands."""
    y, room, ch = setup(tmp_path, MARKS)
    assert y.gates.retired == ("☐", "☑", "🟦", "🟨")
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    for conf in (room.conf, {**room.conf, "role": "machine"}):                  # an owner room, then the machine room
        room.conf = conf
        room._new_card()
        human_turn(room)
        out = call(y, {**stop, "last_assistant_message": SQUARES_FINAL})
        assert out["decision"] == "block" and out["reason"] == words.RETIRED.format(found="3 lines with 🟦 🟨")
        assert "plain numbered list" in out["reason"] and out["reason"].endswith("write that as your final message now.")
        assert call(y, {**stop, "stop_hook_active": True, "last_assistant_message": SQUARES_FINAL}) == {}   # Claude Code's guard
        assert call(y, {**stop, "last_assistant_message": SQUARES_FINAL}) == {}                            # and ours: once
    rows = [r["detail"] for r in reversed(y.ledger.rows(20, "shadow")) if r["rule"] == "retired"]
    assert rows == ["3 lines with 🟦 🟨"] * 2
    assert y.ledger.shadow_rules(0, time.time() + 1)["retired"] == 2             # the morning diff's count
    room._new_card()                                                            # the next result
    human_turn(room)
    assert call(y, {**stop, "last_assistant_message": LIST_FINAL}) == {}         # what it asks for stands


def test_the_numbered_squares_with_no_key_line_bounce_and_the_bounce_says_how_many_lines(tmp_path):
    """A mark counts anywhere in a line: after a list number (the shape the board's BOARD_LINE never sees), after a dash, mid
    line, with or without its emoji variation selector; each line holding one counts once, and the bounce says how many."""
    y, room, ch = setup(tmp_path, MARKS)
    assert not any(words.BOARD_LINE.search(x) for x in NUMBERED_FINAL.splitlines())
    human_turn(room)
    out = call(y, {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": NUMBERED_FINAL})
    assert out["decision"] == "block" and "(2 lines with 🟦 🟨)" in out["reason"]
    for text, found in (("- ☐ a dashed item", "1 line with ☐"), ("Done ☑ and next ☐ on one line", "1 line with ☐ ☑"),
                        ("☑\ufe0f with its selector\nplain\n🟨 and a third", "2 lines with ☑ 🟨")):
        room._new_card()
        assert room.retired_check(False, text, y.gates.retired) == (words.RETIRED.format(found=found), found), text


def test_a_retired_mark_inside_a_fenced_block_does_not_count(tmp_path):
    """A fenced block (an inline one, and an unclosed one running to the end, as memory.fenced reads it) is never counted;
    a mark outside it still is."""
    y, room, ch = setup(tmp_path, MARKS)
    logged = "The queue reads:\n```log\n🟦 job 4 queued\n☑ job 3 done\n```\nNothing else changed."
    human_turn(room)
    assert call(y, {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": logged}) == {}
    for text in ("Inline ```🟦 here``` only", "An open block:\n```\n🟦 runs to the end"):
        room._new_card()
        assert room.retired_check(False, text, y.gates.retired) is None, text
    room._new_card()
    assert room.retired_check(False, f"{logged}\n🟨 one outside", y.gates.retired)[1] == "1 line with 🟨"


def test_an_empty_list_means_no_bounce_and_the_list_must_be_a_list_of_marks(tmp_path):
    y, room, ch = setup(tmp_path, {"retired_marks": []})
    assert y.gates.retired == () == gates.settings({}).retired == gates.settings(None).retired
    human_turn(room)
    assert call(y, {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": SQUARES_FINAL}) == {}
    assert room.retired_check(False, SQUARES_FINAL, ()) is None
    assert not [r for r in y.ledger.rows(20, "shadow") if r["rule"] == "retired"]
    assert gates.settings({"retired_marks": ["☑\ufe0f", " ", ""]}).retired == ("☑",)      # its selector off, a blank dropped
    with pytest.raises(SystemExit, match="must be a list of marks"):
        gates.settings({"retired_marks": "🟦 me"})                              # one string would be read letter by letter


def test_a_room_with_people_keeps_the_board_rule_unchanged_with_the_list_set(tmp_path):
    y, room, ch = setup(tmp_path, MARKS)
    room.conf = {**room.conf, "people": [7]}
    room._new_card()
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    human_turn(room, "is the van set?", sender="person")
    assert call(y, {**stop, "last_assistant_message": NUMBERED_FINAL}) == {}       # the board's marks miss it, as before
    room._new_card()
    human_turn(room, "and the album?", sender="person")
    out = call(y, {**stop, "last_assistant_message": BOARD_FINAL})
    assert out["reason"] == words.BOARD.format(found="4 lines with a checklist mark, the colour key or what unblocks it")
    assert {r["rule"] for r in y.ledger.rows(20, "shadow")} & {"board", "retired"} == {"board"}
    room._new_card()
    assert room.retired_check(False, SQUARES_FINAL, y.gates.retired) is None      # never in a room with people


def test_the_owners_word_counts_alone_or_as_the_first_word_and_never_inside_a_sentence():
    s = gates.settings({})
    yes = ("approve", "Approve.", "APPROVE!", "approve the post", "Approve, go ahead")
    no = ("", "I approve", "don't approve", "approved", "approves it", "the approve")
    assert all(gates.is_word(p, "owner", s) for p in yes)
    assert not any(gates.is_word(p, "owner", s) for p in no)
    assert not gates.is_word("approve the post", "test-webhook", s)      # not an approver


def test_an_owner_rooms_send_to_the_machine_room_needs_no_word_and_a_family_rooms_still_does():
    d = gates.Settings()
    rooms = {"main": {"privacy": "owner"}, "family-room": {"privacy": "family"}, "ops": {"role": "machine"}, "other": {}}

    def send(frm, to, r=rooms):
        return gates.external_hit("mcp__yerk__send", {"room": to, "text": "x"}, frm, d, r)

    assert send("main", "ops") is None                          # the owner's own line to the machine room
    assert send("family-room", "ops")[0] == "send-elsewhere"              # a family room's still holds
    assert send("main", "other")[0] == "send-elsewhere"         # any other room still holds
    assert send("main", "ops", None)[0] == "send-elsewhere"     # no rooms.toml in hand: unchanged


ADMIN_ROOMS = {"main": {"privacy": "owner", "channel": "discord:1001"}, "other": {}, "family-room": {"privacy": "family"},
               "ops": {"role": "machine"}}
FERN = {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern."}
BOOKINGS = (("schedule", FERN), ("schedule", {**FERN, "kind": "agent"}), ("schedule", {**FERN, "kind": "script", "what": "echo a new letter",
                                                                                        "deliver": "tell"}),
            ("worker", {"action": "start", "brief": "Tidy the example notes."}))


def reach(tool, frm, s=None, **ti):
    """The gate's read of a `schedule` or `worker` call from room `frm`, rooms.toml's rooms as ADMIN_ROOMS (need 184: an owner
    room that is not sealed books jobs and starts workers for any room, and what they bring lands there, a script's output
    posted as is, a note's or a watch's turn in that room's session, a worker's card and result, with no gate on it)."""
    return gates.external_hit(f"mcp__yerk__{tool}", ti, frm, s or gates.Settings(), ADMIN_ROOMS)


def test_a_job_booked_in_another_room_waits_for_the_word_as_a_send_there_does():
    """A note, an agent job or a watch booked for another owner room or a room with people is held as a send there is, in
    plain words naming the room."""
    for tool, ask in BOOKINGS[:3]:
        for to in ("other", "family-room"):
            assert reach(tool, "main", **ask, room=to)[:2] == ("schedule-elsewhere", f"a job booked in another room ({to})"), (ask, to)


def test_a_worker_started_for_another_room_waits_for_the_word_as_a_send_there_does():
    for to in ("other", "family-room"):
        assert reach("worker", "main", **BOOKINGS[3][1], room=to)[:2] == ("worker-elsewhere", f"a worker started for another room ({to})"), to


def test_a_job_or_a_worker_for_its_own_room_or_an_owner_rooms_machine_room_never_waits():
    """Its own room by name, by channel (with or without its kind) or with no `room` is no other room, and an owner room's
    line to the machine room stays in the in-group, as for a send."""
    for tool, ask in BOOKINGS:
        for own in ({"room": "main"}, {"room": "discord:1001"}, {"room": "1001"}, {}):
            assert reach(tool, "main", **ask, **own) is None, (tool, own)
        assert reach(tool, "main", **ask, room="ops") is None, tool


def test_a_remove_a_list_a_stop_or_a_report_naming_another_room_never_waits():
    for action in ("remove", "list", "stop"):                              # what books nothing never waits
        assert reach("schedule", "main", action=action, name="fern", room="other") is None, action
    for action in ("list", "stop", "report"):
        assert reach("worker", "main", action=action, id="abc123", room="family-room") is None, action


def test_gates_off_turns_the_job_or_the_worker_rule_off_by_its_own_name_alone():
    """In an owner room (main) whose gates_off names them; "other" is an owner room."""
    def off(*names):
        return gates.Settings(external=gates.room_external(gates.EXTERNAL, {**ADMIN_ROOMS["main"], "gates_off": list(names)}))
    for tool, ask in BOOKINGS:
        rule = f"{tool}-elsewhere"
        assert reach(tool, "main", off(rule), **ask, room="other") is None, rule
        assert reach(tool, "main", off("send-elsewhere"), **ask, room="other")[0] == rule


def test_a_job_or_a_worker_for_another_room_held_through_the_hook_runs_once_after_the_word(tmp_path):
    """The hold reaches the room as a send's does: the call is refused with the held line naming the room, the owner's word in
    the running turn releases that same call once, and the next one waits again; the room's own job or worker never waits."""
    y, room, ch = setup(tmp_path)
    book = {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern."}
    for n, (tool, ti, what) in enumerate((("mcp__yerk__schedule", book, "a job booked in another room"),
                                          ("mcp__yerk__worker", {"action": "start", "brief": "Tidy the example notes."},
                                           "a worker started for another room"))):
        there = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {**ti, "room": "example-quiet"}}
        out = call(y, there)["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"].startswith(f"Held: {what} (example-quiet)")
        assert ch.notes[-1].startswith(f"{words.WORKING} held: {what} (example-quiet)\nsay approve here to let it run once\n")
        room.busy, room.inflight = True, [Inbound(f"m{n}", "owner", "approve")]
        call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
        assert call(y, there) == {}                                         # released, once
        assert call(y, there)["hookSpecificOutput"]["permissionDecision"] == "deny"     # the next one waits again
        assert call(y, {**there, "tool_input": {**ti, "room": "example-room"}}) == {} == call(y, {**there, "tool_input": ti})
    assert [r["decision"] for r in reversed(y.ledger.rows(20, "gates"))] == ["hold", "approved", "release", "hold"] * 2


def test_a_final_holding_a_filing_report_bounces_once_with_the_readability_sentence_and_the_rest_kept(tmp_path):
    """The filing rule (2026-11-09, the owner: a rule rewritten, then "Filed: ..." told back): after a filing call, a final
    holding a filing report bounces once, quoting the Claude docs' readability sentence and asking for the rest of the answer;
    a final with no report stands, and so does one in a result that filed nothing."""
    y, room, ch = setup(tmp_path)
    stop = {"hook_event_name": "Stop", "stop_hook_active": False}
    told = "The build is green and the review moved to Thursday.\n\nFiled: rules.md:115, the rule now says so."
    for final in (told, "The build is green. I've filed it under the release job.", "Logged, and the build is green."):
        room._new_card()
        stream(room, ("say", "Filing it, then the build."), ("call", "mcp__yerk__remember"), ("call", "Bash"))
        out = call(y, {**stop, "last_assistant_message": final})
        assert out["decision"] == "block" and "for a reader who didn't see any of that" in out["reason"], final
        assert "every word of it but the filing report" in out["reason"]
        assert call(y, {**stop, "last_assistant_message": final}) == {}                             # once
    assert sorted(r["detail"] for r in y.ledger.rows(20, "shadow") if r["rule"] == "filing") == [
        "a filing report: Filed: rules.md:115, the rule now says so.", "a filing report: Logged, and the build is green.",
        "a filing report: The build is green. I've filed it under the release job."]
    room._new_card()
    stream(room, ("say", "Checking."), ("call", "Bash"))
    assert call(y, {**stop, "last_assistant_message": "Filed under taxes, the 2025 receipts are in the blue folder."}) == {}
    room._new_card()
    stream(room, ("say", "Filing it."), ("call", "mcp__yerk__remember"))
    assert call(y, {**stop, "last_assistant_message": "The review is Thursday at 9:30 with the same three people."}) == {}
