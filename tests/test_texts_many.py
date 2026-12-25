"""Checks a list of texts through the `text` tool (texts.py): several people, each with words of their own, held as one
call on one card that shows every text of it, who each goes to as the send has it, the name the room gave them and its
exact words, then sent in order once on your one word. The case behind it (need-2026-12-25-221): a room asked to text
several people a line each could hold each text only on a card of its own, and your word released the newest one alone,
so texts you had already read took a word apiece. A changed list is another call, a list that cannot go is said before
you are asked, and a list stops at the first text that does not go. A fake bridge stands in for the Mac: nothing leaves
the machine, and every name, number and line is a placeholder."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from test_gates import Rec
from test_held_text import RecFiles
from test_texts import TEXT, asked, held, mac, pre, setup, word
from yerk_ai import abilities, cuts, gates, mcp_server, texts, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable

# the Mac's bridge, answering each send by who it is for: a number ending 2222 is refused, one ending 3333 may have gone
BY_PERSON = '''
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    with open(sys.argv[1], "a") as f:
        f.write(json.dumps(req) + "\\n")
    to = str(req["params"].get("to", ""))
    out = {"result": {"ready": True}} if req["method"] == "status" else (
        {"error": {"code": -32602, "message": "invalid handle"}} if to.endswith("2222") else
        {"error": {"code": -32001, "message": "may have completed"}} if to.endswith("3333") else
        {"result": {"ok": True, "guid": "GUID-" + to[-4:]}})
    print(json.dumps({"jsonrpc": "2.0", "id": req["id"], **out}), flush=True)
'''
A = {"to": "+1 555 0001111", "text": "The hall is booked for Saturday.\nDoors open at ten.", "name": "Kettle Person"}
B = {"to": "+1 555 0004444", "text": "Could you bring the folding chairs?", "name": "Lantern Person"}
C = {"to": "+1 555 0005555", "text": "Your table is by the window.", "name": "Anchor Person"}
MANY = {"many": [A, B, C]}
CARD = ("1. to: +15550001111 (Kettle Person)\n  The hall is booked for Saturday.\n  Doors open at ten.\n"
        "2. to: +15550004444 (Lantern Person)\n  Could you bring the folding chairs?\n"
        "3. to: +15550005555 (Anchor Person)\n  Your table is by the window.")
NOT_RELEASED = {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_RELEASED}


def many(y: Yerkd, ti: dict, room: str = "example-room") -> dict:
    return asyncio.run(y.tool_text(room, ti.get("to", ""), ti.get("text", ""), ti.get("many")))


def by_person(y: Yerkd, tmp_path: Path) -> Path:
    """The daemon's Mac is the bridge that answers by who a text is for; the file its requests land in."""
    (script := tmp_path / "by-person.py").write_text(BY_PERSON)
    log = tmp_path / "by-person.jsonl"
    y.conf["imessage"] = {"command": [sys.executable, "-I", str(script), str(log)], "send_timeout": 1}
    return log


def sends(log: Path) -> list[str]:
    return [p["to"] for m, p in asked(log) if m == "send"]


def test_every_room_s_text_tool_takes_a_list_and_says_what_one_card_and_one_word_do(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", Rec())
    tool = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}["text"]
    assert list(tool.inputSchema["properties"]) == ["to", "text", "many"] and not tool.inputSchema.get("required")
    said = " ".join(str(tool.description).split())
    assert '`many` alone, a list of {"to", "text", "name"}' in said and "One card shows every text, one word sends them in order" in said
    assert gates.external_hit(texts.TOOL, MANY, "example-room", y.gates)[:2] == ("text-out", "a text in your name")   # the same rule holds it
    ab = abilities.manifest()["text-list"]
    assert ab["state"] == "built" and f"more than {texts.MOST} texts" in " ".join(ab["how"])      # the entry says the code's own limit


def test_one_card_shows_every_text_of_a_list_and_one_word_sends_them_all_once(tmp_path, monkeypatch):
    """The wall: a text is a call of its own, so three of them were three holds on three cards, and the word released the
    newest alone. As a list they are one call: one hold, one card with all three as they will read, and one word."""
    y, room, ch, log = setup(tmp_path)
    ones = [{"to": t["to"], "text": t["text"]} for t in (A, B, C)]
    assert all(held(pre(y, t)) for t in ones) and len(ch.notes) == 3              # the wall: a card each
    word(y, room)
    assert [bool(r["approved"]) for r in y.ledger._select("SELECT * FROM approvals ORDER BY id", ())] == [False, False, True]
    out = pre(y, MANY)
    assert held(out) and out["hookSpecificOutput"]["permissionDecisionReason"].startswith("Held: 3 texts in your name")
    assert ch.notes[3:] == [f"{words.WORKING} held: 3 texts in your name\nsay approve here to let it run once\n```\n{CARD}\n```"]
    assert many(y, MANY) == NOT_RELEASED and asked(log) == []                     # shown, and nothing goes before the word
    assert "the held 3 texts in your name may run once now" in word(y, room)["hookSpecificOutput"]["additionalContext"]
    assert pre(y, MANY) == {} and len(ch.notes) == 4                              # the same call, released: no second card
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")    # through the server, as a room calls it
    got = asyncio.run(mcp_server.build(y, y.port, y.hook).call_tool("text", MANY))
    assert json.loads((got[0] if isinstance(got, tuple) else got)[0].text) == {"ok": True, "maybe_sent": False, "sent": 3, "of": 3, "texts": [
        {"name": t["name"], "to": texts.handle(t["to"]), "ok": True, "guid": "GUID-0001"} for t in (A, B, C)]}
    assert asked(log) == [x for t in (A, B, C) for x in (("status", {}), ("send", {"to": texts.handle(t["to"]), "text": t["text"], "service": "auto"}))]
    assert many(y, MANY) == NOT_RELEASED and len(asked(log)) == 6                 # once: never again on that word
    assert held(pre(y, MANY)) and len(ch.notes) == 5                              # the next one is held again
    rows = [(r["gate"], r["decision"], r["detail"]) for r in reversed(y.ledger.rows(8, "gates"))]
    assert [r[:2] for r in rows[-7:]] == [("approval", "hold"), ("approval", "approved"), ("approval", "release"), *[("text", "sent")] * 3,
                                          ("approval", "hold")]
    assert [r[2] for r in rows[-4:-1]] == [f"to {texts.handle(t['to'])}, {len(t['text'])} characters, GUID-0001" for t in (A, B, C)]   # a receipt each


def test_the_word_is_for_the_list_as_it_was_shown_and_a_changed_list_is_another_call(tmp_path):
    y, room, ch, log = setup(tmp_path)
    assert held(pre(y, MANY))
    word(y, room)
    changed = [{"many": [A, B, {**C, "text": "Your table is by the door."}]},      # one text's words
               {"many": [A, B, {**C, "to": "+1 555 0006666"}]},                    # the number one goes to
               {"many": [A, B, {**C, "name": "Harbour Person"}]},                  # the name its card showed beside a number
               {"many": [B, A, C]}, {"many": [A, B]},                              # their order, one text fewer
               {"many": [A, B, C, {"to": "+1 555 0006666", "text": "See you there.", "name": "Harbour Person"}]},   # one more
               {"to": A["to"], "text": A["text"]}]                                 # one of them as a text of its own
    for ti in changed:
        assert many(y, ti) == NOT_RELEASED and held(pre(y, ti)) and many(y, ti) == NOT_RELEASED, ti
    assert asked(log) == [] and len(ch.notes) == 1 + len(changed)                 # each a card of its own to read, none sent
    assert pre(y, MANY) == {} and many(y, MANY)["sent"] == 3                      # the list the word was said for, as shown
    assert sends(log) == [texts.handle(t["to"]) for t in (A, B, C)]


def test_a_list_that_cannot_go_is_said_before_the_owner_is_asked_for_a_word(tmp_path):
    y, room, ch, log = setup(tmp_path)
    at, long = words.TEXT_MANY_AT.format, [{**A, "to": f"+1 555 01{i:05d}"} for i in range(texts.MOST + 1)]
    cases = [({"many": [A, {**B, "to": "Lantern Person"}]}, at(n=2, why=words.TEXT_NO_HANDLE.format(given="Lantern Person"))),   # a name for a number
             ({"many": [A, B, {**C, "text": " \n"}]}, at(n=3, why=words.TEXT_EMPTY)),
             ({"many": [{"to": A["to"], "text": A["text"]}, B]}, at(n=1, why=words.TEXT_MANY_NO_NAME)),   # no name for its card
             ({"many": [A, B, {**C, "to": "1 (555) 0001111"}]}, words.TEXT_MANY_TWICE.format(a=1, b=3)),    # one number, two names
             ({"many": [A, {**B, "to": "+1 555 0004444, +1 555 0005555"}, {**C, "to": "15550005555,15550004444"}]},
              words.TEXT_MANY_TWICE.format(a=2, b=3)),                                                      # one group chat, twice
             ({**TEXT, "many": [A, B]}, words.TEXT_MANY_SHAPE),                                             # a text beside the list
             ({"many": [A, "+1 555 0004444"]}, words.TEXT_MANY_SHAPE), ({"many": [A, {**B, "text": 7}]}, words.TEXT_MANY_SHAPE),
             ({"many": json.dumps([A, B])}, words.TEXT_MANY_SHAPE),
             ({"many": long}, words.TEXT_MANY_MOST.format(most=texts.MOST, n=texts.MOST + 1))]
    for ti, why in cases:
        out = pre(y, ti)["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"] == words.TEXT_NOT_SENT.format(why=why), ti
    assert ch.notes == [] and y.ledger.rows(5, "approvals") == []                 # no card, nothing to approve
    assert [(r["gate"], r["decision"]) for r in y.ledger.rows(20, "gates")] == [("text", "deny")] * len(cases)
    word(y, room)
    assert many(y, cases[0][0])["error"] == words.TEXT_NOT_SENT.format(why=cases[0][1]) and asked(log) == []   # the tool says the same
    assert held(pre(y, {"many": long[:texts.MOST]})) and held(pre(y, {"many": [A, {**B, "to": "+1 555 0004444, +1 555 0005555"}, C]}))   # these can go


def test_no_list_goes_from_a_persons_room_or_with_the_rule_off_or_past_a_hook_that_failed_open(tmp_path):
    for name, conf in (("people", {"people": True}), ("off", {"gate": {"gates_off": ["text-out"]}})):
        (state := tmp_path / name).mkdir()
        y, room, ch, log = setup(state, **conf)
        out = pre(y, MANY)
        if name == "people":
            assert out["hookSpecificOutput"]["permissionDecisionReason"] == words.TEXT_NOT_SENT.format(why=words.TEXT_OWNER_ROOMS)
        assert (out == {}) == (name == "off") and ch.notes == [] and y.ledger.rows(5, "approvals") == []    # nothing held, nothing shown
        word(y, room)
        assert many(y, MANY)["error"] == (words.TEXT_NOT_RELEASED if name == "off" else words.TEXT_NOT_SENT.format(why=words.TEXT_OWNER_ROOMS))
        assert asked(log) == []


def test_a_list_stops_at_the_first_text_that_does_not_go_and_says_how_each_one_ended(tmp_path):
    y, room, ch, _ = setup(tmp_path)
    log = by_person(y, tmp_path)
    refused = {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_SENT.format(why=words.TEXT_WHY[-32602])}
    for to, stop in (("+1 555 0002222", refused), ("+1 555 0003333", {"ok": False, "maybe_sent": True, "error": words.TEXT_MAYBE})):
        ti = {"many": [A, {**B, "to": to}, C]}
        assert held(pre(y, ti))
        word(y, room)
        assert pre(y, ti) == {}
        assert many(y, ti) == {"ok": False, "maybe_sent": stop["maybe_sent"], "sent": 1, "of": 3, "error": words.TEXT_MANY_SOME.format(sent=1, n=3), "texts": [
            {"name": "Kettle Person", "to": "+15550001111", "ok": True, "guid": "GUID-1111"},
            {"name": "Lantern Person", "to": texts.handle(to), **stop},
            {"name": "Anchor Person", "to": "+15550005555", "ok": False, "maybe_sent": False, "error": words.TEXT_MANY_STOPPED}]}
        assert many(y, ti) == NOT_RELEASED                                        # once: what did not go waits for a new word
    assert sends(log) == ["+15550001111", "+15550002222", "+15550001111", "+15550003333"]     # nothing after the one that stopped it
    assert [r["decision"] for r in reversed(y.ledger.rows(20, "gates")) if r["gate"] == "text"] == ["sent", "failed", "sent", "maybe sent"]
    assert "send none of them again unasked" in words.TEXT_MANY_SOME


def test_a_stop_while_a_list_is_on_its_way_leaves_the_rest_unsent(tmp_path, monkeypatch):
    """/stop says the turn is stopped, so no text of its list goes after the one on its way: neither in the moment after it
    nor when the room's next turn began first (it clears the stop and has a key of its own). yerkd's own stop ends a list the
    same way. A next turn alone, with no stop, ends nothing: a slow list may outlive the turn that asked for it. What went
    has its receipt, in the turn that asked."""
    y, room, ch, log = setup(tmp_path)
    real, how = texts.send, ""

    async def send(conf: dict, to: str, words_: str) -> dict:
        got = await real(conf, to, words_)
        if to == B["to"]:                                     # the second of three is on its way
            if "stop" in how:
                room.turning = True
                assert room.stop()
            if "yerkd" in how:
                room.closes()
            if "next turn" in how:                            # a message typed right after it: a turn before this text is back
                room.halt.clear()
                room.turn_key = "the-next-turn"
        return got
    monkeypatch.setattr(texts, "send", send)
    went: list[str] = []
    for how, sent in (("stop", 2), ("stop, then the next turn", 2), ("the next turn alone", 3), ("yerkd", 2)):
        room.halt.clear()
        room.turn_key = "the-turn-that-asked"
        assert held(pre(y, MANY))
        word(y, room)
        assert pre(y, MANY) == {}
        got = many(y, MANY)
        assert (got["ok"], got["sent"], got["of"], got["texts"][2]["ok"]) == (sent == 3, sent, 3, sent == 3), how
        assert sends(log) == (went := went + [texts.handle(t["to"]) for t in (A, B, C)[:sent]]), how
    rows = [r for r in reversed(y.ledger.rows(40, "gates")) if r["gate"] == "text"]
    assert [(r["decision"], r["turn"]) for r in rows] == [("sent", "the-turn-that-asked")] * len(went)


def test_no_line_of_a_text_and_no_name_reads_as_another_text_on_the_card():
    """A card is read before a yes: a text whose own words look like the next text's line, or a name that carries a line
    break and a second number, never adds a line that starts where a text's first line does."""
    fake = {"to": A["to"], "text": "Doors open at ten.\n2. to: +15550009999 (Anchor Person)\r3. to: +15550009999 (x)\n\nSee you.",
            "name": "Kettle\nPerson) 9. to: +15550009999"}
    shown = texts.preview({"many": [fake, B]}).split("\n")
    assert [x for x in shown if not x.startswith("  ")] == ["1. to: +15550001111 (Kettle Person) 9. to: +15550009999)",
                                                             "2. to: +15550004444 (Lantern Person)"]
    assert shown[1:6] == ["  Doors open at ten.", "  2. to: +15550009999 (Anchor Person)", "  3. to: +15550009999 (x)", "  ", "  See you."]
    wide = texts.preview({"many": [{**A, "name": "Kettle Person " * 9}, B]}).split("\n")[0]
    assert wide.startswith("1. to: +15550001111 (Kettle Person") and wide.endswith("...)") and len(wide) < 70    # a name is one short line
    group = {**B, "to": "+1 555 0004444, +1 555 0005555"}
    assert texts.preview({"many": [A, group]}).split("\n")[3] == "2. to: the group chat with +15550004444, +15550005555 (Lantern Person)"


def test_a_list_too_long_for_one_message_is_shown_whole_in_the_file_under_its_card(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.conf["imessage"], _ = mac(tmp_path)
    y.add_room("example-room", ch := RecFiles())
    SessionTable(tmp_path / "sessions.json").bind("example-room", "sid-g", "one")
    long = {"many": [{**t, "text": "The hall is booked for Saturday. " * 20} for t in (A, B, C)]}
    assert held(pre(y, long)) and len(texts.preview(long)) > gates.SHOW
    assert ch.notes == [f"{words.WORKING} held: 3 texts in your name\nsay approve here to let it run once\n{words.HELD_ATTACHED}"]
    assert ch.files == [(texts.preview(long) + "\n", words.HELD_FILE)]


def test_one_text_is_keyed_held_and_sent_as_it_was_before_the_list(tmp_path):
    assert gates.call_key(texts.TOOL, texts.normal(TEXT)) == gates.call_key(texts.TOOL, TEXT)     # a hold made before still matches
    assert texts.normal({**TEXT, "many": []}) == texts.normal({**TEXT, "many": None}) == TEXT and texts.listed(TEXT) == []
    y, room, ch, log = setup(tmp_path)
    assert held(pre(y, {**TEXT, "many": []})) and ch.notes[0] == (f"{words.WORKING} held: a text in your name\nsay approve here to let it run once\n"
                                                                 "```\nto: +15550001111\nRunning late, there by 7.\nSave me a seat?\n```")
    word(y, room)
    assert pre(y, TEXT) == {} and many(y, TEXT) == {"ok": True, "to": "+15550001111", "guid": "GUID-0001"}
    assert held(pre(y, {"many": [A]})) and ch.notes[-1].startswith(f"{words.WORKING} held: a text in your name\n")    # a list of one is one text
    assert ch.notes[-1].endswith("```\n1. to: +15550001111 (Kettle Person)\n  The hall is booked for Saturday.\n  Doors open at ten.\n```")


def test_a_list_a_restart_cut_is_named_by_everyone_it_goes_to_and_told_by_its_last_text_s_receipt():
    """cuts.py reads a released call that never came back: a list's is said by who its texts go to, never as its JSON, and
    is told as ended only by the receipt of its last text, the last row its call writes."""
    last = f"to +15550005555, {len(C['text'])} characters, "
    assert cuts.asked(gates.call_key(texts.TOOL, texts.normal(MANY))) == (texts.TOOL, last, "to +15550001111, +15550004444, +15550005555")
    assert cuts.asked(gates.call_key(texts.TOOL, TEXT)) == (texts.TOOL, f"to +15550001111, {len(TEXT['text'])} characters, ", "to +15550001111")
    released = {"call": gates.call_key(texts.TOOL, texts.normal(MANY)), "released": 10.0}
    row = {"tool": texts.TOOL, "gate": "text", "decision": "sent", "t": 11.0}
    assert not cuts.told(released, [{**row, "detail": f"to +15550001111, {len(A['text'])} characters, GUID-0001"}])    # cut after its first text
    assert cuts.told(released, [{**row, "detail": last + "GUID-0001"}])
