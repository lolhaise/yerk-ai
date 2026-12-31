"""When a step on a browser's page fails, the later steps of the same message that act on that page do not run. A room fills in a form with several
browser calls in one message, and Claude Code runs them one after another whatever became of the one before: a resume's upload fails and the same
message's click on the send runs all the same. The message is the batch, so the gate stops it at its first failure (Yerkd.page_step).
A call of any kind that ran into its time limit there stops every later one of its message on that browser: a page that does not answer holds each for as long.
Each case is a turn of the example room under the real daemon: its HTTP door, its stream reader, the hook commands its settings name, and the stand-in
for Claude Code (fake_claude.py's CALLS), which runs a message's calls in the order the real one does. The page itself is made up: a call says how it ends."""
import asyncio
import json
import logging
import re
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn

from test_gates import Rec, gated
from yerk_ai import gates, mcp_server, replay, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import Turn
from yerk_ai.ledger import Ledger
from yerk_ai.room import Inbound

FAKE, ROOM = Path(__file__).with_name("fake_claude.py"), "example-room"
B, H = "mcp__browser__browser_", "mcp__hands__browser"
LINE = ("not run: an earlier step of this message failed (%s), so the page is not what this step expects. Look at the page, then go on.")
NONE = ("not run: an earlier call of this message (%s) ran into its time limit, so the page does not answer and this one would wait as long. "
        "In your next message list the tabs or open a page, then go on.")
UPLOAD = {"an-upload": {"tool": f"^{B}file_upload$", "what": "a file handed to a site"}}      # an install's own rule: it waits for the word


def b(name, fails="", **more):
    """A call of the room's own browser; `fails`, what its run ends with."""
    return {"tool": B + name, "input": more.pop("input", {"element": "a control"}), "fails": fails, **more}


def h(action, fails=""):
    """A call of the owner's browser plug-in, one tool with an action."""
    return {"tool": H, "input": {"action": action, "tab": "ABCDEF"}, "fails": fails}


class Talk:
    """The example room under a daemon that answers its hooks over HTTP, and what became of the calls each message of a turn made."""

    def __init__(self, tmp_path, monkeypatch):
        for k, v in {"YERK_CLAUDE": FAKE, "FAKE_CLAUDE_HEARD": tmp_path / "heard", "FAKE_CLAUDE_CALLED": tmp_path / "called.jsonl"}.items():
            monkeypatch.setenv(k, str(v))
        monkeypatch.setattr("yerk_ai.daemon.Yerkd.first_pack", lambda self, room: "")
        self.tmp, self.turns = tmp_path, 0
        (tmp_path / "state").mkdir()
        self.y = Yerkd(EXAMPLE_PRIVATE, tmp_path / "state", only_account=Account("one", tmp_path / "cfg1"))
        self.ch = Rec()
        self.room = self.y.add_room(ROOM, self.ch)
        real = self.room._on_event

        def heard(turn, ev):                         # the room has read the event by now, as it has seconds before a real call starts
            real(turn, ev)
            if ev.get("type") == "assistant":
                with open(tmp_path / "heard", "a") as f:
                    f.writelines(f"{c['id']}\n" for c in ev["message"]["content"] if c["type"] == "tool_use")
        monkeypatch.setattr(self.room, "_on_event", heard)
        app = mcp_server.app(mcp_server.build(self.y, self.y.port, self.y.hook), self.y.check())
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.y.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        self.until(lambda: self.server.started)

    def until(self, there, most=20.0):
        end = time.monotonic() + most
        while not there():
            assert time.monotonic() < end, "it never came"
            time.sleep(0.01)

    def turn(self, *messages):
        """One turn whose messages make these calls: for each message, (what its call was, how it ended) of each call, "ran", its own failure or
        why it was not run."""
        self.turns += 1
        plan, called = self.tmp / f"plan{self.turns}.json", self.tmp / "called.jsonl"
        plan.write_text(json.dumps(messages))
        called.write_text("")
        self.room.submit(Inbound(f"m{self.turns}", "owner", f"CALLS:{plan}"))
        self.until(lambda: not self.room.busy)
        assert self.y.ledger.rows(1)[0]["outcome"] == "ok"
        came = iter([json.loads(x) for x in called.read_text().splitlines()])
        got = [[(c["tool"], next(came)) for c in m] for m in messages]
        assert all(tool == r["tool"] for m in got for tool, r in m) and next(came, None) is None
        return [["ran" if r["said"] == "done" else r["said"] for _, r in m] for m in got]

    def rows(self):
        """The gates rows, oldest first."""
        return self.y.ledger.rows(99, "gates")[::-1]

    def close(self):
        self.until(lambda: not self.room.busy)
        self.room.shutdown()
        self.server.should_exit = True
        self.thread.join(5)


@pytest.fixture
def talk(tmp_path, monkeypatch):
    t = Talk(tmp_path, monkeypatch)
    yield t
    t.close()


def test_t1_after_a_failed_click_the_acts_of_its_message_do_not_run_and_the_looks_do(talk):
    got = talk.turn([b("click", "### Error a control does not match any elements."), b("type"), b("wait_for", input={"time": 2}), b("snapshot", input={}), b("click")])
    no = LINE % "browser_click"
    assert got == [["### Error a control does not match any elements.", no, "ran", "ran", no]]
    rows = talk.rows()
    assert [(r["room"], r["gate"], r["decision"], r["rule"], r["tool"], r["detail"]) for r in rows] == [
        (ROOM, "step", "deny", "after-failed-step", B + "type", "browser_type, after browser_click failed"),
        (ROOM, "step", "deny", "after-failed-step", B + "click", "browser_click, after browser_click failed")]
    assert all(r["tool_use_id"] and r["turn"] and r["session_id"] for r in rows)
    assert talk.ch.notes == []                                                  # the model is told; the room is not


def test_t2_the_next_message_acts_again(talk):
    got = talk.turn([b("click", "no such control"), b("type")], [b("click"), b("type")])
    assert got == [["no such control", LINE % "browser_click"], ["ran", "ran"]]
    assert [r["tool"] for r in talk.rows()] == [B + "type"]


def test_t3_an_act_that_worked_stands_and_what_follows_the_failed_one_is_refused(talk):
    got = talk.turn([b("click"), b("press_key", "no page is open"), b("select_option")])
    assert got == [["ran", "no page is open", LINE % "browser_press_key"]]
    assert [r["tool"] for r in talk.rows()] == [B + "select_option"]


def test_t4_a_failure_on_one_server_stops_nothing_of_another(talk):
    got = talk.turn([h("click", "browser refused: no control has that label"), b("click"), {"tool": "Bash", "input": {"command": "ls", "description": "the folder"}},
                     {"tool": "mcp__yerk__send", "input": {"room": ROOM, "text": "a word"}}, h("type")])
    assert got == [["browser refused: no control has that label", "ran", "ran", "ran", LINE % "browser click"]]
    assert [(r["tool"], r["detail"]) for r in talk.rows()] == [(H, "browser type, after browser click failed")]


def test_t5_a_look_or_a_wait_that_failed_stops_nothing(talk):
    got = talk.turn([b("snapshot", "the page is gone"), b("wait_for", "timed out"), b("evaluate", "an error"), b("navigate", "no answer"), b("click")],
                    [b("click", "no such control"), b("snapshot", "the page is gone"), b("type")])
    assert got == [["the page is gone", "timed out", "an error", "no answer", "ran"], ["no such control", "the page is gone", LINE % "browser_click"]]
    assert [r["tool"] for r in talk.rows()] == [B + "type"]


def test_t6_a_call_a_gate_refused_stops_the_rest_and_no_card_is_posted_for_a_step_after_a_failure(talk):
    gated(talk.y, {"external": UPLOAD})
    held, late = talk.turn([b("file_upload", input={"paths": ["/data/a.pdf"]}), b("click"), b("file_upload", input={"paths": ["/data/b.pdf"]})],
                           [b("click", "no such control"), b("file_upload", input={"paths": ["/data/a.pdf"]}), b("press_key")])
    assert held[0].startswith("Held: a file handed to a site") and held[1:] == [LINE % "browser_file_upload"] * 2      # its message is marked by the hold
    assert late == ["no such control", LINE % "browser_click", LINE % "browser_click"]
    talk.until(lambda: talk.ch.notes)
    assert len(talk.ch.notes) == 1 and "/data/a.pdf" in talk.ch.notes[0]        # the first one's card, and none for the two that came after a failure
    assert len(talk.y.ledger.rows(9, "approvals")) == 1
    assert [(r["gate"], r["decision"], r["rule"]) for r in talk.rows()] == [("approval", "hold", "an-upload")] + [("step", "deny", "after-failed-step")] * 4


def test_t7_the_next_turn_starts_clean_and_a_call_of_no_known_message_runs_and_is_said_in_the_journal(talk, caplog):
    assert talk.turn([b("click", "no such control"), b("type")]) == [["no such control", LINE % "browser_click"]]
    with caplog.at_level(logging.INFO, logger="yerk.daemon"):
        assert talk.turn([b("type")]) == [["ran"]]                              # the stand-in's messages have the same ids in every turn
        assert "not known" not in caplog.text
        got = talk.turn([b("click", "no such control", unsaid=True), b("type", unsaid=True), b("snapshot", input={}, unsaid=True)])
    assert got == [["no such control", "ran", "ran"]]
    said = [r.getMessage() for r in caplog.records if "not known" in r.getMessage()]
    assert said == [f"room {ROOM}: {x}: the message it came in is not known, so a failed step before it does not stop it" for x in ("browser_click", "browser_type")]
    assert [r["tool"] for r in talk.rows()] == [B + "type"]                     # the first turn's alone


def test_a_hook_that_comes_before_the_room_has_read_its_calls_event_waits_for_it(talk, monkeypatch):
    """Claude Code writes a call's event and asks its hook as good as at once: of the acting calls on record the hook of one in three came within 10 ms.
    Here every hook is at the daemon before the room's thread takes the call's event in, and the step after the failed one is refused all the same."""
    monkeypatch.delenv("FAKE_CLAUDE_HEARD")
    monkeypatch.setattr("yerk_ai.daemon.NAMED_WAIT", 20.0)
    came, hooked, observe = set(), talk.y._hook, Turn.observe

    async def hook(event, name, payload, made=None):
        came.add(payload.get("tool_use_id"))
        return await hooked(event, name, payload, made)

    def after(turn, t, ev):
        for c in ev["message"]["content"] if ev.get("type") == "assistant" else ():
            talk.until(lambda: c["type"] != "tool_use" or c["id"] in came)
        observe(turn, t, ev)
    monkeypatch.setattr(talk.y, "_hook", hook)
    monkeypatch.setattr(Turn, "observe", after)
    assert talk.turn([b("click", "no such control"), b("type"), b("click")], [b("type")]) == [["no such control", *[LINE % "browser_click"] * 2], ["ran"]]
    assert talk.turn([b("evaluate", late("browser_evaluate")), b("snapshot", input={})]) == [[late("browser_evaluate"), NONE % "browser_evaluate"]]    # a look waits too


def test_a_call_whose_event_never_comes_runs_after_a_short_wait_and_is_said(talk, monkeypatch, caplog):
    monkeypatch.setattr("yerk_ai.daemon.NAMED_WAIT", 0.02)
    talk.room.rp = SimpleNamespace(turn=Turn(started=0.0))
    try:
        talk.room.rp.turn.messages["another"] = "msg_0"
        with caplog.at_level(logging.INFO, logger="yerk.daemon"):
            out = asyncio.run(talk.y._hook("PreToolUse", ROOM, {"tool_name": B + "click", "tool_input": {}, "tool_use_id": "gone"}))
    finally:
        talk.room.rp = None
    assert out == {} and [r.getMessage() for r in caplog.records if "not known" in r.getMessage()] == [
        f"room {ROOM}: browser_click: the message it came in is not known, so a failed step before it does not stop it"]


def test_t8_of_the_plug_ins_actions_click_type_set_upload_and_pay_act_and_the_others_do_not(talk):
    """The actions are its tool's own (hands-mcp, tools.mjs: the enum of `action`). A payment after a failed step is refused ahead of its own gate, so it
    asks nobody for a word."""
    acts, rest = ("click", "type", "set", "upload", "pay", "order"), ("open", "read", "fields", "close", "tabs", "shot", "keep", "video", "reels", "scroll", "hold", "release",
                                                             "download", "fetch")
    assert [gates.acting(H, {"action": a}) for a in acts] == [f"browser {a}" for a in acts]
    assert [a for a in (*rest, "", "Click", None) if gates.acting(H, {"action": a})] == [] and gates.acting(H, {}) == ""
    looks = ("read", "fields", "shot", "scroll")
    got = talk.turn(*([h(a, "browser refused: no"), h("click")] for a in acts[:4]), [*(h(a, "browser refused: no") for a in looks), h("click")],
                    [h("click", "browser refused: no"), *map(h, looks), h("set"), h("pay")])
    assert got == [*(["browser refused: no", LINE % f"browser {a}"] for a in acts[:4]), ["browser refused: no"] * 4 + ["ran"],
                   ["browser refused: no", "ran", "ran", "ran", "ran", LINE % "browser click", LINE % "browser click"]]


def late(name, server="browser"):
    """Claude Code's own words for a call that ran into its time limit (140 of them on record by 2026-12-31, all in this shape)."""
    return f'MCP server "{server}" tool "{name}" timed out after 120s'


def test_t9_after_a_call_that_ran_into_its_time_limit_no_call_of_its_message_runs_on_that_browser_and_the_next_message_does(talk):
    """A room sent five calls to a page that had stopped answering and each waited its whole 120 s, a script first, then a click, an upload and a script;
    in the next message the tab list. A look or a script that merely failed stops nothing (test_t5), nor does the limit of another server."""
    got = talk.turn([b("evaluate", late("browser_evaluate")), b("click"), b("tabs", input={"action": "list"}), b("snapshot", input={}), b("close", input={}), h("read"),
                     {"tool": "Bash", "input": {"command": "ls", "description": "the folder"}}],
                    [b("tabs", input={"action": "list"}), b("click"), b("snapshot", input={})])
    no = NONE % "browser_evaluate"
    assert got == [[late("browser_evaluate"), no, no, no, no, "ran", "ran"], ["ran", "ran", "ran"]]
    assert [(r["gate"], r["decision"], r["rule"], r["tool"], r["detail"]) for r in talk.rows()] == [
        ("step", "deny", "after-time-limit", B + x, f"browser_{x}, after browser_evaluate ran into its time limit") for x in ("click", "tabs", "snapshot", "close")]
    assert talk.ch.notes == []


def test_t10_a_click_that_ran_into_its_limit_stops_the_looks_too_and_a_limit_after_a_failed_step_stops_what_was_still_let_run(talk):
    got = talk.turn([b("click", late("browser_click")), b("snapshot", input={}), b("type")],
                    [b("click", "no such control"), b("snapshot", late("browser_snapshot"), input={}), b("type"), b("find", input={})],
                    [h("read", late("browser", "hands")), h("tabs"), h("click"), b("click")])
    assert got == [[late("browser_click"), *[NONE % "browser_click"] * 2],
                   ["no such control", late("browser_snapshot"), *[NONE % "browser_snapshot"] * 2],
                   [late("browser", "hands"), *[NONE % "browser read"] * 2, "ran"]]
    assert {r["rule"] for r in talk.rows()} == {"after-time-limit"}


def test_t11_only_claude_codes_own_words_for_a_limit_count_never_a_pages_or_a_tools(talk):
    near = ("TimeoutError: page.waitForSelector: Timeout 5000ms exceeded.", f"### Error\n{late('browser_evaluate')}", "timed out after 120s", 'MCP server "browser" is down')
    assert talk.turn(*([b("evaluate", x), b("snapshot", input={}), b("click")] for x in near)) == [[x, "ran", "ran"] for x in near]
    assert talk.rows() == []


def test_what_asks_a_page_is_every_call_of_a_browser_and_no_other():
    looks = ("snapshot", "find", "evaluate", "take_screenshot", "wait_for", "navigate", "navigate_back", "tabs", "close", "hover", "resize", "hand", "console_messages")
    assert [gates.paged(B + x, {}) for x in (*looks, "click")] == [f"browser_{x}" for x in (*looks, "click")]
    assert gates.paged(B + "mouse", {"action": "move"}) == "browser_mouse" and gates.paged(B + "mouse", {"action": "down"}) == "browser_mouse down"
    assert [gates.paged(H, {"action": a}) for a in ("read", "pay", "tabs")] == ["browser read", "browser pay", "browser tabs"]
    others = [("mcp__hands__desktop", {"action": "shot"}), (H, {}), (H, {"action": "Go\nnow"}), ("mcp__web-ladder__web_browser", {"action": "read"}), ("Bash", {}), ("browser_tabs", {})]
    assert [t for t, ti in others if gates.paged(t, ti)] == []
    assert {t for t in gates.ACTING if not gates.paged(t, {"action": "click"})} == set()             # what acts is always among them


def test_what_acts_on_the_rooms_own_browser_is_an_exact_list_of_whole_names():
    """Yerk's own pointer (browser_mouse) presses unless it only moves, a click where the call names no action; the names with the pointer's action
    in them are the Playwright server's own, which it has with its vision tools on."""
    acts = ("click", "type", "fill_form", "select_option", "press_key", "file_upload", "drag", "mouse_click_xy", "mouse_drag_xy", "mouse_down", "mouse_up")
    assert [gates.acting(B + a, {}) for a in acts] == [f"browser_{a}" for a in acts]
    rest = ("snapshot", "find", "evaluate", "take_screenshot", "wait_for", "navigate", "navigate_back", "tabs", "close", "hover", "resize", "hand", "console_messages",
            "network_requests", "mouse_move_xy", "mouse_wheel", "clicks", "typed", "")
    others = ("mcp__other__browser_click", "mcp__yerk__send", "Bash", "browser_click", f"x{B}click", f"{B}click ", "mcp__web-ladder__web_browser")
    assert [t for t in (*(B + r for r in rest), *others) if gates.acting(t, {"action": "click"})] == []
    actions = re.search(r'action: \{ type: "string", enum: (\["click".*?\])', (Path(gates.__file__).parents[1] / "plugins/web/lib/pwhand.mjs").read_text())
    assert {a: gates.acting(B + "mouse", {"action": a}) for a in json.loads(actions[1])} == {
        "click": "browser_mouse click", "move": "", "drag": "browser_mouse drag", "down": "browser_mouse down", "up": "browser_mouse up"}
    assert gates.acting(B + "mouse", {"x": 1, "y": 2}) == "browser_mouse" and gates.acting(B + "click", {"action": "x"}) == "browser_click"


def test_the_line_the_model_reads_is_one_line_at_its_widest():
    names = [gates.acting(t, {"action": a}) for t, does in gates.ACTING.items() for a in does or ("",)]
    assert (widest := max(names, key=len)) == "browser_mouse_click_xy"
    assert words.STEP_NOT_RUN.format(step=widest) == LINE % "browser_mouse_click_xy" and words.PAGE_SILENT.format(step=widest) == NONE % "browser_mouse_click_xy"


def test_a_replay_checks_itself_against_no_step_refused_for_the_one_before_it(tmp_path):
    """`yerk replay` asks about each call alone, so the live gate's refusal for another call's failure is no answer to it: the call is left out of the
    known answers, not counted as one the replay got wrong. A held call beside it is compared as ever."""
    led, now, calls = Ledger(tmp_path / "ledger.sqlite"), time.time(), {"t1": "", "t2": "after-failed-step", "t3": "an-upload"}
    for tid, rule in calls.items():
        if rule:
            led.gate(room=ROOM, session_id="s", turn="tk", gate="step" if tid == "t2" else "approval", decision="deny" if tid == "t2" else "hold",
                     tool=B + "file_upload", rule=rule, detail="", tool_use_id=tid)
    (tmp_path / "record.jsonl").write_text("".join(json.dumps({"who": "room", "room": ROOM, "t": replay.iso(now), "payload": {
        "tool_name": B + "file_upload", "tool_use_id": tid}}) + "\n" for tid in calls))
    held = {**replay.PASS, "gate": "approval", "decision": "hold", "rule": "an-upload"}
    for said, same in (({2: held}, 2), ({}, 1)):                                # the replay's own answers: the third held, or let go
        known = replay.known(tmp_path, tmp_path / "record.jsonl", replay.Asked(said, {}, {}), now - 60, now + 60)
        assert (known["calls"], known["same"], known["off"]) == (2, same, {} if same == 2 else {ROOM: 1})
