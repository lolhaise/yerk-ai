"""Checks the chain of rules that send a room's final text back before it is posted (the Stop hook): one turn is made for each of the nine, and what
the model is told, the row the morning diff counts and the line in the log are pinned whole. Each rule keeps its place in the order, so a final that
two of them would send back is sent back by the first, and each has one say a result: the same final passes the second time and the next result's does
not. The turns are the ones each rule's own tests make, placeholders all."""
from __future__ import annotations

import logging

import pytest
import test_fold
import test_paste
from test_evidence_person_quote import CASES
from test_gates import BOARD_FINAL, FILED_ONLY, MARKS, PLAN_ABOVE, REPORT_STEPS, SQUARES_FINAL, call, human_turn, setup, stream
from test_sheet_hard import PASTE

from yerk_ai import shape, words

STOP = {"hook_event_name": "Stop", "stop_hook_active": False}
SAID = "Sam wants the seating plan kept on paper."


def stub(y, room):
    stream(room, *REPORT_STEPS)
    return FILED_ONLY


def filing(y, room):
    stream(room, ("say", "Filing it, then the build."), ("call", "mcp__yerk__remember"), ("call", "Bash"))
    return "The build is green.\n\nFiled: rules.md:115, the rule now says so."


def board(y, room):
    room.conf = {**room.conf, "people": [7]}
    return BOARD_FINAL


def pasted(y, room):
    test_paste.posted(y, "example-room", test_paste.PLAN, 1)
    room.evidence.observe({"type": "assistant", "message": {"content": [        # its claims sheet written: the sheet rule has nothing to say
        {"type": "tool_use", "id": "s0", "name": "Write", "input": {"file_path": "/w/claims.md"}}]}})
    return test_paste.PLAN


def folded(y, room):
    test_fold.turn(room, "41")
    return test_fold.WRONG


def filed_words(y):
    return words.FILING_TOLD.format(head="Filed: rules.md:115, the rule now says so.", sentence=shape.sentence("reader", y.memory.docs).rsplit(" (", 1)[0])


def yesterday(y):
    return f"{test_paste.posted(y, 'example-room', 'a line of its own', 1)} at 19:22"


NOTE, BOARD = PLAN_ABOVE.split("\n\n")[0], "4 lines with a checklist mark, the colour key or what unblocks it"
# rule: (its turn's final, what the model is told, the rule its row is written under, what was found, the line in the log after "Stop bounced once: ")
TURNS = {
    "stub": (stub, lambda y: words.STUB.format(head=FILED_ONLY[:80]), "stub", lambda y: f"{len(FILED_ONLY)} characters after the remember call, opening as a filing",
             "the final text only reports a filing ({found})"),
    "filing": (filing, filed_words, "filing", lambda y: "a filing report: Filed: rules.md:115, the rule now says so.", "the final reports a filing ({found})"),
    "note": (lambda y, room: PLAN_ABOVE, lambda y: words.NOTE.format(head=NOTE[:80]), "note",
             lambda y: f"a {len(NOTE)}-character note before the answer: a directive and a shape word, and a rulebook tag",
             "a note to yourself before the answer ({found})"),
    "board": (board, lambda y: words.BOARD.format(found=BOARD), "board", lambda y: BOARD, "a status board in a room with people ({found})"),
    "retired": (lambda y, room: SQUARES_FINAL, lambda y: words.RETIRED.format(found="3 lines with 🟦 🟨"), "retired", lambda y: "3 lines with 🟦 🟨",
                "a retired mark in a room without people ({found})"),
    "paste": (pasted, lambda y: words.PASTE.format(when=yesterday(y)), "paste", lambda y: words.PASTE_FOUND.format(n=4, s="s", when=yesterday(y)),
              "a fenced block posted on an earlier day ({found})"),
    "sheet": (lambda y, room: PASTE, lambda y: words.SHEET.format(done=words.SHEET_STOP[0], what="the fenced block in your final message", thing="block",
                                                                  where=(y.state / "rooms" / "example-room" / "work").resolve() / "claims.md",
                                                                  again=words.SHEET_STOP[1], next=words.SHEET_STOP[2]),
              "sheet", lambda y: "pasted a block with no claims sheet written this turn", "{found}"),
    "said": (lambda y, room: SAID, lambda y: words.SAID.format(name="Sam"), "person-refused", lambda y: f'Sam: "{SAID}"; tools this turn: none', "{found}"),
    "fold": (folded, lambda y: words.FOLD.format(text="41"), "fold", lambda y: "message m2 folded in with 41, and the final names none of it",
             "a folded message the reply never names ({found})"),
}


def ended(y, caplog, final, **more):
    """One Stop: the hook's answer, the shadow rows it wrote, the oldest first, and its lines in the log."""
    had = {r["id"] for r in y.ledger.rows(200, "shadow")}
    caplog.clear()
    with caplog.at_level(logging.INFO):
        out = call(y, {**STOP, "last_assistant_message": final, **more})
    rows = [r for r in reversed(y.ledger.rows(200, "shadow")) if r["id"] not in had]
    return out, rows, [r.getMessage() for r in caplog.records if "Stop bounced" in r.getMessage()]


@pytest.mark.parametrize("name", TURNS)
def test_a_turn_of_each_rule_is_sent_back_once_with_its_words_its_row_and_its_line(name, tmp_path, caplog):
    turn, told, rule, found, line = TURNS[name]
    y, room, _ = setup(tmp_path, MARKS)
    human_turn(room)
    final = turn(y, room)
    out, rows, lines = ended(y, caplog, final)
    assert out == {"decision": "block", "reason": told(y)}
    first = {k: rows[0][k] for k in ("room", "session_id", "turn", "rule", "detail", "reply_chars")}
    assert first == {"room": "example-room", "session_id": "sid-g", "turn": "tk-1", "rule": rule, "detail": found(y), "reply_chars": len(final)}
    assert [r["rule"] for r in rows].count(rule) == 1 and "person" not in [r["rule"] for r in rows]     # a claim refused is no shadow row beside it
    assert lines == [f"room example-room: Stop bounced once: {line.format(found=found(y))}"]
    assert ended(y, caplog, final)[::2] == ({}, [])                                         # its one say of this result
    room._new_card()                                                                        # the next result
    human_turn(room)
    final = turn(y, room)
    assert ended(y, caplog, final, stop_hook_active=True)[::2] == ({}, [])                  # Claude Code's own guard: nothing is asked
    out, rows, lines = ended(y, caplog, final)
    assert out == {"decision": "block", "reason": told(y)} and rows[0]["rule"] == rule and len(lines) == 1


def test_a_final_many_rules_would_send_back_is_sent_back_by_each_in_the_chains_order(tmp_path, caplog):
    """One final, one result: a filing report in a plan for the answer, a claim about someone nothing was read about, a retired mark and an old
    block, on a message folded in that it never names. Each Stop is the next rule's say, and then it goes out."""
    y, room, _ = setup(tmp_path, MARKS)
    test_paste.posted(y, "example-room", test_paste.PLAN, 1)
    test_fold.turn(room, "77")
    stream(room, ("say", "Filing it, then the build."), ("call", "mcp__yerk__remember"))
    final = "\n\n".join(["Filed. " + NOTE, CASES["Sam"], "-# 🟦 me", test_paste.PLAN])
    said = []
    while len(said) < 12 and (got := ended(y, caplog, final))[0]:
        said.append(got[1][0]["rule"])
    assert said == ["filing", "note", "retired", "paste", "sheet", "person-refused", "fold"]
    room._new_card()
    test_fold.turn(room, "77")
    stream(room, ("say", "Filing it."), ("call", "mcp__yerk__remember"))
    assert ended(y, caplog, "Filed. " + CASES["Sam"])[1][0]["rule"] == "stub"               # ahead of the filing, the claim and the fold
    assert ended(y, caplog, "Filed. " + CASES["Sam"])[1][0]["rule"] == "person-refused"     # a stub sent back is not asked about its filing again


def test_the_two_checks_ahead_of_the_chain_have_one_say_a_result_too(tmp_path, caplog):
    """A picture never opened, then a turn that ran tools and ends with nothing: neither writes a shadow row of its own."""
    y, room, _ = setup(tmp_path, MARKS)
    for _ in range(2):
        room._new_card()
        human_turn(room, "what is on it?")
        room.to_open = {"/in/m1/plan.png": "plan.png"}
        out, rows, lines = ended(y, caplog, "A plan.")
        assert out["reason"].startswith("You were sent plan.png and have not opened it.") and rows == []
        assert lines == ["room example-room: Stop bounced once: an image was never read, or a picture never filed"]
        stream(room, ("say", "Looking."), ("call", "Bash"))
        out, rows, lines = ended(y, caplog, "")
        assert '"what is on it?"' in out["reason"] and rows == []
        assert lines == ["room example-room: Stop bounced once: the turn ended with nothing visible"]
        assert ended(y, caplog, "")[::2] == ({}, []) == ended(y, caplog, "A plan.")[::2]
    assert [r["rule"] for r in y.ledger.rows(9, "gates")] == ["silent-ending"] * 2
