"""The owner's go said first. A room showed the owner a text for someone, the exact words in a code block; the owner answered that it may go; the call
that sent those very words was held all the same and asked for the word, so the owner said yes twice. Where the owner has just read the exact words and
who gets them and says "send it", the card adds nothing, and the call goes. Where either differs by one character the card is all that protects the
owner, so the code compares them and in every doubt the card stands: each such case is a test of its own here, one step of the plain road changed.
The daemon and the Discord adapter are the real ones; Discord's client, the Mac's bridge and Gmail are stand-ins, and nobody in here exists."""
from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import test_properties  # noqa: F401  (hypothesis's profile: the same examples on every run, none kept in the tree)
from test_discord import HOOK, OWNER, ROOM_CH, Client, Msg
from test_emails import Gmail, gmail  # noqa: F401  (gmail: the fake Gmail, an autouse fixture)
from test_gates import Rec, call, gated
from test_texts import asked, mac
from yerk_ai import config, emails, gates, mcp_server, offer, replay, texts, words
from yerk_ai.channels.discord import DONE, DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, write_private
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable
from yerk_ai.room import HARNESS, Inbound
from yerk_ai.texting import people
from yerk_ai.texting.people import People, Person

at = "@".join                                      # an address, put together here: the repository holds none
ROOM = "example-room"
DANA, CASEY, NOBODY = "+1 555 0001111", "+1 555 0002222", "+1 555 0003333"      # two in the owner's list, one in none
MAIL, OTHER = at(["dana", "example.org"]), at(["desk", "example.org"])
WORDS = "Running late, there by 7 🙂\nSave me a seat?"
LIST = f"""[owner]
name = "Alex"
[people.dana]
first = "Dana"
handles = ["{DANA}", "{MAIL}"]
[people.casey]
first = "Casey"
handles = ["{CASEY}"]
"""
TEXT = {"to": DANA, "text": WORDS}
EMAIL = {"to": [MAIL], "subject": "Statement, case 0001", "text": "Hello,\n\nMy statement is below.\n\nAlex"}


def offered(line: str = "To Dana:", text: str = WORDS, after: str = "") -> str:
    return f"Here is what I would send.\n\n{line}\n```\n{text}\n```{after}"


def email_offered(line: str = f"To {MAIL}:", subject: str = "Subject: Statement, case 0001", text: str = EMAIL["text"]) -> str:
    return f"An email, then.\n\n{line}\n{subject}\n```\n{text}\n```"


PLAIN = {"offer": offered(), "go": "send it", "ti": TEXT, "tool": texts.TOOL}
MAILED = {"offer": email_offered(), "go": "send it", "ti": EMAIL, "tool": emails.TOOL}


class Desk:
    """An owner's room on the real daemon and the real adapter: what the room posts, what is typed there and what its session calls, in the order a test
    makes them. A message is a turn of its own (`folds`: it joins the one that runs), and no model runs: the calls are the test's."""

    def __init__(self, tmp_path: Path, conf: dict | None = None, gate: dict | None = None, client: Client | None = None) -> None:
        self.at, self.client = tmp_path, client or Client()
        (tmp_path / "private" / "texting").mkdir(parents=True, exist_ok=True)
        write_private(tmp_path / "private" / "texting" / "people.toml", LIST)
        self.y = y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
        y.private = tmp_path / "private"
        if gate is not None:
            gated(y, gate)
        y.room_confs[ROOM] = {**y.room_confs[ROOM], **(conf or {})}
        y.conf["imessage"], self.log = mac(tmp_path)
        (pw := tmp_path / "gmail.password").write_text("App password: abcd efgh ijkl mnop\n")
        y.conf["gmail"] = {"user": at(["alex", "example.test"]), "password_file": str(pw), "name": "Alex"}
        self.room, self.ch = y.add_room(ROOM, Rec()), self.client.chans[ROOM_CH]
        self.room.submit = self.turn
        self.d = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=self.client, state=tmp_path)
        self.d.add_room(ROOM_CH, self.room, people=frozenset((conf or {}).get("people", ())))
        y.channels[ROOM] = self.d
        SessionTable(tmp_path / "sessions.json").bind(ROOM, "sid-g", "one")
        self.folds = False

    def turn(self, msg: Inbound) -> str:
        self.room.inflight = [*(self.room.inflight if self.folds else []), msg]
        self.room.busy = True
        self.y.ledger.inbound_set(msg.id, state="running", attempts=msg.attempt + 1)
        return "started"

    def posts(self, text: str) -> list[str]:
        """The room's reply as its turn ends."""
        ids = asyncio.run(self.d._finish(ROOM, text, [], DONE, key=f"turn{self.number()}"))      # a key of its own in the next daemon too
        self.room.busy, self.room.inflight = False, []
        return ids

    def number(self) -> int:
        """The next id: Discord numbers a room's posts and its messages from one count."""
        self.ch.n += 1
        return self.ch.n

    def says(self, text: str, author: int = OWNER, hook: int | None = None, files: tuple = (), made: float = 0.0, mid: int = 0) -> str:
        """`text` typed in the room and its turn begun; its id. `made`: how many seconds after now Discord's own time for it is."""
        m = Msg(self.ch, mid or self.number(), text, author=author, webhook_id=hook, attachments=files)
        m.created_at = datetime.fromtimestamp(time.time() + made, timezone.utc)
        asyncio.run(self.d.on_message(m))
        call(self.y, {"hook_event_name": "UserPromptSubmit", "prompt": self.room.inflight[-1].text})
        return str(m.id)

    def calls(self, ti: dict, tool: str = texts.TOOL, use: str = "tu-1", sid: str = "sid-g") -> dict | None:
        """The session's call: None where the gate held it, else what its tool answered."""
        out = call(self.y, {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "tool_use_id": use, "session_id": sid,
                            "cwd": str((self.at / "rooms" / ROOM / "work").resolve())})      # in the room's folder, whatever session makes it
        if out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny":
            return None
        return asyncio.run(self.y.tool_text(ROOM, ti.get("to", ""), ti.get("text", ""), ti.get("many")) if tool == texts.TOOL
                           else self.y.tool_email(ROOM, ti))

    def cards(self) -> list[str]:
        return [m.content for m in self.ch.sent if "say approve here" in (m.content or "")]

    def went(self) -> list[dict]:
        """What left the box: each text as the Mac's bridge was asked to send it, each email as Gmail was."""
        return [p for m, p in asked(self.log) if m == "send"] + [
            {"to": x[1]["To"], "subject": x[1]["Subject"], "text": x[1].get_content()} for x in Gmail.log if x[0] == "send"]

    def rows(self) -> list[tuple]:
        return [(r["rule"], r["word_id"], r["approved_by"], r["use"], r["released"] is not None) for r in
                self.y.ledger._select("SELECT * FROM approvals ORDER BY id", ())]

    def decisions(self) -> list[tuple[str, str]]:
        return [(r["gate"], r["decision"]) for r in reversed(self.y.ledger.rows(20, "gates"))]

    def older(self, minutes: float) -> None:
        """All that is in the room so far, that many minutes ago."""
        for table, cols in (("outbound", ("sent",)), ("deliveries", ("created", "sent")), ("inbound", ("received", "created")), ("approvals", ("held",))):
            for col in cols:
                self.y.ledger.db.execute(f"UPDATE {table} SET {col} = {col} - ?", (60 * minutes,))


def test_a_go_said_on_the_exact_words_and_who_gets_them_sends_them_with_no_card(tmp_path):
    """The owner's own case, whole."""
    desk = Desk(tmp_path)
    desk.says("tell Dana I will be late, and show me first")
    desk.posts(offered())
    go = desk.says("yes, send it to him")
    assert desk.calls(TEXT) == {"ok": True, "to": "+15550001111", "guid": "GUID-0001"}
    assert desk.went() == [{"to": "+15550001111", "text": WORDS, "service": "auto"}] and desk.cards() == []
    assert desk.rows() == [("text-out", go, "owner", "tu-1", True)]                # one row, made, approved and let through in one step
    row = desk.y.ledger._select("SELECT * FROM approvals", ())[0]
    assert row["held"] == row["approved"] == row["released"] and row["call"] == gates.call_key(texts.TOOL, texts.normal(TEXT))
    assert desk.decisions() == [("approval", "said-first"), ("text", "sent")]
    gate = desk.y.ledger.rows(2, "gates")[1]
    assert gate["rule"] == "text-out" and gate["detail"].endswith("; owner's go, said before any card") and gate["tool_use_id"] == "tu-1"


GOES = {
    "her": ("To Dana:", "send it to her"), "them that": ("To Dana:", "ok, text them that"), "plain": ("To Dana:", "Send it 👍"),
    "their name": ("To Dana:", "OK send it to Dana!"), "their name, no line": ("What do you think?", "yes send it to dana please"),
    "a bold line": ("**To Dana:**", "go ahead"), "a line of plain words": ("Here's the text to Dana:", "yep, send it off"),
    "the number": (f"To {DANA}:", "send it"), "the number, no country code": (f"To ({555}) 000-1111:", "send it"),
    "both": (f"To Dana ({DANA}):", "send that"), "on the draft's own line": ("Text to Dana:", "do it"),
    "yea": ("To Dana:", "yea send it"), "mate": ("Text Dana this:", "ya send it mate"), "go do it": ("To Dana:", "ok go do it man"),
    "the approval word": ("To Dana:", "Approve"), "the word, a mark after it": ("To Dana:", "approve 👍")}


@pytest.mark.parametrize("line, go", GOES.values(), ids=GOES)
def test_who_gets_it_is_named_by_the_number_or_the_first_name_on_the_line_above_or_in_the_go(tmp_path, line, go):
    desk = Desk(tmp_path)
    desk.posts(offered(line))
    desk.says(go)
    assert (desk.calls(TEXT) or {}).get("ok") and desk.cards() == [] and len(desk.went()) == 1


NAMES = f"""[people.robin]
first = "Robin"
handles = ["{NOBODY}"]
[people.dee]
first = "Dee"
handles = ["{DANA}"]
"""


@pytest.mark.parametrize("line, to, names, goes", [("To Robin:", NOBODY, NAMES, True), ("To Dee:", DANA, NAMES, True), ("To Dana:", DANA, NAMES, True),
                                                   ("To Dana, Dee:", DANA, NAMES, True), ("To Robin:", DANA, NAMES, False), ("To Dee:", NOBODY, NAMES, False),
                                                   ("To Robin:", NOBODY, "", False), ("To Robin:", NOBODY, NAMES.replace("Dee", "Robin"), False),
                                                   ("To Robin:", NOBODY, NAMES + "[", False), ("To Dana:", DANA, NAMES + "[", False)],
                         ids=["in the names alone", "one person's other name", "their first one", "both of them", "another's number", "that name, another's number",
                              "in no list", "two by one name", "names that do not read", "nor then the other list"])
def test_a_name_in_the_owners_names_is_known_and_texting_never_answers_who_is_only_there(tmp_path, line, to, names, goes):
    desk = Desk(tmp_path)
    if names:
        write_private(tmp_path / "private" / "texting" / "names.toml", names)
    desk.posts(offered(line))
    desk.says("send it")
    assert (desk.calls({"to": to, "text": WORDS}) is not None) is goes
    assert set(people.load(tmp_path / "private" / "texting" / "people.toml", False).people) == {"dana", "casey"}


def test_the_owners_own_fillers_say_nothing_in_a_go_where_the_settings_name_them(tmp_path):
    for i, (gate, goes) in enumerate((({}, False), ({"go_fillers": ["Pal", "chum"]}, True))):
        desk = Desk(tmp_path / str(i), gate=gate)
        desk.posts(offered())
        desk.says("ok pal just send it chum")
        assert (desk.calls(TEXT) is not None) is goes
    s = gates.settings({"go_fillers": ["pal"]})
    assert gates.go("don't send it pal", s) is None and gates.go("send it to pal", s) is None and gates.go("send pal that but later", s) is None


@pytest.mark.parametrize("offer_, text, goes", [("To Dana:\n`On my way`", "On my way", True), ("To Dana:\n\n`ok 👍`\n\nThat is all of it.", "ok 👍", True),
                                                ("Text Dana this:\n`Running late, there by 7`", "Running late, there by 7", True),
                                                ("Text Dana `On my way` now.", "On my way", False), ("To Dana:\n`One`\n`Two`", "One", False)],
                         ids=["short, alone on its line", "a blank line round it", "a long one", "short, in a sentence", "two of them"])
def test_one_tap_words_inline_are_a_draft_and_a_short_one_where_it_stands_alone_on_its_line(tmp_path, offer_, text, goes):
    desk = Desk(tmp_path)
    desk.posts(offer_)
    desk.says("send it")
    assert (desk.calls({"to": DANA, "text": text}) is not None) is goes


@pytest.mark.parametrize("step, told", [({"offer": offered("Tell her now:")}, True), ({"offer": offered("What do you think?"), "go": "ok send it to her"}, True),
                                        ({**MAILED, "offer": "One for her.\n\nSubject: Statement, case 0001\n```\n" + EMAIL["text"] + "\n```"}, True),
                                        ({"offer": offered("Tell her now:"), "ti": {**TEXT, "text": WORDS + "!"}}, False), ({"offer": offered("To Casey:")}, False),
                                        ({"offer": offered("Tell her now:"), "go": "send it later"}, False), ({"offer": offered("Tell her now:"), "go": "send it to casey"}, False),
                                        ({"offer": offered("To Robin:"), "ti": {**TEXT, "to": NOBODY}}, False)],
                         ids=["nobody named", "her", "an email", "other words", "another named", "no go", "another in the go", "in no list"])
def test_held_for_want_of_a_name_alone_the_room_is_told_to_say_it_next_time(tmp_path, step, told):
    s = {**PLAIN, **step}
    desk = Desk(tmp_path)
    desk.posts(s["offer"])
    desk.says(s["go"])
    out = call(desk.y, {"hook_event_name": "PreToolUse", "tool_name": s["tool"], "tool_input": s["ti"]})["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and (words.WHO_UNSAID.format(name="Dana") in out["permissionDecisionReason"]) is told
    assert desk.went() == [] and "did not say who" not in "".join(desk.cards())


def test_a_person_in_no_list_is_named_by_the_number_and_by_the_word_beside_it_alone(tmp_path):
    desk = Desk(tmp_path)
    for go, goes in (("send it", True), ("send it to robin", True), ("send it to casey", False), ("send it to sam", False)):
        desk.posts(offered(f"To Robin ({NOBODY}):"))
        desk.says(go)
        assert (desk.calls({"to": NOBODY, "text": WORDS}) is not None) is goes, go


@pytest.mark.parametrize("line, subject", [(f"To {MAIL}:", "Subject: Statement, case 0001"), (f"To Dana <{MAIL}>:", "Subject: Statement, case 0001"),
                                           ("To Dana:", "**Subject:** Statement, case 0001"),
                                           ("Subject: Statement, case 0001", "To Dana:"), (f"To: {MAIL.upper()}", "Statement, case 0001")],
                         ids=["the address", "both", "the name", "the subject first", "the address in capitals"])
def test_an_email_goes_the_same_way_with_its_subject_on_a_line_of_its_own(tmp_path, line, subject):
    desk = Desk(tmp_path)
    desk.posts(email_offered(line, subject))
    go = desk.says("send the email")
    assert desk.calls(EMAIL, emails.TOOL)["ok"] and desk.cards() == [] and desk.rows() == [("email-out", go, "owner", "tu-1", True)]
    assert [(m["to"], m["subject"], m["text"].strip()) for m in desk.went()] == [(MAIL, EMAIL["subject"], EMAIL["text"])]


def test_a_reply_of_several_posts_is_one_offer_and_a_draft_cut_in_two_is_none(tmp_path):
    desk = Desk(tmp_path)
    assert len(desk.posts(f"{'A word on the rest first. ' * 90}\n\n{offered()}")) == 2
    desk.says("send it")
    assert desk.calls(TEXT)["ok"] and desk.cards() == []
    long = {"to": DANA, "text": "\n".join(f"line {i} of a long one" for i in range(120))}
    assert len(desk.posts(offered(text=long["text"]))) == 2
    desk.says("send it")
    assert desk.calls(long) is None


def between(how: str):
    """Something in the room after the offer and before the go."""
    def step(desk: Desk) -> None:
        if how == "a job's post":
            asyncio.run(desk.d.send_text(ROOM, "the morning's numbers"))
        elif how == "a card":
            asyncio.run(desk.d._open(ROOM, "🟠 working", "turn"))
        elif how == "a card that crossed it":               # there first by Discord's count, its answer back after the message was
            asyncio.run(desk.d._open(ROOM, "🟠 working", "turn"))
            desk.y.ledger.db.execute("UPDATE outbound SET sent = sent + 60 WHERE kind = 'progress'")
        elif how == "a worker's card":
            asyncio.run(desk.d.worker_card(ROOM, "worker-1", "🟠 worker running"))
        elif how == "another reply":
            desk.posts("One more thing: it may rain.")
        elif how == "a notice":
            asyncio.run(desk.d.notify(ROOM, "⚪ a line of Yerk's own"))
        elif how == "a message of the owner's":
            desk.says("hm, let me think")
        elif how == "somebody else's message":             # another assistant's or a stranger's, whom the room does not answer
            asyncio.run(desk.d.on_message(Msg(desk.ch, desk.number(), "shall I send mine too?", author=77)))
        elif how == "a worker's report":
            desk.y.ledger.inbound_add("worker-9", ROOM, "worker", HARNESS, 40)
        elif how == "the offer edited":
            desk.y.ledger.outbound(room=ROOM, channel=str(ROOM_CH), kind="unsend-edit", message_id=str(desk.ch.sent[-1].id), chars=4, body="else")
        elif how == "the offer taken back":
            desk.y.ledger.outbound(room=ROOM, channel=str(ROOM_CH), kind="unsend", message_id=str(desk.ch.sent[-1].id), chars=0)
        elif how == "31 minutes":
            desk.older(31)
        elif how == "an email held":
            assert desk.calls(EMAIL, emails.TOOL, use="tu-0") is None
        elif how == "a public post held":
            desk.y.ledger.hold_add(ROOM, "public-post", "a public post", 0, "git push", "/w")
    return step


def his(how: str):
    """Something about the go itself, or after it."""
    def step(desk: Desk) -> None:
        led, mid = desk.y.ledger, desk.room.inflight[-1].id if desk.room.inflight else ""
        if how == "edited":
            led.inbound_set(mid, note="edited before it ran")
        elif how == "deleted":
            led.inbound_set(mid, note="deleted by its sender after it ran (running)")
        elif how == "run before":
            led.inbound_set(mid, attempts=2)
        elif how == "followed in the turn":
            desk.folds = True
            desk.says("wait, one second")
        elif how == "followed by one no row keeps":
            desk.room.inflight.append(Inbound("x-1", "owner", "wait, one second"))
        elif how == "with a file, its words bare":
            desk.room.inflight[-1].files = [{"name": "a.txt", "ok": True}]
        elif how == "followed, not read yet":
            led.inbound_add("9001", ROOM, str(ROOM_CH), "owner", 4, created=time.time())
        elif how == "a job's turn":
            desk.room.inflight = [Inbound("note-3", HARNESS, "the 9 o'clock note")]
        elif how == "its turn over":
            desk.room.busy = False
        elif how == "a page's":
            led.inbound_add("page-1", ROOM, "page", "owner", 7, created=time.time())
            desk.room.inflight = [Inbound("page-1", "owner", "send it")]
        elif how == "no list that reads":
            (desk.at / "private" / "texting" / "people.toml").chmod(0o644)
        elif how == "two with one name":
            write_private(desk.at / "private" / "texting" / "people.toml", LIST + f'[people.d2]\nfirst = "Dana"\nhandles = ["{NOBODY}"]\n')
    return step


CARD = {
    # the words
    "a letter": {"ti": {**TEXT, "text": WORDS.replace("late", "lete")}}, "a comma": {"ti": {**TEXT, "text": WORDS.replace(",", "")}},
    "a capital": {"ti": {**TEXT, "text": WORDS.replace("Save", "save")}}, "an emoji": {"ti": {**TEXT, "text": WORDS.replace("🙂", "🙃")}},
    "a line more": {"ti": {**TEXT, "text": WORDS + "\nAnd bring cash"}}, "two spaces for one": {"ti": {**TEXT, "text": WORDS.replace("by 7", "by  7")}},
    "a character no screen shows": {"ti": {**TEXT, "text": WORDS.replace("late", "la\u200bte")}},
    "a first line Discord hides": {"offer": offered().replace("```\nRunning", "```Hey\nRunning"), "ti": {**TEXT, "text": "Hey\n" + WORDS}},
    "a first line Discord shows": {"offer": offered().replace("```\nRunning", "```\u212a\nRunning")},
    # who gets them
    "another person's number": {"ti": {**TEXT, "to": CASEY}}, "the line names another": {"offer": offered("To Casey:")},
    "two names": {"offer": offered("To Dana and Casey:")}, "two names, one in the go": {"go": "send it to casey"},
    "another's name beside the number": {"offer": offered(f"To Casey ({DANA}):")},
    "another's number beside the name": {"offer": offered(f"To Dana ({CASEY}):")},
    "a name the list has not, beside a number it has": {"offer": offered(f"To Robin ({DANA}):")},
    "that name in the go too": {"offer": offered(f"To Robin ({DANA}):"), "go": "send it to robin"},
    "two numbers": {"offer": offered(f"To {DANA}, {CASEY}:")}, "him, and no name above": {"offer": offered("What do you think?"), "go": "send it to him"},
    "nobody at all": {"offer": offered("What do you think?")}, "a number in no list, by name": {"offer": offered("To Robin:"), "ti": {**TEXT, "to": NOBODY}},
    "her mother": {"offer": offered("To Dana's mother:")}, "dana's, in the go": {"offer": offered("Here:"), "go": "send it to dana's"},
    "a word the code does not know": {"offer": offered("To Robin, about Dana:")}, "a no on the line": {"offer": offered("Not to Dana:")},
    "a no beside the number": {"offer": offered(f"Not to {NOBODY}:"), "ti": {**TEXT, "to": NOBODY}},
    "a question of who": {"offer": offered("To Dana?")},
    "another country's number": {"offer": offered("To +44 555 0001111:")}, "the name two lines up": {"offer": offered("To Dana:\nIt is short.")},
    "two with one name": {"after": his("two with one name")}, "no list that reads": {"offer": offered(f"To {DANA}:"), "after": his("no list that reads")},
    "a group chat": {"offer": offered(f"To {DANA}, {CASEY}:"), "ti": {**TEXT, "to": f"{DANA}, {CASEY}"}},
    "me": {"go": "send it to me"},
    # the offer
    "two drafts": {"offer": offered(after="\n\nOr shorter:\n```\nLate, 7.\n```")},
    "a draft and a long span": {"offer": offered(after="\nor `Late, there by 7`")},
    "a draft behind a spoiler": {"offer": "To Dana:\n||" + offered().partition("To Dana:\n")[2] + "||", "go": "send it to dana"},
    "a draft in plain text": {"offer": f"To Dana:\n{WORDS}"}, "a backtick that closes nothing": {"offer": offered(after="\nor ` so")},
    "a fence that closes nothing": {"offer": offered().removesuffix("```")},
    "a backtick written out": {"offer": "To Dana:\n\\`Running late, there by 7`", "go": "send it to dana", "ti": {**TEXT, "text": "Running late, there by 7"}},
    "31 minutes old": {"between": between("31 minutes")},
    **{k: {"between": between(k)} for k in ("a job's post", "a card", "a card that crossed it", "a worker's card", "another reply", "a notice",
                                            "a message of the owner's", "somebody else's message",
                                            "a worker's report", "the offer edited", "the offer taken back", "an email held", "a public post held")},
    "typed before the offer was up": {"made": -5.0}, "typed before it by Discord's own count": {"early": True},
    # the go
    "no go": {"go": "send it later"}, "a go with a remark": {"go": "send it but fix the time"}, "an email's go for a text": {"go": "send the email"},
    "a go with a file": {"files": True}, "a test sender's": {"author": 1, "hook": HOOK, "gate": {"approvers": ["owner", "test-webhook"]}},
    **{f"a go {k}": {"after": his(k)} for k in ("edited", "deleted", "run before", "followed in the turn", "followed by one no row keeps",
                                              "followed, not read yet", "its turn over", "with a file, its words bare")},
    "a job's turn": {"after": his("a job's turn")}, "a page's": {"after": his("a page's")}, "another session's call": {"sid": "sid-other"},
    # the room, the rule and the call
    "a room with people": {"conf": {"people": [31]}}, "a sealed room": {"conf": {"sealed": True}}, "said_first off": {"gate": {"said_first": []}},
    "the rule not named": {"gate": {"said_first": ["email-out"]}},
    "a list of texts": {"ti": {"many": [{"to": DANA, "text": WORDS, "name": "Dana"}]}},
    # an email
    "an email with a file": {**MAILED, "attach": True}, "an email with another subject": {**MAILED, "ti": {**EMAIL, "subject": "Statement, case 0002"}},
    "an email with no subject shown": {**MAILED, "offer": email_offered(subject="")},
    "an email with one more address": {**MAILED, "ti": {**EMAIL, "to": [MAIL, OTHER]}},
    "an email to another address": {**MAILED, "ti": {**EMAIL, "to": [OTHER]}},
    "an email with other words": {**MAILED, "ti": {**EMAIL, "text": EMAIL["text"] + "."}},
    "an email whose subject names who": {**MAILED, "offer": email_offered(f"To {OTHER}:", "To Dana"), "ti": {**EMAIL, "subject": "To Dana"}},
    "an email whose subject hides a mark": {**MAILED, "offer": email_offered(subject="Subject: Case *1* now"), "ti": {**EMAIL, "subject": "Case *1* now"}},
    "a text's go for an email": {**MAILED, "go": "text her that"}}


def ask(tmp_path: Path, **step) -> tuple[Desk, dict | None]:
    """The plain road with the steps given changed: the offer, what comes between, the go, what comes after it, the call."""
    s = {**PLAIN, **step}
    desk, ti = Desk(tmp_path, s.get("conf"), s.get("gate")), dict(s["ti"])
    if s.get("attach"):
        (box := tmp_path / "rooms" / ROOM / "work").mkdir(parents=True, exist_ok=True)
        (slip := box / "slip.txt").write_text("a slip")
        ti["files"] = [str(slip)]
    early = desk.number() if s.get("early") else 0
    desk.posts(s["offer"])
    s.get("between", lambda d: None)(desk)
    files = (NS(filename="a.txt", size=1, content_type="text/plain", save=lambda into: asyncio.sleep(0, into.write(b"x"))),) if s.get("files") else ()
    desk.says(s["go"], s.get("author", OWNER), s.get("hook"), files, s.get("made", 0.0), early)
    s.get("after", lambda d: None)(desk)
    return desk, desk.calls(ti, s["tool"], sid=s.get("sid", "sid-g"))


@pytest.mark.parametrize("road", [PLAIN, MAILED], ids=["a text", "an email"])
def test_the_road_every_card_below_changes_one_step_of_goes_with_none(tmp_path, road):
    desk, out = ask(tmp_path, **road)
    assert out and out["ok"] and desk.cards() == [] and len(desk.went()) == 1


@pytest.mark.parametrize("step", CARD.values(), ids=CARD)
def test_in_any_doubt_the_card_stands_and_nothing_leaves(tmp_path, step):
    desk, out = ask(tmp_path, **step)
    assert out is None and desk.went() == [] and "said-first" not in [d for _, d in desk.decisions()]
    assert desk.y.ledger._select("SELECT * FROM approvals WHERE released IS NOT NULL", ()) == []
    if step.get("sid") is None and step.get("conf") is None:
        assert len(desk.cards()) >= 1                      # shown as ever, with the word that releases it


def test_one_go_lets_one_call_through_and_the_second_is_shown_on_a_card(tmp_path):
    desk, out = ask(tmp_path)
    assert out["ok"] and desk.calls(TEXT, use="tu-2") is None and len(desk.cards()) == 1 and len(desk.went()) == 1
    assert desk.decisions() == [("approval", "said-first"), ("text", "sent"), ("approval", "hold")]


def test_of_two_calls_at_one_moment_one_takes_the_go(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    desk.posts(offered())
    desk.says("send it")
    both, real = threading.Barrier(2, timeout=30), desk.y.ledger.said_first

    def together(*a):                                      # each has found the go standing before either writes its row
        both.wait()
        return real(*a)
    monkeypatch.setattr(desk.y.ledger, "said_first", together)
    calls = [{"session_id": "sid-g", "hook_event_name": "PreToolUse", "tool_name": texts.TOOL, "tool_input": TEXT, "tool_use_id": f"tu-{i}"} for i in (1, 2)]

    async def go():
        out = await asyncio.gather(*(desk.y.hook(c) for c in calls))
        await asyncio.gather(*list(desk.y.later))
        return out
    assert sorted(bool(x) for x in asyncio.run(go())) == [False, True]             # one let through, one held
    assert [r[4] for r in desk.rows()] == [True, False] and len(desk.cards()) == 1


def test_a_go_that_let_a_call_through_lets_none_through_in_the_next_daemon(tmp_path):
    desk, out = ask(tmp_path)
    call(desk.y, {"hook_event_name": "PostToolUse", "tool_name": texts.TOOL, "tool_use_id": "tu-1"})      # it came back: no restart cut it
    [msg] = desk.room.inflight
    again = Desk(tmp_path, client=desk.client)                                     # nothing in memory, the same ledger
    again.room.busy, again.room.inflight = True, [Inbound(msg.id, "owner", "send it", received=msg.received)]
    assert out["ok"] and again.calls(TEXT, use="tu-2") is None and len(again.cards()) == 1 and len(again.went()) == 1


def test_a_call_a_restart_cut_after_it_was_let_through_is_shown_again_since_it_may_have_gone(tmp_path):
    desk, out = ask(tmp_path)                                                      # let through, and its end never came back
    again = Desk(tmp_path, client=desk.client)
    again.posts(offered())
    again.says("send it")
    assert out["ok"] and again.calls(TEXT, use="tu-2") is None and len(again.went()) == 1
    assert again.cards()[-1].startswith(f"{words.WORKING} {words.HELD_AGAIN.split('{')[0]}")


def test_a_running_workers_card_that_is_edited_is_no_post_and_keeps_no_go_from_its_offer(tmp_path):
    desk = Desk(tmp_path)
    asyncio.run(desk.d.worker_card(ROOM, "worker-1", "🟠 worker running, 1 of 3"))
    desk.posts(offered())
    desk.d.edited.clear()                                                          # its last edit is long ago
    asyncio.run(desk.d.worker_card(ROOM, "worker-1", "🟠 worker running, 2 of 3"))
    assert desk.y.ledger.rows(1, "outbound")[0]["kind"] == "progress-edit"
    desk.says("send it")
    assert desk.calls(TEXT)["ok"] and desk.cards() == []


def test_after_the_card_a_plain_go_sends_the_held_text_as_it_does_an_email(tmp_path):
    desk = Desk(tmp_path)
    desk.says("text Dana that I am late")
    out = call(desk.y, {"hook_event_name": "PreToolUse", "tool_name": texts.TOOL, "tool_input": TEXT})["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and 'a plain go-ahead: "send it", "go"' in out["permissionDecisionReason"]   # named now, as for an email
    assert desk.cards() == [f"{words.WORKING} held: a text in your name\nsay approve here to let it run once\n```\nto: +15550001111\n{WORDS}\n```"]
    desk.says("send it to him")
    assert desk.calls(TEXT)["ok"] and len(desk.cards()) == 1 and desk.decisions()[1:3] == [("approval", "approved"), ("approval", "release")]


@pytest.mark.parametrize("ti, tool, go, goes", [
    (TEXT, texts.TOOL, "send it to dana", True), (TEXT, texts.TOOL, "send it to casey", False), (TEXT, texts.TOOL, "text her that", True),
    (TEXT, texts.TOOL, "send the email", False), (TEXT, texts.TOOL, "send it to robin", False), (EMAIL, emails.TOOL, "send it to dana", True),
    (EMAIL, emails.TOOL, "text her that", False), (EMAIL, emails.TOOL, "email her that", True),
    ({"many": [{"to": DANA, "text": "one", "name": "Dana"}, {"to": CASEY, "text": "two", "name": "Casey"}]}, texts.TOOL, "send it to them", True),
    ({"many": [{"to": DANA, "text": "one", "name": "Dana"}, {"to": CASEY, "text": "two", "name": "Casey"}]}, texts.TOOL, "send it to him", False)])
def test_after_the_card_a_go_that_names_a_person_or_a_kind_is_for_that_one_alone(tmp_path, ti, tool, go, goes):
    desk = Desk(tmp_path)
    assert desk.calls(ti, tool) is None
    desk.says(go)
    assert (desk.calls(ti, tool) is not None) is goes


def test_a_go_with_a_name_is_none_for_a_held_action_that_goes_to_nobody():
    who = People("Alex", {"dana": Person("dana", "Dana", ("+15550001111",))})
    assert offer.on_card(gates.go("send it"), "git push", who) and not offer.on_card(gates.go("send it to him"), "git push", who)


WHOM = {"send it to him": ("", "him"), "send it to her": ("", "her"), "Send that to them!": ("", "them"), "send him that": ("", "him"),
        "text her that": ("text", "her"), "ok send it to Dana": ("", "dana"), "yes, email them this please": ("email", "them"),
        "send it over to dana now": ("", "dana"), "send it to dana’s": ("", "dana's"), "send it": ("", ""), "go": ("", ""), "send the email": ("email", "")}
NEVER = ("did you send it?", "did you send it", "did it send?", "send it?", "send it to him?", "don't send it", "dont send it", "don’t send it to him",
         "do not send it to her", "send it later", "send it when he's up", "send it when hes up", "dont send'em yet", "send it to him tomorrow",
         "send it to me first", "send it to me", "I'd send it", "i would send it", "send it 🤔", "send it to dana and casey", "send it to dana & casey",
         "send it to dana, casey", "send it to dana but fix the time", "send it to dana if she asks", "send it to dana?", "not to dana", "send it not",
         "no", "no send it", "never send it to him", "send not that", "send nothing", "send it to nobody", "send it to everyone", "send it to both",
         "send it to someone else", "send them both", "send him the other one", "send him that and the photo", "send him that later", "send it at 7",
         "send it tonight", "send it in an hour", "send it after lunch", "wait", "wait, send it", "hold on", "hold off on sending it", "maybe send it",
         "should we send it", "you can send it when it's fixed", "almost, send it with a comma", "send it without the emoji", "shorter, then send it",
         "send it from my other number", "send it as an email", "text her", "text her tomorrow", "email it instead", "call him", "looks good",
         "ok", "yes", "yes?", "sure, but who is it to", "who is that to?", "send it to him 👎", "send it to him :(", "send it to dana -",
         "send it to dana's", "send it to dana s", "send it to casey", "approve but at 8", "approve it later", "yea but not yet", "man i would not send it",
         "dude did you send it", "yea send it when i say", "dude wait", "go away", "go to bed", "yea no", "ya or not", "you send it", "u send it?", "just text", "sent it", "sending it", "sends it", "resend it", "unsend it", "send it\nno",
         "send it. actually no", "send it to him not her", "send it to hime", "'send it'", "\"send it\"", "send 'em that", "approve?", "/send it")


def test_a_go_says_whom_it_is_for_as_the_whole_message_and_nothing_else_is_one():
    assert {p: tuple(gates.go(p) or ()) for p in WHOM} == WHOM
    # goes for somebody else, or for nobody by that name: what they name is held against the call's own person (offer.meant), which says no
    assert {p for p in NEVER if gates.go(p)} == {"send it to dana's", "send it to casey", "send it to hime", "send 'em that"}
    s = gates.settings({})
    assert s.said_first == s.go_ahead == s.late_word == ("text-out", "email-out") == gates.Settings().said_first
    assert gates.settings({"said_first": [], "go_ahead": ["email-out"]}).go_ahead == ("email-out",) and gates.settings({"said_first": []}).said_first == ()
    assert set(s.said_first) <= set(gates.EXTERNAL) and "[] turns it off" in config.YERKD_WORDS["gates"]["said_first"]


class Rows:
    """The same road by the rows the adapter writes and the gate alone, for the tests that walk it many times: what is posted, said and called, in order,
    beside what the owner has in front of them, so each call let through is held against that."""

    def __init__(self, tmp_path: Path) -> None:
        self.desk = Desk(tmp_path)
        self.y, self.room, self.n = self.desk.y, self.desk.room, 1000
        self.seen: list[tuple] = []                        # what is in the room, oldest first: ("shown", to, words), ("said", go or not), ("else",)
        self.used = False

    def post(self, text: str, kind: str = "reply", shown: tuple = ("else",)) -> None:
        self.n += 1
        led, key = self.y.ledger, f"k{self.n}"
        led.delivery_plan(f"{key}:0", ROOM, kind, text)
        led.delivery_set(f"{key}:0", state="sent", message_id=str(self.n), sent=time.time())
        led.outbound(room=ROOM, channel=str(ROOM_CH), kind=kind, message_id=str(self.n), chars=len(text))
        self.seen.append(shown)

    def say(self, text: str, go: bool) -> None:
        self.n += 1
        self.y.ledger.inbound_add(str(self.n), ROOM, str(ROOM_CH), "owner", len(text), created=time.time())
        self.room.busy, self.room.inflight = True, [Inbound(str(self.n), "owner", text)]
        self.seen.append(("said", go))
        self.used = False

    def lets(self, to: str, text: str) -> bool:
        """The gate on this call: whether it let it through on a go said first. One it held is closed as answered, so none waits."""
        out, *_, hold, _ = self.y.pre_tool(ROOM, self.room, "sid-g", {"tool_name": texts.TOOL, "tool_input": {"to": to, "text": text}})
        if hold:
            self.y.ledger.hold_withheld(hold)
        return out == {}


def test_no_message_people_write_that_is_no_go_ever_skips_a_card(tmp_path):
    rows, went = Rows(tmp_path), []
    for said in NEVER:
        rows.post(offered())
        rows.say(said, False)
        went += [said] * rows.lets(DANA, WORDS)
    rows.post(offered())
    rows.say("send it", True)
    assert len(NEVER) >= 60 and went == [] and rows.lets(DANA, WORDS)              # and the road was open all along


SHOWN = ("Late, there by 7", "Late, there by 8", "late, there by 7")
WHO = {"Dana": DANA, "Casey": CASEY}
OFFER = st.tuples(st.just("offer"), st.sampled_from(sorted(WHO)), st.sampled_from(SHOWN))
GO = st.tuples(st.just("go"), st.sampled_from(("send it", "send it to him", "send it to dana", "send it to casey")))
CALL = st.one_of(st.just(("call shown",)), st.just(("call shown",)), st.tuples(st.just("call"), st.sampled_from(sorted(WHO)), st.sampled_from(SHOWN)))
ELSE = st.one_of(OFFER, GO, CALL, st.sampled_from((("talk",), ("post",), ("job",), ("card",), ("edit",), ("his edit",), ("wait",))))
# the plain road, one with a step more anywhere on it, and that step alone
ROAD = st.one_of(st.tuples(OFFER, GO, CALL, CALL), st.tuples(OFFER, ELSE, GO, CALL), st.tuples(OFFER, GO, ELSE, CALL), st.tuples(ELSE))


def test_no_order_of_offers_goes_edits_and_calls_lets_words_through_that_were_not_the_last_shown(tmp_path):
    """Whatever the order, a call goes exactly when the last thing in the room is a go not used yet, right after an offer of its very words to its person."""
    rows, went, held = Rows(tmp_path), [], []

    @settings(max_examples=45)
    @given(st.lists(ROAD, min_size=1, max_size=4))
    def walk(roads):
        steps = [step for road in roads for step in road]
        rows.post("a new day")
        for how, *a in steps:
            if how == "offer":
                rows.post(offered(f"To {a[0]}:", a[1]), shown=("shown", a[0], a[1]))
            elif how == "go":
                rows.say(a[0], True)
                rows.seen[-1] = ("said", True, a[0].rpartition(" to ")[2].capitalize() if a[0].endswith(("dana", "casey")) else "")
            elif how == "talk":
                rows.say("not yet", False)
            elif how in ("post", "job", "card"):
                rows.post("something else", kind={"post": "reply", "job": "send", "card": "worker-card"}[how])
            elif how == "edit":                            # the offer, or whatever was posted last, edited
                rows.y.ledger.outbound(room=ROOM, channel=str(ROOM_CH), kind="unsend-edit", message_id=str(rows.n), chars=4, body="else")
                rows.seen.append(("else",))
            elif how == "his edit" and rows.room.inflight:
                rows.y.ledger.inbound_set(rows.room.inflight[-1].id, note="edited after it ran (running)")
                rows.used = True
            elif how == "wait":
                rows.desk.older(31)
                rows.used = True                           # whatever stood is too old to answer by the message there is
                rows.seen.append(("else",))
            elif how in ("call", "call shown"):
                last = next((x for x in reversed(rows.seen) if x[0] == "shown"), ("shown", "Dana", SHOWN[0]))
                name, text = a if how == "call" else last[1:]
                ok = len(rows.seen) > 1 and rows.seen[-1][:2] == ("said", True) and rows.seen[-2] == ("shown", name, text) and not rows.used and \
                    rows.seen[-1][2] in ("", name)
                assert rows.lets(WHO[name], text) is ok, (steps, rows.seen[-3:])
                rows.used = rows.used or ok
                (went if ok else held).append(text)
    walk()
    assert len(went) > 20 and len(held) > 100               # the walks did come by it


def test_the_tools_help_says_how_words_are_offered_and_a_replay_counts_the_new_word_as_a_call_that_ran(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room(ROOM, Rec())
    tools = {t.name: " ".join(str(t.description).split()) for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    assert ('In an owner\'s room offer the words first, one draft at a time: a line with only who gets them ("To Dana:", and the number where the '
            "owner's list lacks them), under it"
            ' the exact text alone in code, inline or a block. On a plain go ("send it") call this at once with just that and it goes; anything '
            "changed since, show it again. Any other call is held for the owner to read first") in tools["text"]
    assert ('Offer one to one address with no file as the text tool says, "Subject:" and the subject on a line of its own above the code block. Any other is '
            "held for the owner to read first") in tools["email"]
    assert "said-first" in replay.GOES
