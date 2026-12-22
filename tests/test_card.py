"""Checks the live progress card a room shows while it works, built from Claude Code's streamed events: narration as it streams,
one row per tool call with its target in plain words, ticked or crossed, the thinking line only where a room turns it on."""
import json
from types import SimpleNamespace as NS

from yerk_ai import words
from yerk_ai.card import FAILED, OK, ROW_MAX, RUNNING, START, Card
from yerk_ai.config import REPO, ROOM_KEYS, ROOM_WORDS
from yerk_ai.room import Room


def se(event):
    return {"type": "stream_event", "event": event}


def tool(i, tid, name, args):
    return [se({"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": tid, "name": name,
                                                                             "input": {}}}),
            se({"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": ""}}),
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": args}]}}]


def result(tid, error=False):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "is_error": error}]}}


def test_the_card_streams_narration_then_rows_ticked_and_crossed():
    c = Card()
    assert c.render() == f"{RUNNING} {START}"
    assert c.feed(se({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})) is False
    c.feed(se({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Checking the "}}))
    c.feed(se({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "notes first"}}))
    assert c.render() == f"{RUNNING} Checking the notes first"
    for ev in tool(1, "a", "Read", {"file_path": "/x/memory/pinned.md"}) + tool(2, "b", "Bash",
                                                                                {"command": "git status --short\nls"}):
        c.feed(ev)
    for ev in tool(3, "c", "WebFetch", {"url": "https://docs.example.org/a?b=1"}) + tool(
            4, "d", "mcp__yerk__send", {"room": "r", "file": "/w/report.pdf"}) + tool(5, "e", "Grep", {"pattern": "owner",
                                                                                                    "path": "/x/rules.md"}):
        c.feed(ev)
    c.feed(result("a"))
    c.feed(result("b", error=True))
    lines = c.render().splitlines()
    assert lines == [f"{RUNNING} Checking the notes first", f"{OK} reading the pinned notes", f"{FAILED} running a command",
                     f"{RUNNING} reading docs.example.org", f"{RUNNING} sending report.pdf",
                     f"{RUNNING} searching the rules for owner"]


def test_rows_stay_short_and_the_newest_win():
    c = Card()
    for i in range(20):
        for ev in tool(i, f"t{i}", "Bash", {"command": "echo " + "x" * 200}):
            c.feed(ev)
    lines = c.render().splitlines()
    assert all(len(x) <= ROW_MAX for x in lines) and lines[1] == "-# 8 earlier steps" and len(lines) == 14


def test_a_row_gets_its_target_from_the_streamed_input_alone():
    c = Card()
    c.feed(se({"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "z", "name": "Glob"}}))
    c.feed(se({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta",
                                                                    "partial_json": '{"pattern": "**/*.md"}'}}))
    c.feed(se({"type": "content_block_stop", "index": 0}))
    assert c.render().splitlines()[1] == f"{RUNNING} looking for md files"


def test_the_thinking_line_shows_only_where_the_room_turns_it_on():
    events = [se({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}}),
              se({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "y" * 300}})]
    on, off = Card(thinking=True), Card()
    for ev in events:
        on.feed(ev)
        off.feed(ev)
    first = on.render().splitlines()[1]                                # held to phone width, like every card line
    assert first.startswith("-# thinking: yyy") and first.endswith("...") and words.width(first) <= words.PHONE
    assert off.render() == f"{RUNNING} {START}"                        # the default: no thinking line
    short = Card(thinking=True)                                        # a summary arrives in a burst: no fragment
    short.feed(events[0])
    short.feed(se({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "Doub"}}))
    assert short.render() == f"{RUNNING} {START}"
    short.feed(se({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "le-check"}}))
    short.feed(se({"type": "content_block_stop", "index": 0}))
    assert short.render().splitlines()[1] == "-# thinking: Double-check"


def test_a_card_with_nothing_to_show_says_what_was_owed():
    c = Card()
    for ev in tool(0, "a", "Read", {"file_path": "/x/units.md"}):
        c.feed(ev)
    first = c.owed(words.why("auth", "error"), "what units does the owner prefer, check the file please")
    assert first.splitlines()[:3] == [f"{FAILED} not answered", "the account's login was refused",
                                      '-# you asked: "what units does the..."']
    assert first.splitlines()[3] == f"{RUNNING} reading units"


def status(state="compacting", **extra):
    return {"type": "system", "subtype": "status", "status": state, **extra}


def text(i, said):
    return [se({"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}),
            se({"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": said}})]


def test_claude_codes_own_compaction_is_said_from_its_start():
    """2026-11-05: Claude Code's own compaction ran 2 min inside the owner's turn under the bare start line. The stream
    says when one starts (2.1.316: status compacting, then status null with compact_result at its end) and the card says
    so from there, at a turn's start and in its middle; the model's words replace it too."""
    c = Card()
    assert c.feed(status()) is True and c.render() == f"{RUNNING} {words.COMPACTING}"
    for ev in (status(), status("requesting")):
        assert c.feed(ev) is False                                      # said again, its own model call: it holds
    for ev in text(0, "Here is the plan") + tool(1, "a", "Read", {"file_path": "/x/memory/pinned.md"}) + [result("a")]:
        c.feed(ev)
    assert c.render() == f"{RUNNING} Here is the plan\n{OK} reading the pinned notes"
    c.feed(status())                                                    # in the middle of the turn
    assert c.render() == f"{RUNNING} {words.COMPACTING}\n{OK} reading the pinned notes"
    for ev in text(2, "Found it"):
        c.feed(ev)
    assert c.render() == f"{RUNNING} Found it\n{OK} reading the pinned notes"
    people = Card(people="r")                                           # a room with people: until its holding line
    people.feed(status())
    assert people.render() == f"{RUNNING} {words.COMPACTING}"


BOUNDARY = {"type": "system", "subtype": "compact_boundary", "compact_metadata": {"trigger": "auto"}}


def test_the_compaction_line_ends_with_the_compaction_then_thinking_then_the_models_words():
    """2026-11-05: the owner's message waited 2 min 4 s on Claude Code's compaction, then 2 min 45 s on the model's
    thinking before its first words; a line held to the next words would have said shortening for all 4 min 49 s. The
    compaction's end (status null with compact_result, then on success its boundary) puts the bare line back, so the card
    names each phase: at a turn's start, and in its middle (the fixture: words, a row, the compaction, a silent thinking
    block, the next words). Each list is the card at each event that changed it."""
    c, stop = Card(), se({"type": "content_block_stop", "index": 0})
    events = [status(), status("requesting"), status(None, compact_result="success"), {"type": "system", "subtype": "init"},
              BOUNDARY, status("requesting"), *thinking(0), stop, *text(1, "Here is the plan")]
    assert [c.render() for ev in events if c.feed(ev)] == [
        f"{RUNNING} {x}" for x in (words.COMPACTING, START, words.THINKS, START, "Here is the plan")]
    c, row = Card(), f"\n{OK} reading the pinned notes"
    events = [json.loads(x) for x in (REPO / "tests" / "fixtures" / "compact_mid_turn.jsonl").read_text().splitlines()]
    at = next(i for i, ev in enumerate(events) if ev.get("status") == "compacting")
    for ev in events[:at]:
        c.feed(ev)
    assert c.render() == f"{RUNNING} Checking the notes first{row}"
    assert [c.render() for ev in events[at:] if c.feed(ev)] == [
        f"{RUNNING} {x}{row}" for x in (words.COMPACTING, START, words.THINKS, START, "The pinned notes say yes.")]


def test_a_failed_compactions_end_ends_the_line_too_and_nothing_else_does():
    """A failed compaction streams its end status (compact_result failed) and no boundary; a boundary alone ends the line
    too. The compaction's own model call (status requesting), a progress status and a status null without compact_result
    leave it up, and only the compaction's line ends: the model's words, a hop's line and a retry's line are left alone."""
    c = Card()
    for ev in (status(), status("requesting"), status(compact_output_chars=900), status(None), {"type": "system", "subtype": "init"}):
        c.feed(ev)
        assert c.render() == f"{RUNNING} {words.COMPACTING}", ev
    assert c.feed(status(None, compact_result="failed", compact_error="fake")) is True and c.render() == f"{RUNNING} {START}"
    c.feed(status())
    assert c.feed(BOUNDARY) is True and c.render() == f"{RUNNING} {START}"
    for ev in text(0, "Here is the plan"):
        c.feed(ev)
    for line in ("Here is the plan", words.MOVED.format(name="two"), words.AFTER_FAILED):
        c.narration = line                                              # a harness line as Room._note and _new_card put it
        for ev in (status(None, compact_result="success"), BOUNDARY, status(None, compact_result="failed")):
            assert c.feed(ev) is False and c.narration == line
    people = Card(people="r")                                           # a room with people: the same rule for its line
    for ev, said in ((status(), words.COMPACTING), (status("requesting"), words.COMPACTING),
                     (status(None, compact_result="success"), START)):
        people.feed(ev)
        assert people.render() == f"{RUNNING} {said}"


def thinking(i, said=""):
    return [se({"type": "content_block_start", "index": i, "content_block": {"type": "thinking", "thinking": ""}})] + (
        [se({"type": "content_block_delta", "index": i, "delta": {"type": "thinking_delta", "thinking": said}})] if said else [])


def test_a_model_thinking_with_nothing_said_shows_as_thinking_in_the_owner_rooms_shape():
    """2026-11-05: after Claude Code's compaction the model thought 2 min 45 s before its first words, its thinking block
    empty, under the bare start line. An open thinking block with no thinking text since the turn began or the last tool
    row now says it is thinking; its text, the model's words or the block's end put the line back. No clock: the card
    renders on events only, so the line says no time."""
    c, stop = Card(), se({"type": "content_block_stop", "index": 0})
    assert c.feed(thinking(0)[0]) is True and c.render() == f"{RUNNING} {words.THINKS}"
    assert c.feed(stop) is True and c.render() == f"{RUNNING} {START}"
    for ev in tool(1, "a", "Read", {"file_path": "/x/memory/pinned.md"}) + [result("a"), *thinking(2)]:   # after a row
        c.feed(ev)
    assert c.render() == f"{RUNNING} {words.THINKS}\n{OK} reading the pinned notes"
    for ev in text(3, "Here it is"):                                    # words: the narration, as before
        c.feed(ev)
    assert c.render() == f"{RUNNING} Here it is\n{OK} reading the pinned notes"
    panel = Card(thinking=True)                                         # thinking text: the panel's line says it
    for ev in thinking(0, "Weighing the two dates first, " * 3):
        panel.feed(ev)
    assert panel.render().splitlines()[:2] == [f"{RUNNING} {START}", "-# thinking: Weighing the two dates first,"]
    for ev in tool(1, "b", "Read", {"file_path": "/x/units.md"}) + thinking(2):   # a new block after the row: said afresh
        panel.feed(ev)
    assert panel.render().splitlines()[0] == f"{RUNNING} {words.THINKS}"
    for conf, head in (({}, words.THINKS), ({"card": "steps"}, words.THINKS), ({"card": "count"}, START)):   # a room with people:
        room = Room.__new__(Room)                                       # the owner rooms' shape, unless card = "count"
        room.name, room.conf, room.channel = "r", {"privacy": "family", "people": [1], **conf}, NS(open_card=lambda room, text: None)
        room._new_card()
        room.card.feed(thinking(0)[0])
        assert room.card.render() == f"{RUNNING} {head}", conf


def test_a_model_thinking_again_says_so_over_its_own_words_and_a_harness_line_holds():
    """2026-12-04: after its first words and five steps a model thought 104 s under its last sentence, and the card
    gave no sign of it. An open thinking block now says thinking in place of the model's own words as it
    does in place of none: the block's end puts the words back, new words take their place, and what the stream sends
    about once a second while it thinks (a token count, an empty thinking delta) changes nothing, so no edit. A harness
    line (a hop's, a retry's, the compaction's) holds through a block as it holds until the model's next words; thinking
    text puts the words back, the panel's line saying it; and a block the stream never stopped (a call cut off and asked
    again) ends at the next call or the next block."""
    c, row = Card(), f"\n{OK} reading the pinned notes"
    call, stop = se({"type": "message_start"}), se({"type": "content_block_stop", "index": 0})
    tick = [{"type": "system", "subtype": "thinking_tokens", "estimated_tokens": 40, "estimated_tokens_delta": 40},
            se({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": ""}})]
    for ev in text(0, "Checking the notes first") + tool(1, "a", "Read", {"file_path": "/x/memory/pinned.md"}) + [result("a")]:
        c.feed(ev)
    assert c.render() == f"{RUNNING} Checking the notes first{row}" and c.feed(call) is False
    assert c.feed(thinking(0)[0]) is True and c.render() == f"{RUNNING} {words.THINKS}{row}"
    assert [c.feed(ev) for ev in tick * 3] == [False] * 6
    assert c.feed(stop) is True and c.render() == f"{RUNNING} Checking the notes first{row}"   # no new words: the old ones
    for ev in [call, *thinking(0), *tick, stop, *text(1, "Found it")]:
        c.feed(ev)
    assert c.render() == f"{RUNNING} Found it{row}"
    for line in (words.MOVED.format(name="two"), words.AFTER_FAILED, words.COMPACTING):
        c.narration = line                                              # a harness line as Room._note and _new_card put it
        assert c.feed(call) is False and c.feed(thinking(0)[0]) is False and c.render() == f"{RUNNING} {line}{row}"
        assert c.feed(stop) is False
    for ev in text(1, "Here it is") + [call, *thinking(0)]:             # the model's words after it: its own again
        c.feed(ev)
    assert c.render() == f"{RUNNING} {words.THINKS}{row}"
    panel = Card(thinking=True)                                         # thinking text: the words back, the panel's line under them
    for ev in text(0, "Checking the notes first") + [call, thinking(0)[0]]:
        panel.feed(ev)
    assert panel.render() == f"{RUNNING} {words.THINKS}"
    panel.feed(thinking(0, "Weighing the two dates first, " * 3)[1])
    assert panel.render().splitlines()[:2] == [f"{RUNNING} Checking the notes first", "-# thinking: Weighing the two dates first,"]
    cut = Card()                                                        # a block the stream never stopped
    for ev in text(0, "Reading the file") + [call, *thinking(0)]:
        cut.feed(ev)
    assert cut.render() == f"{RUNNING} {words.THINKS}"
    assert cut.feed(call) is True and cut.render() == f"{RUNNING} Reading the file"   # cut off, asked again
    for ev in thinking(0) + tool(0, "b", "Read", {"file_path": "/x/units.md"}):   # no stop, then a step in its place
        cut.feed(ev)
    assert cut.render() == f"{RUNNING} Reading the file\n{RUNNING} reading units"


# A turn of Claude Opus 5.6 as `claude -p` streamed it with the panel off (its paths and ids shortened): four steps, a note
# between each, the first a text block and the next three thinking blocks with text; the blocks of its reasoning are empty.
NOTED = [json.loads(x) for x in (REPO / "tests" / "fixtures" / "notes_in_thinking.jsonl").read_text().splitlines()]
FIRST = ("I'll start with `a.txt`, since you named it as the entry point. I haven't read anything yet, so I'm looking for a value for "
         "alpha and any pointer to another file.")
NOTES = ("`a.txt` gives alpha = 3 and beta = 4 and points to no other file, so I'm reading `b.txt` next to find gamma and delta, and "
         "checking it for pointers too.",
         "`b.txt` gives gamma as 5 but points to `c.txt` for delta, so I'm reading `c.txt` next to find the last missing value.",
         "c.txt gives delta as 9, but that line flags the value as wrong and points to d.txt for the fix, so I'm ignoring the 9 and "
         "reading d.txt next.")
LAST = "`d.txt` gives the corrected value, delta = 6, and has no further pointers, so the trail ends here."


def noted(conf):
    """The card Room._new_card builds from a room's block, fed that turn: it, its first line at each event, and that line at
    each block's end (a step's thinking, words and call, in turn). Each thinking block says thinking as it opens."""
    c, seen = built(conf, evs=NOTED)
    heads = [x.splitlines()[0].removeprefix(f"{RUNNING} ") for x in seen[1:]]
    at = [(ev.get("event") or {}, h) for ev, h in zip(NOTED, heads, strict=True)]
    opens = [h for e, h in at if (e.get("content_block") or {}).get("type") == "thinking"]
    assert opens == [START if conf.get("card") == "count" and conf.get("people") else words.THINKS] * 6, conf
    return c, heads, [h for e, h in at if e.get("type") == "content_block_stop"]


def only(heads, *said):
    """Whether each of `heads` is the start line, thinking, or one of `said` as far as it had streamed."""
    return all(h in (START, words.THINKS) or any(x.startswith(h) for x in said) for h in heads)


def test_a_note_the_model_writes_in_a_thinking_block_is_the_first_line_of_an_owner_rooms_card():
    """2026-12-22: Claude Opus 5.6 writes a note longer than a sentence inside a thinking block, which the card dropped: on
    17 percent of one owner room's steps it was all the model said. Its text is the first line now, as a text block's is, until
    the next words; the empty block of its reasoning says thinking over it and puts it back."""
    a, b, c = NOTES
    for conf in ({}, {"privacy": "owner"}, {"thinking_panel": False}, {"card": "count"}):
        card, heads, ends = noted(conf)
        assert ends == [START, FIRST, FIRST, FIRST, a, a, b, b, c, c, c, LAST], conf
        assert only(heads, FIRST, *NOTES, LAST), conf
    assert card.render() == "\n".join([f"{RUNNING} {LAST}", *(f"{OK} reading {x}" for x in "abcd")])


def test_a_note_in_a_thinking_block_never_shows_in_a_room_with_people():
    """A person reads that card, and a note was once seen repeating the room's own instructions: in any room that is not the
    owner's its text stays off every line, in both shapes of the card, while a text block's line shows as before."""
    for conf in ({"people": [1]}, {"people": [1], "card": "steps"}, {"people": [1], "thinking_panel": True}, {"people": [1], "privacy": "owner"}, {}):
        card, heads, ends = noted({"privacy": "family", **conf})
        assert ends == [START] + [FIRST] * 10 + [LAST] and only(heads, FIRST, LAST), conf
        assert card.render() == "\n".join([f"{RUNNING} {LAST}", *(f"{OK} reading {x}" for x in "abcd")]), conf
    card, heads, _ = noted({"privacy": "family", "people": [1], "card": "count"})
    assert set(heads) == {START} and card.render() == f"{RUNNING} {START}\n-# step 4"


def test_with_the_thinking_panel_on_a_thinking_blocks_text_is_the_panels_line_and_never_the_first():
    """There the text is a summary of the model's reasoning (daemon.spec_for asks for one), so the panel says it as it did."""
    card, heads, ends = noted({"thinking_panel": True})
    assert ends == [START] + [FIRST] * 10 + [LAST] and only(heads, FIRST, LAST)
    assert card.render().splitlines() == [
        f"{RUNNING} {LAST}", "-# thinking: `a.txt` gives alpha = 3 and", "-# beta = 4 and points to no other...",
        *(f"{OK} reading {x}" for x in "abcd")]


def test_an_empty_thinking_block_says_thinking_over_a_note_and_a_harness_line_ends_at_one():
    """A note is the model's words like any other: a block of its reasoning says thinking over it, in the note's own call too,
    and it comes back; what a harness line says (a hop's, a retry's, the compaction's) holds through an empty block and ends
    at a note's first word. A note of two paragraphs is one line."""
    c = built({}, evs=[])[0]
    call, stop = se({"type": "message_start"}), se({"type": "content_block_stop", "index": 0})
    for ev in [call, *thinking(0, "The notes say Monday.\n\nNext the calendar.\n\n"), stop]:
        c.feed(ev)
    note = f"{RUNNING} The notes say Monday. Next the calendar."
    assert c.render() == note
    for ev in (call, None):                                             # the next call's, then one more in the same call
        assert ev is None or c.feed(ev) is False
        assert c.feed(thinking(0)[0]) is True and c.render() == f"{RUNNING} {words.THINKS}"
        assert c.feed(thinking(0, " \n")[1]) is False                   # no words: it is still a block of reasoning
        assert c.feed(stop) is True and c.render() == note
    for line in (words.MOVED.format(name="two"), words.AFTER_FAILED, words.COMPACTING):
        c.narration = line                                              # a harness line as Room._note and _new_card put it
        assert c.feed(call) is False and c.feed(thinking(0)[0]) is False and c.render() == f"{RUNNING} {line}"
        assert c.feed(stop) is False
        c.feed(call)
        assert [c.render() for ev in thinking(0, "Reading it again.") if c.feed(ev)] == [f"{RUNNING} Reading it again."]
        assert c.feed(stop) is False and c.feed(status(None, compact_result="success")) is False   # and only that line ends there


def test_the_models_own_words_have_a_width_of_their_own_and_every_other_line_holds_to_phone_width():
    """2026-12-22: the card showed the first 40 columns of what the model said, and of 1,728 such lines 97 percent were longer
    (words.OWN_WORDS has the rest). Its words show up to 240 columns, the state's dot among them; a harness line and a row
    are cut where they were."""
    c, said = Card(), "checking the notes "
    for line, shown in ((said * 10 + "and a date", said * 10 + "and a date"),                       # 200 characters: whole
                        (said * 12 + "reads now", said * 12 + "reads now"),                         # 240 columns with the dot
                        (said * 12 + "reads soon", (said * 12).strip() + " reads..."),              # one more: cut at a word
                        (said * 21 + "x", (said * 12).strip() + "...")):                            # 400 characters
        for ev in text(0, line):
            c.feed(ev)
        assert c.render() == f"{RUNNING} {shown}" and words.width(c.render()) <= words.OWN_WORDS == 240, len(line)
    for ev in tool(1, "a", "Bash", {"command": "true", "description": said * 10}) + [result("a")]:
        c.feed(ev)
    c.narration = words.MOVED.format(name="an account with a long name")   # over the model's words, as a hop puts it
    lines = c.render().splitlines()
    assert lines == [f"{RUNNING} still on it, moved to account an...", f"{OK} checking the notes checking the..."]
    assert all(words.width(x) <= words.PHONE == 40 for x in lines)


def test_an_image_never_read_bounces_once_at_stop(tmp_path):
    room = Room.__new__(Room)
    room.lock, room.rp, room.bounced = __import__("threading").Lock(), NS(read_paths=set()), False
    room.conf = {"privacy": "family"}            # any room: one read and not filed bounces too (test_pictures)
    (pic := tmp_path / "in" / "5" / "photo.png").parent.mkdir(parents=True)
    pic.write_bytes(b"example")
    room.to_open = {str(pic): "photo.png"}
    reason = room.stop_check(active=False)
    assert reason and "photo.png" in reason and "/in/5/photo.png" in reason
    assert room.stop_check(active=False) is None                       # once per result
    room.bounced = False
    assert room.stop_check(active=True) is None                        # Claude Code's own loop guard
    room.rp.read_paths.add(str(pic))
    pic.with_name("photo.seen.txt").write_text("seen in example\n")
    assert room.stop_check(active=False) is None                       # read and filed: nothing to say


# the rows in plain words (STYLE.md rule 4; the owner, 2026-10-19: a card a person who knows nothing can read)
MEM = "/home/someone/.local/state/yerk/memory"                         # the memory tree: "your notes", never a path


def rows(*calls, failed=()):
    """A card fed `calls` of (tool name, input), each result back in turn; its rows, without the head."""
    c = Card()
    for i, (name, args) in enumerate(calls):
        for ev in tool(i, f"t{i}", name, args):
            c.feed(ev)
        c.feed(result(f"t{i}", error=i in failed))
    return c.render().splitlines()[1:]


def test_rule_1_a_bash_row_is_its_own_description_never_the_command():
    told, bare = rows(("Bash", {"command": "sed -n '245p' yerk-snapshot-2026-10-06.md",
                                "description": "Look up Nora's Monday class"}),
                      ("Bash", {"command": "git status --short && ls"}))
    assert told == f"{OK} look up Nora's Monday class" and bare == f"{OK} running a command"
    assert "sed" not in told and "git" not in bare and "run " not in told + bare
    assert rows(("Bash", {"command": "x", "description": "PDF text of the EX-901 contract"})) == [
        f"{OK} PDF text of the EX-901 contract"]                       # an acronym keeps its capitals
    paths = rows(("Bash", {"command": "x", "description": "Run sed on memory/2026-10-06.md"}),
                 ("Bash", {"command": "x", "description": "Read `/home/someone/yerk-private/rooms.toml` and box-1.json"}),
                 ("Bash", {"command": "x", "description": "Check 24/7 and/or 10/19 on www.bdc.ca"}))
    assert paths == [f"{OK} run sed on the Oct 6 notes", f"{OK} read rooms and box-1",
                     f"{OK} check 24/7 and/or 10/19 on www.bdc.ca"]  # a path is its plain name; a fraction stays


def test_rule_2_a_search_says_where_and_what_in_words():
    notes, code, files = rows(("Grep", {"pattern": "EX-901|HELP-10001|Releases", "path": MEM}),
                              ("Grep", {"pattern": r"^\s*(owner|Nora)\b.*$", "path": "/home/someone/code/yerk-ai", "-i": True}),
                              ("Glob", {"pattern": "**/*.md", "path": MEM}))
    assert notes == f"{OK} searching your notes for EX-901..." and "|" not in notes       # cut at a word, phone width
    assert code == f"{OK} searching yerk-ai for owner, Nora" and files == f"{OK} looking for md files"
    assert words.width(notes) <= words.PHONE and "memory" not in notes


def test_rule_3_a_read_names_the_file_as_a_person_would():
    got = rows(("Read", {"file_path": f"{MEM}/daily/2026-10-06.md"}), ("Read", {"file_path": f"{MEM}/open-loops.md"}),
               ("Read", {"file_path": f"{MEM}/facts/nora.md"}), ("Read", {"file_path": f"{MEM}/MEMORY.md"}),
               ("mcp__yerk__read_memory", {"path": "rules.md", "lines": 40}),
               ("mcp__yerk__read_memory", {"path": "daily/2026-10-06.md:12", "from_line": 12}),
               ("Read", {"file_path": "/home/someone/code/yerk-ai/README.md"}))
    assert got == [f"{OK} reading the Oct 6 notes", f"{OK} reading your open items", f"{OK} reading nora's file",
                   f"{OK} reading the pinned notes", f"{OK} reading the rules", f"{OK} reading the Oct 6 notes",
                   f"{OK} reading README"]


def test_rule_4_a_recall_row_is_the_owners_own_words():
    [row] = rows(("mcp__yerk__recall", {"query": "Nora's Monday class", "k": 6}))
    assert row == f"{OK} looking up Nora's Monday class"


def test_rule_5_the_web_is_a_host_or_a_search():
    got = rows(("mcp__openclaw__web_fetch", {"url": "https://docs.example.org/a/very/long/path?b=1"}),
               ("WebFetch", {"url": "https://www.bdc.ca/en/rates", "prompt": "the base rate"}),
               ("WebSearch", {"query": "BDC prime rate October 2026"}),
               ("mcp__openclaw__web_search", {"query": "Rick Mercer BDC campaign", "count": 5}))
    assert got == [f"{OK} reading docs.example.org", f"{OK} reading www.bdc.ca", f"{OK} searching the web for BDC prime...",
                   f"{OK} searching the web for Rick Mercer..."]                   # a long query is cut at a word


def test_rule_6_yerks_own_tools_say_what_they_do():
    got = rows(("mcp__yerk__send", {"room": "work-room", "file": "/w/out/report.pdf", "text": "here"}),
               ("mcp__yerk__send", {"room": "work-room", "text": "on it"}),
               ("mcp__yerk__remember", {"text": "Nora's class moved to Tuesdays", "about": "Nora"}),
               ("mcp__yerk__hold", {"wait_for": "worker abc123", "reason": "its report"}),
               ("mcp__yerk__worker", {"action": "start", "brief": "read every room's token and report"}),
               ("mcp__yerk__worker", {"action": "report", "id": "abc123"}),
               ("mcp__yerk__schedule", {"action": "add", "name": "morning", "when": "every 1d", "what": "the brief"}),
               ("mcp__yerk__settings", {"model": "opus"}), ("mcp__yerk__settings", {"model": "claude-opus-5-5", "effort": "max"}),
               ("mcp__yerk__settings", {"effort": "high"}), ("mcp__yerk__settings", {}))
    assert got == [f"{OK} sending report.pdf", f"{OK} sending a message to work-room", f"{OK} filing a note",
                   f"{OK} waiting for worker abc123", f"{OK} starting a worker", f"{OK} reading worker abc123's report",
                   f"{OK} scheduling job morning", f"{OK} switching to opus", f"{OK} switching to Opus 5.5 at max thinking",
                   f"{OK} switching to high thinking", f"{OK} checking what this room runs"]
    assert "token" not in "\n".join(got) and "/w/" not in "\n".join(got)
    assert rows(("mcp__yerk__worker", {"action": "{x}"})) == [f"{OK} worker"]   # an unknown action never breaks the card


def test_rule_7_a_failure_keeps_its_words_and_two_in_a_row_fold_into_one():
    [one] = rows(("Bash", {"command": "F=box-2026-10-06.json; jq . $F", "description": "Pull item 274 from the box export"}),
                 failed={0})
    assert one == f"{FAILED} pull item 274 from the box export"
    got = rows(("Read", {"file_path": f"{MEM}/open-loops.md"}),
               ("Bash", {"command": "F=box-2026-10-06.json; jq . $F", "description": "Pull item 274 from the box export"}),
               ("Bash", {"command": "for n in 274 308 309; do echo $n; done", "description": "Check items 274, 308 and 309"}),
               ("Bash", {"command": "cat box-2026-10-06.json", "description": "Read the export whole"}),
               ("Bash", {"command": "grep -n '08:37\\|09:51' daily/2026-10-06.md", "description": "Check the 8:37 and 9:51 entries"}),
               failed={1, 2, 3})
    assert got == [f"{OK} reading your open items", f"{FAILED} that did not work, trying another way",
                   f"{OK} check the 8:37 and 9:51 entries"]
    assert not any(x in "\n".join(got) for x in ("jq", "for n", "cat ", "exit", "stderr", "$F"))
    many = rows(*[("Read", {"file_path": f"{MEM}/daily/2026-10-{d:02d}.md"}) for d in range(1, 15)],
                ("Bash", {"command": "a"}), ("Bash", {"command": "b"}), failed={14, 15})
    assert many[0] == "-# 3 earlier steps" and len(many) == 13 and many[-1] == f"{FAILED} that did not work, trying another way"


def test_a_row_reads_the_same_from_the_streamed_input_as_from_the_message():
    """Claude Code streams a call's input before the whole message lands: the row it makes then is the same row."""
    for name, args in [("Bash", {"command": "sed -n '245p' x.md", "description": "Look up Nora's Monday class"}),
                       ("Bash", {"command": "git status --short"}), ("Grep", {"pattern": "EX-901|Releases", "path": MEM}),
                       ("Read", {"file_path": f"{MEM}/daily/2026-10-06.md"}), ("mcp__yerk__recall", {"query": "Nora"})]:
        c = Card()
        c.feed(se({"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "s",
                                                                                 "name": name, "input": {}}}))
        c.feed(se({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta",
                                                                        "partial_json": json.dumps(args)}}))
        c.feed(se({"type": "content_block_stop", "index": 0}))
        streamed = c.render()
        c.feed({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "s", "name": name, "input": args}]}})
        assert streamed == c.render() and "sed" not in streamed and "git" not in streamed, streamed


def test_rule_8_every_row_holds_to_phone_width_cut_at_a_word():
    q = "what did Nora say about the Monday swim class and the garden plan for the third plot"
    [row] = rows(("mcp__yerk__recall", {"query": q, "k": 6}))
    assert row == f"{OK} looking up what did Nora say..." and words.width(row) <= words.PHONE


# a room with people: its holding line and a step count, never a step (2026-10-21: a person's card listed the steps of a
# file build); the owner's card stays byte for byte what it was. Synthetic turn: no person's words.
HOLDING = "Measuring both from the hotel now, links included. Back in about two minutes."


def long_turn(room):
    evs = [se({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking"}}),
           se({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking":
               "The plan is to rebuild the trip file from the last one and check it page by page before it goes"}}),
           se({"type": "content_block_stop", "index": 0}),
           se({"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}}),
           se({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta",
                                                                     "text": "Running the full chain end to end"}})]
    calls = [("Bash", {"command": "python3 x.py", "description": "Writing extract script for the trip file"}),
             ("Read", {"file_path": "/w/notes/trip.md"}), ("Grep", {"pattern": "dinner|fado", "path": "/w/memory/daily"}),
             ("mcp__web-ladder__web_fetch", {"url": "https://www.example.pt/menu"}),
             ("mcp__yerk__send", {"room": room, "text": HOLDING}),
             ("Bash", {"command": "false", "description": "Rebuild the test Word file"}),
             ("Bash", {"command": "false", "description": "Rebuild the test Word file again"}),
             ("Write", {"file_path": "/w/work/render.py"}), ("Edit", {"file_path": "/w/work/render.py"}),
             ("mcp__yerk__schedule", {"action": "add", "name": "check-booked"}), ("Glob", {"pattern": "**/*.pdf"}),
             ("mcp__yerk__remember", {"text": "a line"}), ("WebSearch", {"query": "fado houses near the hotel"}),
             ("Bash", {"command": "pdftotext a b", "description": "Pull the rebuilt file into text"}),
             ("mcp__yerk__send", {"room": room, "file": "/w/outbox/v5.pdf", "text": "The new one"}),
             ("mcp__yerk__send", {"room": "another-room", "text": "A note for the other room"}),
             ("Read", {"file_path": "/w/work/2026-10-21.md"})]
    for n, (name, args) in enumerate(calls):
        evs += tool(2 + n, f"t{n}", name, args) + [result(f"t{n}", error=n in (5, 6))]
    return evs


OWNER_TODAY = "\n".join([
    "🟠 Running the full chain end to end",
    "-# thinking: The plan is to rebuild the",
    "-# trip file from the last one and...",
    "-# 4 earlier steps",
    "🟢 sending a message to family-room",
    "🔴 that did not work, trying another way",
    "🟢 writing render",
    "🟢 editing render",
    "🟢 scheduling job check-booked",
    "🟢 looking for pdf files",
    "🟢 filing a note",
    "🟢 searching the web for fado houses...",
    "🟢 pull the rebuilt file into text",
    "🟢 sending v5.pdf",
    "🟢 sending a message to another-room",
    "🟢 reading the Oct 21 notes",
])


def test_an_owner_room_renders_byte_identical_to_main():
    """OWNER_TODAY is main's own render of this turn (e9d936e, before the people card), every byte."""
    c = Card(thinking=True)
    for ev in long_turn("family-room"):
        c.feed(ev)
    assert c.render() == OWNER_TODAY
    assert c.owed("the turn was cut", "which is closest") == OWNER_TODAY.replace(
        "🟠 Running the full chain end to end", '🔴 not answered\nthe turn was cut\n-# you asked: "which is closest"')


def test_a_room_with_people_shows_its_holding_line_and_a_step_count_never_a_step():
    c, seen = Card(people="family-room"), []
    assert c.render() == f"{RUNNING} {START}"
    for ev in long_turn("family-room"):
        c.feed(ev)
        seen.append(c.render())
    assert seen[12] == f"{RUNNING} {START}\n-# step 2"                      # before its holding line: working on it
    assert c.render() == f"{RUNNING} Measuring both from the hotel now,\nlinks included. Back in about two...\n-# step 17"
    names = {line[2:] for line in OWNER_TODAY.splitlines()[4:]} | {"Running the full chain", "thinking", "earlier steps",
                                                                     "A note for the other room", "The new one"}
    for card in seen:
        assert not any(n in card for n in names), card
        assert all(words.width(line) <= words.PHONE for line in card.splitlines())
    assert c.owed("the turn was cut", "which is closest") == \
        f'{FAILED} not answered\nthe turn was cut\n-# you asked: "which is closest"\n-# step 17'
    owner = Card()                                                            # an owner card hears no holding line
    for ev in long_turn("family-room"):
        owner.feed(ev)
    assert owner.holding == "" and Card(people="family-room").people == "family-room"


def test_a_harness_line_shows_on_a_people_card_until_its_holding_line():
    c = Card(people="r")
    c.narration = "picking up where it left off"
    for ev in tool(0, "a", "Read", {"file_path": "/w/x.md"}) + [result("a")]:
        c.feed(ev)
    c.feed(se({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Internal plan text"}}))
    assert c.render() == f"{RUNNING} picking up where it left off\n-# step 1"
    for ev in tool(2, "b", "mcp__yerk__send", {"room": "r", "text": "\nOn it, back in five."}):
        c.feed(ev)
    assert c.render() == f"{RUNNING} On it, back in five.\n-# step 2"


# Every room gets the owner rooms' rows (2026-11-08: every Yerk room shows the same card), a room with people
# its thinking line still owner-only, card = "steps" (2026-11-03) or any other value too; card = "count", the 2026-10-21 shape.
ROWS_TODAY = "\n".join(OWNER_TODAY.splitlines()[:1] + OWNER_TODAY.splitlines()[3:])     # OWNER_TODAY less its thinking line


def built(conf, name="family-room", evs=None):
    """The card Room._new_card builds from a room's block, fed the long turn (or `evs`), and every render on the way."""
    room, seen = Room.__new__(Room), []
    room.name, room.conf, room.channel = name, conf, NS(open_card=lambda room, text: seen.append(text))
    room._new_card()
    for ev in long_turn(name) if evs is None else evs:
        room.card.feed(ev)
        seen.append(room.card.render())
    return room.card, seen


def test_a_room_with_people_whose_block_says_card_steps_shows_a_row_per_step():
    for conf in ({}, {"card": "steps"}, {"card": "rows"}, {"card": "Count"}, {"card": True}, {"card": ["count"]}):   # the default
        c, seen = built({"privacy": "family", "people": [1], "thinking_panel": True, **conf})
        assert seen[0] == f"{RUNNING} {START}" and c.render() == ROWS_TODAY and c.holding == "" and not c.thinking_on, conf
        assert c.people == "" and all(words.width(line) <= words.PHONE for card in seen for line in card.splitlines()), conf
    assert "-# 4 earlier steps" in ROWS_TODAY and f"{FAILED} that did not work, trying another way" in ROWS_TODAY   # the folds
    assert c.owed("the turn was cut", "which is closest") == ROWS_TODAY.replace(
        "🟠 Running the full chain end to end", '🔴 not answered\nthe turn was cut\n-# you asked: "which is closest"')
    for conf in ({}, {"card": "steps"}, {"card": "count"}):   # an owner room's card is as it was, with or without the key
        assert built({"thinking_panel": True, **conf})[0].render() == OWNER_TODAY, conf
    assert "card" in ROOM_KEYS and f"- `card`: {ROOM_WORDS['card']}\n" in (REPO / "docs" / "settings.md").read_text()


def test_a_room_with_people_whose_block_says_card_count_keeps_its_holding_line_and_step_count():
    people = f"{RUNNING} Measuring both from the hotel now,\nlinks included. Back in about two...\n-# step 17"
    c, seen = built({"privacy": "family", "people": [1], "card": "count"})
    assert c.render() == people and seen[13] == f"{RUNNING} {START}\n-# step 2" and c.people == "family-room"
