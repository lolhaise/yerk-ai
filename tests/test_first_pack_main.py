"""An old session is untouched by the pack's move, pinned by main's own code. A session whose kept start holds the pack (no
.json; a .json with no sizes; sizes holding the pack's key) goes through a restart, an adoption of its copy and a compaction in a
room kept on its start by its key (`freshen = false`; any other takes the day's start at that copy: tests/test_todays_lessons.py),
with the stand-in engine (fake_claude.py); every text written to its processes, the start text each was launched with and the
compaction hook's answers for the bound session, the old one beside it and none are compared byte for byte with what main's
code gave for the same run (MAIN), the checkout's and the state's paths, clock times and minted session ids made placeholders. MAIN was made at commit 63a351cc
(main before this change) by running this file there with YERK_MAKE_FIXTURES set to a file path, which writes the run's
values there as JSON instead of comparing; copy that JSON in as MAIN to make it again. One line of each run is newer than that
commit, the words after /compact (words.COMPACT_FOCUS, written anew 2026-12-22): put in by hand, word for word, the rest as it was."""
import json
import os
import re
import threading
import time
from pathlib import Path

import pytest

from fake_channel import Guarded
from yerk_ai import hooks
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, REPO
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, SessionTable
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
ROOM = "example-room"
OLD = "11111111-2222-4333-8444-555555555555"
OLD_TEXT = "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n"
KINDS = {"no_json": None, "no_sizes": {"rules": "", "built": 1763300000.0},
         "sizes_with_the_pack": {"rules": "", "built": 1763300000.0, "sizes": {"persona": 40, "recall_pack": 60}}}
PACK = "[recall pack] Room example-room, the last 14 days, newest first.\n- an example line filed for the pack"
# Made at commit 63a351cc by YERK_MAKE_FIXTURES=<file> pytest tests/test_first_pack_main.py in a checkout of it with this
# file copied in, the file's JSON pasted here whole.
MAIN: dict = json.loads(r'''{
 "no_json": {
  "hook": {
   "bound": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}",
   "none": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}",
   "old": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}"
  },
  "launched": [
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n",
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n",
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n"
  ],
  "sent": [
   "CONTEXT:1000 before the restart",
   "CONTEXT:195000 after the restart",
   "CONTEXT:196000 SLOW while the copy compacts",
   "/compact Keep everything you would keep by default, with one exception below, and make sure of these too: every standing order, preference and limit the person has given, in their own words, each once in its newest wording; everything still owed to them (promises, reminders, unanswered questions, unfinished work), copied as it was said, adding no date, time or number of your own; and UNVERIFIED: in front of anything inferred, guessed, estimated or reported by someone that no tool result confirmed, kept even when other detail goes. The exception: this conversation never ends, and every message in it is already saved word for word in the room's day log, which comes back after this summary and can be searched. So under All user messages list only the messages sent since the last summary, and leave out the ones an earlier summary lists, because copying them forward makes every summary longer than the one before. For the same reason, let go of what is finished: a task that was done and answered, a check that passed or a question that was settled gets one short line if it can still matter, and none if it cannot. Aim for about 4,000 words in all.",
   "## Said after the summary above was written\n(Yerk AI: while the summary above was being written, this room went on talking. Here is each message and the room's reply since, word for word and in order, with their times. The tool output of those turns is not included; anything they wrote to memory or to disk is there.)\n\n[<time>] owner: CONTEXT:196000 SLOW while the copy compacts\n[<time>] the room: echo: CONTEXT:196000 SLOW while the copy compacts\n\nCONTEXT:21000 the copy's first message",
   "CONTEXT:22000 and its second"
  ]
 },
 "no_sizes": {
  "hook": {
   "bound": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}",
   "none": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}",
   "old": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}"
  },
  "launched": [
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n",
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n",
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n"
  ],
  "sent": [
   "CONTEXT:1000 before the restart",
   "CONTEXT:195000 after the restart",
   "CONTEXT:196000 SLOW while the copy compacts",
   "/compact Keep everything you would keep by default, with one exception below, and make sure of these too: every standing order, preference and limit the person has given, in their own words, each once in its newest wording; everything still owed to them (promises, reminders, unanswered questions, unfinished work), copied as it was said, adding no date, time or number of your own; and UNVERIFIED: in front of anything inferred, guessed, estimated or reported by someone that no tool result confirmed, kept even when other detail goes. The exception: this conversation never ends, and every message in it is already saved word for word in the room's day log, which comes back after this summary and can be searched. So under All user messages list only the messages sent since the last summary, and leave out the ones an earlier summary lists, because copying them forward makes every summary longer than the one before. For the same reason, let go of what is finished: a task that was done and answered, a check that passed or a question that was settled gets one short line if it can still matter, and none if it cannot. Aim for about 4,000 words in all.",
   "## Said after the summary above was written\n(Yerk AI: while the summary above was being written, this room went on talking. Here is each message and the room's reply since, word for word and in order, with their times. The tool output of those turns is not included; anything they wrote to memory or to disk is there.)\n\n[<time>] owner: CONTEXT:196000 SLOW while the copy compacts\n[<time>] the room: echo: CONTEXT:196000 SLOW while the copy compacts\n\nCONTEXT:21000 the copy's first message",
   "CONTEXT:22000 and its second"
  ]
 },
 "sizes_with_the_pack": {
  "hook": {
   "bound": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}",
   "none": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}",
   "old": "{\"hookSpecificOutput\": {\"additionalContext\": \"[recall pack] Room example-room, the last 14 days, newest first.\\n- an example line filed for the pack\\n\\n[from <repo>/examples/private/memory/open-loops.md]\\n# Open commitments (example, invented)\\n\\n- Renew the library card before the 20th. surface: remind on the 15th.\\n- Suggest the next book from the reading list. surface: next time the owner asks about reading.\", \"hookEventName\": \"SessionStart\"}}"
  },
  "launched": [
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n",
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n",
   "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n"
  ],
  "sent": [
   "CONTEXT:1000 before the restart",
   "CONTEXT:195000 after the restart",
   "CONTEXT:196000 SLOW while the copy compacts",
   "/compact Keep everything you would keep by default, with one exception below, and make sure of these too: every standing order, preference and limit the person has given, in their own words, each once in its newest wording; everything still owed to them (promises, reminders, unanswered questions, unfinished work), copied as it was said, adding no date, time or number of your own; and UNVERIFIED: in front of anything inferred, guessed, estimated or reported by someone that no tool result confirmed, kept even when other detail goes. The exception: this conversation never ends, and every message in it is already saved word for word in the room's day log, which comes back after this summary and can be searched. So under All user messages list only the messages sent since the last summary, and leave out the ones an earlier summary lists, because copying them forward makes every summary longer than the one before. For the same reason, let go of what is finished: a task that was done and answered, a check that passed or a question that was settled gets one short line if it can still matter, and none if it cannot. Aim for about 4,000 words in all.",
   "## Said after the summary above was written\n(Yerk AI: while the summary above was being written, this room went on talking. Here is each message and the room's reply since, word for word and in order, with their times. The tool output of those turns is not included; anything they wrote to memory or to disk is there.)\n\n[<time>] owner: CONTEXT:196000 SLOW while the copy compacts\n[<time>] the room: echo: CONTEXT:196000 SLOW while the copy compacts\n\nCONTEXT:21000 the copy's first message",
   "CONTEXT:22000 and its second"
  ]
 }
}''')


class Chan(Guarded):
    def __init__(self):
        self.replies = []

    def open_card(self, room, text, kind="turn"):
        pass

    def taken(self, room, message_id):
        pass

    def waiting(self, room, message_id):
        pass

    def unwait(self, room, message_id):
        pass

    def progress(self, room, text):
        pass

    def reply(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return [f"m{len(self.replies)}"]

    def notice(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return ["n1"]


def say(y, room, mid, text):
    y.ledger.inbound_add(mid, ROOM, "console", "owner", len(text))
    return room.submit(Inbound(mid, "owner", text))


def until(test, timeout=20):
    end = time.time() + timeout
    while not test() and time.time() < end:
        time.sleep(0.02)
    assert test()


def wait_idle(room):
    until(lambda: not (room.busy or room.queue))


def daemon(tmp_path):
    """The daemon, its pack fixed so the run reads the same on any day: the copy's band on (0.1 of the window)."""
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.room_confs[ROOM]["freshen"] = False                 # kept on the start it began with, however old: every byte of it main's
    d.budgets["session"]["precompact_within"] = 0.1
    d.room_pack = lambda room, left=6000: (PACK, "example")
    d.due_pack = lambda room, left=6000: ""
    return d


def run(tmp_path, monkeypatch, end_turn, kind):
    stdin = tmp_path / "stdin.jsonl"
    for k, v in (("YERK_CLAUDE", FAKE), ("FAKE_CLAUDE_RECORD", tmp_path / "argv.jsonl"), ("FAKE_CLAUDE_MARK", tmp_path / "mark"),
                 ("FAKE_CLAUDE_STDIN", stdin)):
        monkeypatch.setenv(k, str(v))
    opened, read, start, launched = threading.Event(), RoomProcess.read_turn, RoomProcess.start, []

    def read_turn(self, *a, **k):
        t = read(self, *a, **k)
        if self.fork_of:                          # the copy's /compact held until the room is mid-turn (test_idle_compact's gate)
            opened.wait(20)
        return t

    def starting(self, *a, **k):
        out = start(self, *a, **k)
        launched.append(Path(self.spec.context_file).read_text() if self.spec.context_file else "")
        return out
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    monkeypatch.setattr(RoomProcess, "start", starting)
    (starts := tmp_path / "rooms" / ROOM / "starts").mkdir(parents=True)
    (starts / f"{OLD}.md").write_text(OLD_TEXT)
    if KINDS[kind] is not None:
        (starts / f"{OLD}.json").write_text(json.dumps(KINDS[kind]))
    SessionTable(tmp_path / "sessions.json").bind(ROOM, OLD, "one")
    y = daemon(tmp_path)
    room = y.add_room(ROOM, Chan())
    say(y, room, "1", "CONTEXT:1000 before the restart")             # the old session resumed on its kept start
    wait_idle(room)
    room.shutdown()
    y = daemon(tmp_path)                                               # the restart
    room = y.add_room(ROOM, Chan())
    say(y, room, "2", "CONTEXT:195000 after the restart")              # ends in the copy's band: a copy is made
    wait_idle(room)
    copy = room.fork.session_id
    say(y, room, "3", "CONTEXT:196000 SLOW while the copy compacts")
    until(lambda: room.reading)
    opened.set()
    until(lambda: room.ready is not None)
    end_turn()
    wait_idle(room)
    assert room.rp.session_id == copy == SessionTable(tmp_path / "sessions.json").get(ROOM)["session_id"]   # adopted
    say(y, room, "4", "CONTEXT:21000 the copy's first message")
    wait_idle(room)
    say(y, room, "5", "CONTEXT:22000 and its second")
    wait_idle(room)
    answers = {k: hooks.session_start({"source": "compact", "session_id": sid}, tmp_path, lambda r, sid=sid: y.compact_pack(r, sid), ROOM)
               for k, sid in (("bound", copy), ("old", OLD), ("none", ""))}
    room.rp.close()

    def norm(text):                               # the checkout's and the state's paths, the minted ids, the clock: placeholders
        text = text.replace(str(REPO), "<repo>").replace(str(tmp_path), "<state>")
        for i, sid in enumerate((OLD, copy)):
            text = text.replace(sid, f"<session {i}>")
        return re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", "<time>", text)
    return {"sent": [norm(json.loads(x)) for x in stdin.read_text().splitlines()], "launched": [norm(x) for x in launched],
            "hook": {k: norm(json.dumps(v, sort_keys=True)) for k, v in answers.items()}}


@pytest.mark.parametrize("kind", list(KINDS))
def test_an_old_session_through_a_restart_an_adoption_and_a_compaction_gives_mains_bytes(tmp_path, monkeypatch, end_turn, kind):
    got = run(tmp_path, monkeypatch, end_turn, kind)
    if out := os.environ.get("YERK_MAKE_FIXTURES"):
        made = json.loads(Path(out).read_text()) if Path(out).is_file() else {}
        Path(out).write_text(json.dumps({**made, kind: got}, indent=1, sort_keys=True))
        return
    assert OLD_TEXT in got["launched"][0] and not any("an example line filed for the pack" in x for x in got["sent"])
    assert got == MAIN[kind]
