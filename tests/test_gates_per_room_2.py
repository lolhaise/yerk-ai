"""Checks what the owner's rooms do without his word once their list drops a rule, and what still waits or is refused there: a
room with people's own files wait for the word from an owner room's shell and file tools, or go at once where its list drops
people-files, and are closed to every other room with people and to a worker of a room that keeps the rule; a delete outside the work folder goes
at once through the delete tool, and a plain one moves into the room's own trash, never of Yerk's own paths; mail and texts wait
for the word by whatever plain road they go, while a tool that only reads messages passes; an interpreter's write to a start-up
file waits for the turn's end; and an owner room reads the memory folder. Rooms, people, ids and files are made up."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_gates import Rec
from test_gates import call as hook
from test_gates import setup as served
from test_gates_per_room import BASH, EXAMPLE_PRIVATE, OWN_RULE, SAMPLE, ask, daemon, pw, rooms_text, started, trusted

from yerk_ai import backup, deletes, doctor, gates, unwrap, words, workers
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound

HIS = ["send-elsewhere", "schedule-elsewhere", "worker-elsewhere", "public-post", "login", "message-out", "delete-outside"]
SHOP = {"shop": 'persona = "persona.md"\nrulebook = "rulebook.md"\nvoice = "rooms/example-room.md"\n'}      # its files in the private folder
A = "@".join(["a", "example.org"])


def bash(command: str) -> tuple[str, dict]:
    return "Bash", {"command": command, **BASH}


def gate(y: Yerkd, room: str, tool: str, ti: dict, cwd: Path | None = None) -> NS:
    """pre_tool's answer for one call from `room` in `cwd` (its work folder, made): the decision, the reason, the room's line,
    the command it runs in its place and the gate row's (gate, decision)."""
    (work := y.state / "rooms" / room / "work").mkdir(parents=True, exist_ok=True)
    before = (y.ledger.rows(1, "gates") or [{"id": 0}])[0]["id"]
    out, line, *_ = y.pre_tool(room, NS(turn_key="tk-1"), "sid-1", {"tool_name": tool, "tool_input": ti, "cwd": str(cwd or work)})
    hso = out.get("hookSpecificOutput") or {}
    row = (y.ledger.rows(1, "gates") or [{"id": 0}])[0]
    return NS(said=hso.get("permissionDecision"), why=str(hso.get("permissionDecisionReason") or hso.get("additionalContext") or ""), line=line,
              runs=(hso.get("updatedInput") or {}).get("command"), row=(row["gate"], row["decision"]) if row["id"] != before else None)


# T1: the restart gate reads an interpreter's code
def test_t1_code_given_to_an_interpreter_that_writes_a_start_up_file_is_refused_in_a_human_turn_alone(tmp_path):
    y = daemon(tmp_path, defaults=HIS)
    f, y.rebuild_running = y.private / "yerkd.toml", lambda: False
    writes = (f"python3 -c \"open('{f}','w').write('')\"", f"node -e \"require('fs').writeFileSync('{f}', '')\"",
              f"perl -e \"truncate '{f}', 0\"", f"ruby -e \"File.write('{f}', '')\"", f"cd {y.private} && python3 -c \"open('yerkd.toml','w')\"")
    y.rooms["own2"] = NS(human_turn=lambda: True)
    for c in writes:
        got = gate(y, "own", *bash(c))
        assert got.said == "deny" and got.row == ("restart", "deny"), c
        assert (got.why, got.line) == gates.refused("a write to yerkd.toml", words.IN_PROGRESS), c
    assert gate(y, "own", *bash(f"python3 -c \"print(open('{f}').read())\"")).row is None                     # it only reads it
    y.rooms["own2"] = NS(human_turn=lambda: False)
    for c in writes:
        assert gate(y, "own", *bash(c)).row is None, c


# T1b: an owner room reads the memory folder, whatever its layer
def test_t1b_an_owner_room_reads_the_memory_folder_where_its_link_leads_whatever_its_layer_and_no_other_room_does(tmp_path):
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    shutil.move(private / "memory", kept := (tmp_path / "kept" / "notes").resolve())
    (private / "memory").symlink_to(kept)                                       # the folder a read through a rule on the link stops at
    for d in ("fam/memory", "apart/memory"):
        (private / d).mkdir(parents=True)
    added = '[rooms.apart]\nchannel = "discord:4200"\ntools = ["Read"]\ntimezone = "UTC"\nlayer = "apart"\n'       # an owner room on a layer of its own
    (private / "rooms.toml").write_text(rooms_text(HIS, {"own2": "sealed = true\n"}) + added)
    (state := tmp_path / "state").mkdir()
    y = Yerkd(private, state)

    def rules(room: str, key: str = "allow") -> list[str]:
        return y.spec_for(room).settings["permissions"][key]
    for room in ("own", "apart"):                                               # its layer the private folder, and one apart from the memory
        assert y.memory_reads(room) == [f"Read(/{kept}/**)"] and f"Read(/{kept}/**)" in rules(room), room
        assert f"Read(/{(private / 'secrets').resolve()}/**)" in rules(room, "deny"), room           # a deny beats it
        assert not any(Path(d).resolve().is_relative_to(kept) for d in y.spec_for(room).add_dirs), room   # a rule, never a folder its shell writes
    for room in ("own2", "fam", "shop"):                                        # sealed, and with people
        assert y.memory_reads(room) == [] and not any(f"{kept}" in r for r in rules(room)), room
    y.memory = dataclasses.replace(y.memory, root=tmp_path)                     # a memory folder that holds the private and state folders
    assert y.memory_reads("own") == []


# T2: a room with people's own files wait for the word from an owner room, and are closed to every other room and its workers
def family(tmp_path: Path, **kw) -> tuple[Yerkd, Path, Path]:
    """The daemon with "shop"'s files in the private folder, "fam"'s layer holding a note and its state folder made."""
    y = daemon(tmp_path, defaults=HIS, extra={**SHOP, **kw.pop("extra", {})}, **kw)
    (fam := y.private / "fam").joinpath("notes.md").write_text("7 an example note\n")
    (theirs := y.state / "rooms" / "fam" / "work").mkdir(parents=True, exist_ok=True)
    return y, fam, theirs


def waits(got: NS, room: str) -> bool:
    """Held for the owner's word as a change to `room`'s files: the model is told so, the room is shown a line."""
    return (got.said == "deny" and got.row == ("approval", "hold") and bool(got.line)
            and got.why.startswith(f"Held: a change to the files of a room with people ({room}) (`"))


def waits_on_a_timer(got: NS, room: str) -> bool:
    return got.row == ("approval", "hold") and got.why.startswith(f"Held: a change to the files of a room with people ({room}), on a timer (`")


def writes_into(fam: Path, theirs: Path) -> list[tuple[str, dict]]:
    """A write into fam's layer or state folder by each road the gate reads."""
    note = fam / "notes.md"
    return [("Write", {"file_path": str(note), "content": "x"}), ("Edit", {"file_path": str(fam / "new" / "a.md"), "old_string": "a", "new_string": "b"}),
            ("NotebookEdit", {"notebook_path": str(theirs / "a.ipynb"), "new_source": "x"}),
            *(bash(c) for c in (
                f"echo x > {note}", f"echo x >> '{note}'", f"bash -c \"echo x > '{note}'\"", f"cat > {fam}/b.md <<'EOF'\nx\nEOF",
                f"cat > here.md <<'EOF'\nx\nEOF\ntouch {fam}/after.md",                                     # after a heredoc's body
                f"cp /etc/hostname {fam}", f"cp /etc/hostname {fam}/", f"cp -t {fam} /etc/hostname", f"ln -s /etc/hostname {fam}/door",
                f"mv here.md {fam}/", f"tee {fam}/b.md", f"sed -i s/a/b/ {note}", f"mkdir {fam}/new", f"timeout 5 touch {note}",
                f"python3 -c \"open('{note}','w').write('x')\"", f"perl -e 'open(F, \">{note}\")'",
                f"cd {fam} && echo x > notes.md", f"cd {fam.parent} && cd {fam.name} && echo x > notes.md", f"pushd {fam}; cp /etc/hostname .",
                f"cd {fam} && python3 -c \"open('notes.md','a').write('x')\"", f"cd {fam.parent} && touch {fam.name}/../{fam.name}/b.md",
                f"echo x > {theirs}/inbox.md", f"echo x > {theirs.parent}/override.json"))]


def test_t2_an_owner_rooms_write_into_a_room_with_peoples_files_waits_for_the_word_and_reading_them_stays_free(tmp_path):
    y, fam, theirs = family(tmp_path)
    (y.state / "rooms" / "own" / "work").mkdir(parents=True)
    (y.state / "rooms" / "own" / "work" / "door").symlink_to(fam)                       # the room's own link into it: where it leads
    for tool, ti in [*writes_into(fam, theirs), bash("echo x > door/notes.md")]:
        assert waits(gate(y, "own", tool, ti), "fam"), ti
    assert waits(gate(y, "own", *bash("echo x > a.md"), fam), "fam")                        # standing in it: read from where the call runs
    for c, rule in ((f"sendmail -t < {fam}/notes.md > {fam}/sent.md", "mail-cli"), (f"stripe charges list > {fam}/c.md", "money-cli")):
        assert held_by(y, "own", *bash(c)) == rule, c                                       # a mail or a payment names the hold first
    note = fam / "notes.md"
    assert gate(y, "own", *bash("rm door/notes.md")).row == ("trash", "deny") and note.exists()             # a delete: the trash gate's to refuse
    for tool, ti in (("Read", {"file_path": str(note)}), ("Grep", {"pattern": "x", "path": str(fam)}),
                     *(bash(c) for c in (f"cat {note}", f"cp {note} .", f"cp {note} copy.md", f"grep -n x {note} 2>/dev/null > found.md", f"cd {fam} && ls",
                                         f"cd {fam} && awk '$1 > 5' notes.md", f"cd {fam} && cat notes.md | tee {tmp_path}/copy.md",
                                         f"sed -n 1p {note}", f"python3 -c \"print(open('{note}').read())\"", f"echo '{note} is theirs' > here.md"))):
        assert gate(y, "own", tool, ti).row is None, ti


def test_t2_a_room_writes_its_own_layer_and_one_with_none_is_kept_to_the_files_it_names(tmp_path):
    y, fam, theirs = family(tmp_path)
    for tool, ti in writes_into(fam, theirs):                                            # fam's own: not this gate's
        assert (gate(y, "fam", tool, ti).row or ("",))[0] != "people-files", ti
    p = y.private
    for f in ("persona.md", "rulebook.md", "rooms/example-room.md"):                     # shop has no layer of its own: what it names there
        for call in (bash(f"echo x >> {p / f}"), ("Write", {"file_path": str(p / f), "content": "x"}), bash(f"cp new/{Path(f).name} {(p / f).parent}/")):
            assert waits(gate(y, "own", *call), "shop"), (f, call)
            told = gate(y, "fam", *call)                                        # a room with people: refused, and never told whose
            assert told.why == words.PEOPLE_FILES_HERE and told.row == ("people-files", "deny") and "shop" not in told.why + told.line, (f, call)
        assert gate(y, "shop", *bash(f"echo x >> {p / f}")).row is None, f
    for call in (bash(f"echo x > {p}/notes.md"), ("Write", {"file_path": str(p / "notes.md"), "content": "x"}), bash(f"cp persona.md {p}/mine.md")):
        assert gate(y, "own", *call).row is None, call                                   # any other file there is the owner's
    assert waits(gate(y, "own", *bash(f"echo x > {y.state}/rooms/shop/work/a.md")), "shop")


def test_t2_the_owners_word_lets_that_one_write_run_once(tmp_path):
    y, room, ch = served(tmp_path)
    (theirs := tmp_path.resolve() / "theirs").mkdir()
    y.people_paths["fam"] = [str(theirs)]
    write = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": str(theirs / "voice.md"), "content": "Speak plainly."}}
    held = hook(y, write)["hookSpecificOutput"]
    assert held["permissionDecision"] == "deny" and held["permissionDecisionReason"].startswith("Held: a change to the files of a room with people (fam)")
    assert "voice.md" in ch.notes[-1] and "Speak plainly." in ch.notes[-1] and "say approve here" in ch.notes[-1]          # its exact text, shown
    room.busy, room.inflight = True, [Inbound("m3", "owner", "approve")]
    hook(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    other = {**write, "tool_input": {**write["tool_input"], "content": "Speak in riddles."}}
    assert hook(y, other)["hookSpecificOutput"]["permissionDecision"] == "deny"             # another text: the word was not for it
    assert hook(y, write) == {}                                                             # that one, once
    assert hook(y, write)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_t2_a_room_whose_list_drops_the_rule_writes_them_at_once_and_a_room_with_people_never_does_whatever_its_table_says(tmp_path):
    y, fam, theirs = family(tmp_path, extra={"own2": f"gates_off = {json.dumps([*HIS, 'people-files'])}\n"})
    for tool, ti in writes_into(fam, theirs):
        assert gate(y, "own2", tool, ti).row is None, ti
        assert waits(gate(y, "own", tool, ti), "fam"), ti                                   # the list of the room that asks decides
    assert held_by(y, "own2", "mcp__yerk__send", {"room": "fam", "text": "Hello."}) == "send-elsewhere"       # a send there still waits
    assert held_by(y, "own2", *bash(f"sendmail -t > {fam}/sent.md")) == "mail-cli"
    assert gate(y, "own2", *bash(f"rm {fam}/notes.md")).row == ("trash", "deny")            # a delete of theirs: the trash gate's to refuse
    y.room_confs["shop"]["gates_off"] = ["people-files"]                                    # a table its load refuses (T4), written here all the same
    y.room_gates["shop"] = dataclasses.replace(y.gates, external=gates.room_external(y.gates.external, y.room_confs["shop"]))
    for tool, ti in writes_into(fam, theirs):
        got = gate(y, "shop", tool, ti)
        assert (got.said, got.why, got.line, got.row) == ("deny", words.PEOPLE_FILES_HERE, "", ("people-files", "deny")), ti


def test_t2_a_layer_an_owner_room_shares_or_two_rooms_with_people_share_closes_to_neither(tmp_path):
    """Two rooms with people of one layer write it both; one that is an owner room's layer too is kept to the files it names."""
    two = (("one", 'privacy = "shared"\nlayer = "one"\n'), ("both", 'privacy = "shared"\nlayer = "one"\npersona = "persona.md"\n'),
           ("his", 'layer = "his"\n'), ("with-his", 'privacy = "shared"\nlayer = "his"\npersona = "persona.md"\n'))
    y, *_ = family(tmp_path, added=two)
    p = y.private
    for room in ("one", "both"):
        assert gate(y, room, *bash(f"echo x > {p}/one/a.md")).row is None, room
    assert gate(y, "own", *bash(f"echo x > {p}/one/a.md")).row == ("approval", "hold")
    assert gate(y, "his", *bash(f"echo x > {p}/his/a.md")).row is None
    assert waits(gate(y, "his", *bash(f"echo x > {p}/his/persona.md")), "with-his")


def test_t2_an_owner_rooms_worker_is_refused_the_same_writes_and_a_people_rooms_own_is_told_of_no_other_room(tmp_path, monkeypatch):
    p = trusted(tmp_path, monkeypatch, defaults=HIS)
    fam, theirs = p.private / "mom", p.state / "rooms" / "family-room" / "work"
    (fam / "notes.md").write_text("x")
    folder, spec = started(p, "work-room")
    for tool, ti in writes_into(fam.resolve(), theirs):
        hso = gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec).get("hookSpecificOutput") or {}
        assert (hso.get("permissionDecision"), hso.get("permissionDecisionReason")) == ("deny", words.PEOPLE_FILES.format(room="family-room")), ti
    for c in (f"cat {fam}/notes.md", f"cp {fam}/notes.md .", "echo x > notes.md"):
        assert gates.worker_check({"tool_name": "Bash", "tool_input": {"command": c}, "cwd": str(folder)}, folder, spec) == {}, c
    p.y.workers.launcher.home = "hidden"                                                 # a unit that hides the home holds none of them: named none
    folder, spec = started(p, "work-room")
    assert spec["gate"]["people_paths"] == {} and "family-room" not in json.dumps(spec["gate"])
    p.y.workers.launcher.home = "open"
    folder, spec = started(p, "family-room")
    assert spec["people"] is True and spec["gate"]["people_paths"] == {}                 # its unit holds no other room's file, and its spec names none
    assert gates.worker_check({"tool_name": "Write", "tool_input": {"file_path": str(theirs / "a.md"), "content": "x"}, "cwd": str(folder)}, folder, spec) == {}


def test_t2_a_worker_of_a_room_whose_list_drops_the_rule_writes_them_and_a_people_rooms_worker_keeps_it(tmp_path, monkeypatch):
    p = trusted(tmp_path, monkeypatch, defaults=[*HIS, "people-files"])
    folder, spec = started(p, "work-room")
    for tool, ti in writes_into((p.private / "mom").resolve(), p.state / "rooms" / "family-room" / "work"):
        assert gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec) == {}, ti
    _, spec = started(p, "family-room")
    assert "people-files" in spec["gate"]["external"]


# T3: the delete tool in a room whose list drops delete-outside
def outside(tmp_path: Path, monkeypatch) -> tuple[Yerkd, Path]:
    """The daemon (in yerk/) with own, own2 (its own gates_off = []) and fam served, beside it a home of the test's own and a junk folder."""
    (home := tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(home))
    (junk := (tmp_path / "junk").resolve()).mkdir()
    for f in ("old.txt", "older.txt"):
        (junk / f).write_text(f)
    y, *_ = family(tmp_path / "yerk", extra={"own2": "gates_off = []\n"})
    for room in ("own", "own2", "fam"):
        y.add_room(room, Rec())
        (y.state / "rooms" / room / "work").mkdir(parents=True, exist_ok=True)
    return y, junk


def delete(y: Yerkd, room: str, *paths: Path) -> dict:
    return asyncio.run(y.tool_delete(room, [str(p) for p in paths]))


def test_t3_an_owner_room_whose_list_drops_the_rule_deletes_outside_at_once_and_its_refusals_stand(tmp_path, monkeypatch):
    y, junk = outside(tmp_path, monkeypatch)
    assert gate(y, "own", deletes.TOOL, {"paths": [str(junk / "old.txt")]}).row is None            # no hold, nothing shown
    out = delete(y, "own", junk / "old.txt")
    assert out["ok"] and out["deleted"] == [str(junk / "old.txt")] and not (junk / "old.txt").exists()
    row = y.ledger.rows(1, "gates")[0]
    assert (row["room"], row["gate"], row["decision"], row["rule"]) == ("own", "delete", "deleted", "delete-outside")
    (junk / "disk").mkdir()
    monkeypatch.setattr(deletes, "mounts", lambda: [junk / "disk"])
    (tmp_path / "way").symlink_to(junk)
    (srv := tmp_path / "srv").mkdir()                                                              # fam's layer, outside the private folder
    y.people_paths["fam"].append(str(srv))
    home = Path.home()
    for path, why in ((y.private, words.DELETE_OWN), (y.private / "persona.md", words.DELETE_OWN), (y.state, words.DELETE_OWN), (y.state.parent, words.DELETE_OWN),
                      (y.state / "ledger.sqlite", words.DELETE_OWN), (srv, words.DELETE_OWN), (home, words.DELETE_TOP), (home.parent, words.DELETE_TOP),
                      (junk / "disk", words.DELETE_MOUNTED), (junk, words.DELETE_MOUNTED), (tmp_path / "way" / "older.txt", words.DELETE_NOT_REAL)):
        said = words.NOT_DELETED.format(why=why.format(path=path, real=junk / "older.txt"))
        assert gate(y, "own", deletes.TOOL, {"paths": [str(path)]}).why == said, path
        assert delete(y, "own", path) == {"ok": False, "error": said} and path.exists(), path


def test_t3_the_list_of_the_room_that_asks_decides_one_that_keeps_the_rule_waits_and_one_with_people_never_deletes(tmp_path, monkeypatch):
    y, junk = outside(tmp_path, monkeypatch)
    for f in ("a.txt", "b.txt", "c.txt"):
        (junk / f).write_text(f)
    assert delete(y, "own", junk / "a.txt")["ok"] and not (junk / "a.txt").exists()                     # the same call, in the room that drops it
    call = {"paths": [str(junk / "b.txt")]}
    assert gate(y, "own2", deletes.TOOL, call).row == ("approval", "hold")                              # its own gates_off = []
    assert delete(y, "own2", junk / "b.txt") == {"ok": False, "error": words.DELETE_NOT_RELEASED}       # a hook that failed open too
    y.released.add(("own2", gates.call_key(deletes.TOOL, call)))                                        # his word: that call, once
    assert delete(y, "own2", junk / "b.txt")["ok"] and delete(y, "own2", junk / "c.txt")["error"] == words.DELETE_NOT_RELEASED
    no = words.NOT_DELETED.format(why=words.DELETE_OWNER_ROOMS)
    assert gate(y, "fam", deletes.TOOL, {"paths": [str(junk / "c.txt")]}).why == no and delete(y, "fam", junk / "c.txt")["error"] == no
    assert (junk / "c.txt").exists()


# T4: mail apart from other messages
def held_by(y: Yerkd, room: str, tool: str, ti: dict) -> str | None:
    """The rule that holds the call from `room` for the word, None when it goes."""
    said, row = ask(y, room, tool, ti)
    assert (said, row) == (None, None) or said == "deny" and row and row[:2] == ("approval", "hold"), (room, tool, ti, row)
    return row[2] if row else None


def test_t4_mail_through_a_mail_tool_waits_in_every_room_and_a_tool_that_only_reads_messages_passes(tmp_path):
    y = daemon(tmp_path, defaults=HIS)
    for room in ("own", "fam"):
        for tool, ti, rule in (("mcp__mailbox__send", {"to": A}, "mail-out"), ("mcp__example__reply_to_mail", {"text": "x"}, "mail-out"),
                               ("mcp__Outlook__forward", {"id": "1"}, "mail-out"), ("mcp__example__send_smtp", {"to": A}, "mail-out"),
                               ("mcp__mailbox__browser_send", {}, "mail-out"), ("mcp__mailbox__get_and_forward", {}, "mail-out"),
                               *(("mcp__example-hands__mail", {"action": a}, "mail-action") for a in ("send", "forward", "reply", "reply_all", "Send", "send_email", "reply_to")),
                               ("mcp__gmail__send_message__list", {}, "mail-out"), ("mcp__sms__send_sms", {"to": A}, "text-tool"),
                               ("mcp__imessage__send_message", {"to": A}, "text-tool"), ("mcp__paypal__send_money", {"to": A}, "money")):
            assert held_by(y, room, tool, ti) == rule, (room, tool, ti)
        for tool, ti in (("mcp__example-hands__mail", {"action": "read"}), ("mcp__example-hands__mail", {"action": "search"}),
                         ("mcp__example-hands__mail", {}), ("mcp__mailbox__read_reply", {"id": "1"}), ("mcp__mailbox__list", {})):
            assert held_by(y, room, tool, ti) is None, (room, tool, ti)
    for tool in ("mcp__playwright__browser_console_messages", "mcp__example__list_messages", "mcp__example__read_message", "mcp__example__get-post",
                 "mcp__example__search_unread_messages", "mcp__imessage__list_messages"):
        assert held_by(y, "fam", tool, {}) is None and held_by(y, "own", tool, {}) is None, tool
    for tool in ("mcp__example__create_message", "mcp__example__post_message", "mcp__browser__send_message", "mcp__example__reader_post",
                 "mcp__browser__browser_send", "mcp__browser__browser_post", "mcp__browser__browser_post_message", "mcp__example__read_and_reply",     # a reading word first, and it acts
                 "mcp__example__get_message_and_send", "mcp__example__watch_channel_reply", "mcp__example__watch_channel_post", "mcp__example__fetch_post",
                 "mcp__example__show_message", "mcp__example__send_message__list"):     # its own part is all of it after the server's name
        assert held_by(y, "fam", tool, {"text": "x"}) == "message-out" and held_by(y, "own", tool, {"text": "x"}) is None, tool


# T5: a plain delete outside the work folder, in a room whose list drops delete-outside
def in_trash(y: Yerkd, room: str) -> dict[str, Path]:
    """What a room's trash holds, each file by its place below <day>/<time>-<id>/."""
    top = y.state / "rooms" / room / "work" / ".trash"
    return {str(Path(*f.relative_to(top).parts[2:])): f for f in top.rglob("*") if f.is_symlink() or not f.is_dir()}


def run(y: Yerkd, room: str, got: NS) -> None:
    assert got.said is None and got.row == ("trash", "rewrite"), got
    subprocess.run(["bash", "-c", got.runs], cwd=y.state / "rooms" / room / "work", check=True)


def test_t5_a_plain_delete_outside_an_owner_rooms_folder_moves_into_its_own_trash_and_another_room_is_refused_it_as_before(tmp_path, monkeypatch):
    y, junk = outside(tmp_path, monkeypatch)
    before = f"Refused: it would delete outside the work folder ({junk}/old.txt). Deletes here stay under the work folder; anything else is the owner's to do."
    for room, way in (("fam", ""), ("own2", words.DELETE_WAY)):                 # with people; its own gates_off = []
        got = gate(y, room, *bash(f"rm {junk}/old.txt"))
        assert (got.said, got.why, got.row, got.runs) == ("deny", before + way, ("trash", "deny"), None), room
    run(y, "own", got := gate(y, "own", *bash(f"rm {junk}/old.txt")))
    at = f"outside{junk}/old.txt"
    assert not (junk / "old.txt").exists() and in_trash(y, "own")[at].read_text() == "old.txt"
    day = next((y.state / "rooms" / "own" / "work" / ".trash").glob("*/*")).relative_to(y.state / "rooms" / "own" / "work")
    assert f"{day}/{at}" in got.why and "under outside/" in got.why and "call `delete`" in got.why          # where it went, and for good
    (d := junk / "folder").mkdir()
    (d / "in.txt").write_text("in")
    (junk / "to-persona").symlink_to(y.private / "persona.md")                  # a link by its own name: what it names stays
    (junk / "dangling").symlink_to(junk / "nowhere")
    (y.state / "rooms" / "own" / "work" / "here.txt").write_text("here")
    run(y, "own", gate(y, "own", *bash(f"rm -rf {d} {d}/in.txt {junk}/to-persona {junk}/dangling {junk}/gone here.txt")))
    run(y, "own", gate(y, "own", *bash(f"trash {os.path.relpath(junk, y.state / 'rooms' / 'own' / 'work')}/older.txt")))     # its own trash, a relative name
    assert {*in_trash(y, "own")} == {at, f"outside{d}/in.txt", f"outside{junk}/to-persona", f"outside{junk}/dangling", "here.txt", f"outside{junk}/older.txt"}
    assert (y.private / "persona.md").is_file() and list(junk.iterdir()) == []


def test_t5_yerks_own_paths_a_people_rooms_files_and_any_other_shape_of_a_delete_outside_are_refused(tmp_path, monkeypatch):
    y, junk = outside(tmp_path, monkeypatch)
    (kept := backup.settings(y.private, y.state)[0]).mkdir(exist_ok=True)           # its backups, which lie beside the private folder
    (kept / "a.tar.gz").write_text("x")
    assert gate(y, "own", *bash(f"rm {kept}/a.tar.gz")).why == "Refused: " + words.DELETE_OWN.format(path=kept / "a.tar.gz")
    assert words.DELETE_OWN.format(path=kept) in y.delete_refusal("own", [str(kept)])
    (y.private / "link").symlink_to(junk)                                        # in the private folder, whatever it names
    for path, at in ((y.state / "ledger.sqlite", None), (y.private / "link", None), (y.private, None), (y.state / "rooms" / "own2" / "work", None)):
        got = gate(y, "own", *bash(f"rm -rf {path}"))
        assert (got.said, got.why, got.row) == ("deny", "Refused: " + words.DELETE_OWN.format(path=at or path), ("trash", "deny")), path
    got = gate(y, "own", *bash(f"rm {junk}/old.txt {y.state}/ledger.sqlite"))      # one of two: neither goes
    assert got.why == "Refused: " + words.DELETE_OWN.format(path=y.state / "ledger.sqlite")
    assert gate(y, "own", *bash(f"rm {junk}/gone.txt")).why == "Refused: " + words.DELETE_NOT_THERE.format(path=junk / "gone.txt")
    for c in (f"rsync -a --delete empty/ {junk}/", f"find {junk} -name old.txt -delete", f"git -C {junk} clean -fdx", f"rmdir {junk}", f"rm {junk}/old.txt; ls",
              f"zip -m a.zip {junk}/old.txt"):                                     # never as written out there: the plain form is named
        got = gate(y, "own", *bash(c))
        assert got.said == "deny" and got.row == ("trash", "deny") and "`rm -r -- PATH ...`" in got.why, c
    (y.state / "rooms" / "own" / "work" / "outside").mkdir()
    (clash := Path(f"{y.state}/rooms/own/work/outside{junk}")).mkdir(parents=True)
    (clash / "old.txt").write_text("the room's own")
    assert "land on one place" in gate(y, "own", *bash(f"rm outside{junk}/old.txt {junk}/old.txt")).why
    (srv := tmp_path.resolve() / "srv").mkdir()                                    # fam's layer, outside the private folder: closed to rm too
    (srv / "notes.md").write_text("x")
    y.people_paths["fam"].append(str(srv))
    assert gate(y, "own", *bash(f"rm {srv}/notes.md")).why == "Refused: " + words.DELETE_OWN.format(path=srv / "notes.md")
    assert (junk / "old.txt").exists() and in_trash(y, "own") == {}


# T6: the shell's plain roads to mail and to texts
MAILS = ("sendmail -t", f"msmtp -a x {A}", f"swaks --to {A}", f"mail -s hi {A}", f"echo hi | mailx -s hi {A}", "ssh host 'sendmail -t'",
         f"ssh host mail -s hi {A}", "/usr/sbin/sendmail -t < note.txt", f"timeout 9 mutt -s hi {A}", "python3 -c 'import smtplib'",
         "python3 -c '\nimport smtplib\nsmtplib.SMTP(\"mail.example.org\")\n'", "node -e 'require(\"nodemailer\")'", "perl -MNet::SMTP -e 1",
         "ruby -e 'require \"net/smtp\"'", "ssh host /usr/sbin/sendmail -t", "ssh host 'echo hi|sendmail -t'", "ssh host 'python3 -c \"import smtplib\"'",
         f"curl --url smtps://mail.example.org --mail-from {A} --mail-rcpt {A} -T m.txt")
SAYS = "tell application \"Messages\" to send \"x\" to buddy \"y\""
TEXTS = (f"osascript -e '{SAYS}'", f"osascript -e '\n{SAYS}\n'", "ssh mac \"osascript -e '" + SAYS.replace('"', '\\"') + "'\"",
         f"ssh mac /usr/bin/osascript -e '{SAYS}'")
NEITHER = ("ssh host cat /var/mail/x", "ssh host ls /var/mail", "git log --grep mail", "python3 send.py", "osascript -e 'display dialog \"x\"'", "ls mail", "cat /var/mail/x",
           "python3 -c 'print(1)'", "grep -rn smtplib src", "man sendmail", "which mutt", "curl -s https://example.org/mail")


@pytest.mark.parametrize("room", ["own", "fam"])
def test_t6_mail_and_texts_by_the_shells_plain_roads_and_an_installs_own_wait_for_the_word_in_every_room(tmp_path, room):
    y = daemon(tmp_path, defaults=[*HIS, "deploy"], gate=OWN_RULE.format("deploy"))       # the install's own road, his list naming it too
    for commands, rule in ((MAILS, "mail-cli"), (TEXTS, "text-cli"), (("fly deploy --now",), "deploy"), (NEITHER, None)):
        for c in commands:
            assert held_by(y, room, *bash(c)) == rule, c
            assert held_by(y, room, "Monitor", {"command": c}) == rule, c                # any tool that runs a shell, read as one
    said = doctor.run(y.private, y.state, dry=True)
    assert f"{words.WORKING} room own: gates_off names no rule deploy; it drops nothing" in said, said


def test_the_files_a_redirect_writes_are_read_as_the_shell_reads_them():
    for command, files in (("echo x > a 2>&1", ["a"]), ("echo x 2>b >'c d' >>\"e\"", ["b", "c d", "e"]), ("x &> f; y >| g; z >&h", ["f", "g", "h"]),
                           ("bash -c 'echo x > i' && (cd j; echo > k)", ["i", "k"]), ("awk '$1 > 5' l < m", []), ("cat > n <<'EOF'\nx > o\nEOF\ny > p", ["n", "p"]),
                           ("echo $(date > q) > /dev/null", ["q", "/dev/null"])):
        assert unwrap.written(command) == files, command
    assert unwrap.written("echo 'x > y") is None


# T9: a script put on a timer, a key file for a brief, and the disk's other name
def timed(line: str, **more) -> tuple[str, dict]:
    return "mcp__yerk__schedule", {"action": "add", "name": "fern", "kind": "script", "when": "2099-01-03 10:00", "what": line, **more}


def test_t9_a_script_jobs_line_is_read_by_the_shells_rules_as_it_is_booked(tmp_path, monkeypatch):
    y, fam, theirs = family(tmp_path, gate=OWN_RULE.format("ship"), extra={"own2": "gates_off = []\n"})
    lines = {"ship": "fly deploy --now", **{rule: ti["command"] for rule, (tool, ti) in SAMPLE.items() if rule in ("mail-cli", "text-cli", "money-cli")}}
    for room in ("own", "fam"):
        for rule, line in lines.items():
            assert held_by(y, room, *timed(line)) == rule, (room, rule)
    got = gate(y, "own", *timed("cd /srv/made-up && sendmail -t"))                            # the hold shows the whole line
    assert got.why.startswith("Held: an email in your name, on a timer (`sendmail -t`)") and "cd /srv/made-up && sendmail -t" in got.line
    assert waits_on_a_timer(gate(y, "own", *timed(f"echo x > {fam}/notes.md")), "fam")
    assert held_by(y, "own2", *timed("git push origin main")) == "public-post" and held_by(y, "own", *timed("git push origin main")) is None    # its own list
    for tool, ti in (timed("df -h"), timed("grep -n sendmail notes.md"), timed("sendmail -t", kind="note"), timed("sendmail -t", kind="agent"),
                     timed("sendmail -t", action="remove")):
        assert gate(y, "own", tool, ti).row is None, ti                                     # no send in it, or no line that runs
    monkeypatch.setattr(y, "standing", lambda room: {"fam": {"room": "fam", "by": "owner"}})    # his standing word for jobs booked there
    assert gate(y, "own", *timed("df -h", room="fam")).row == ("approval", "standing")
    assert held_by(y, "own", *timed("sendmail -t", room="fam")) == "mail-cli"               # never for a mail


def test_t9_the_owner_keeps_a_folder_from_a_plain_delete_too(tmp_path, monkeypatch):
    y, junk = outside(tmp_path, monkeypatch)
    (junk / "a.txt").write_text("x"), (junk / "b.txt").write_text("x")
    assert gate(y, "own", *bash(f"rm {junk}/a.txt")).row == ("trash", "rewrite")
    y.keep = deletes.kept({"keep": [f"{junk}/**"]})
    got = gate(y, "own", *bash(f"rm {junk}/b.txt"))
    assert got.row == ("trash", "deny") and words.DELETE_KEPT.format(path=junk / "b.txt", kept=junk) in got.why


def test_t9_a_key_file_is_no_workers_brief_by_any_name_it_has(tmp_path, monkeypatch):
    p = trusted(tmp_path, monkeypatch, defaults=HIS)
    (keys := p.private / "secrets").mkdir(exist_ok=True)
    (key := keys / "made-up.key").write_text("not a key"), (brief := tmp_path / "brief.md").write_text("Sort the example recipes.")
    (tmp_path / "way.md").symlink_to(key)
    twin = tmp_path / "twin"
    monkeypatch.setattr(workers, "twins", lambda: [twin])
    token = p.state / "rooms" / "family-room" / "hook-header"
    for f in (key, tmp_path / "way.md", Path(f"{twin}{key.resolve()}"), p.state / "secrets" / "x", token):
        start = {"action": "start", "brief_file": str(f)}
        for road in (p.y.tool_worker("work-room", start), p.y.control({"worker": {**start, "room": "work-room"}})):      # the room's tool, and the command line
            out, = pw.go(road)
            assert out == {"ok": False, "error": words.WORKER_BRIEF_KEY}, f
    out, = pw.go(p.y.tool_worker("work-room", {"action": "start", "brief_file": str(brief)}))
    assert out.get("ok"), out


def test_t9_the_disks_other_name_is_shut_to_a_worker_of_an_owner_room(tmp_path, monkeypatch):
    (table := tmp_path / "mountinfo").write_text(
        "29 1 8:48 / / rw - ext4 /dev/sdd rw\n31 29 8:48 / /mnt/other\\040name rw - ext4 /dev/sdd rw\n"
        "32 29 8:48 /srv/a /srv/b rw - ext4 /dev/sdd rw\n33 29 0:21 / /proc rw - proc proc rw\n34 29 8:64 / /mnt/disk rw - ext4 /dev/sde rw\n")
    assert workers.twins(table) == [Path("/mnt/other name")] and workers.twins(tmp_path / "none") == []
    p = trusted(tmp_path, monkeypatch, defaults=HIS)
    folder, spec = started(p, "work-room")
    monkeypatch.setattr(workers, "twins", lambda: [Path("/mnt/other name")])
    assert 'InaccessiblePaths="-/mnt/other name"' in p.y.workers.launcher.sandbox(folder, {})
