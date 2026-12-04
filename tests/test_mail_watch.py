"""Checks `yerk mail-watch` (mailwatch.py), a watch on the owner's mail: a script job's line that reads the headers of new mail
with no model, prints nothing until an email answers one its room sent (or matches a --from or a --subject on its line), then
one line that says where the mail is and holds no word its sender wrote, and tells of each mail once. Before it a room that
emailed someone set a timed look at the inbox for a later hour, and an answer sat unread until then. The send's gate row is
the ledger of what a room sent: its text is pinned here, as the daemon writes it and the watch reads it. A stand-in mail server
holds made-up mail and records every command: nothing leaves the machine, and every address and name is a placeholder."""
from __future__ import annotations

import pytest
import test_emails as te
from yerk_ai import emails, words

PAT, LEE, OWNER = "pat@example.com", "lee@example.org", "owner@example.net"


@pytest.fixture(autouse=True)
def gmail(monkeypatch):
    monkeypatch.setattr(emails, "SMTP", te.Gmail)
    te.Gmail.log, te.Gmail.mode = [], "ok"


def sent_by_the_tool(tmp_path, to: list[str], mode: str = "ok"):
    """A send through the daemon's own email tool on the email tests' stand-in for Gmail: its answer, its gate row, the daemon."""
    y, room, ch, mail = te.setup(tmp_path)
    y.conf["gmail"]["user"], mail = OWNER, {**mail, "to": to}
    te.pre(y, mail)
    te.word(y, room)
    assert te.pre(y, mail) == {}
    te.Gmail.mode = mode
    return te.email(y, mail), y.ledger.rows(1, "gates")[0], y


def test_a_sends_gate_row_is_the_text_it_was_and_its_reader_takes_the_whole_id_from_it(tmp_path):
    r, row, _ = sent_by_the_tool(tmp_path, [PAT, f" {LEE}"])
    assert r["ok"] and r["id"].endswith("@example.net>")
    assert {k: row[k] for k in ("room", "gate", "decision", "tool", "rule")} == {
        "room": "example-room", "gate": "email", "decision": "sent", "tool": emails.TOOL, "rule": "email-out"}
    assert row["detail"] == f"to {PAT},  {LEE}, 45 characters, 1 file(s), {r['id']}"           # as the room typed them
    assert emails.receipt_read(row["detail"]) == ([PAT, LEE], r["id"])
    assert emails.receipt({"to": [PAT, LEE], "text": "Hello", "files": ["a", "b"]}, {"ok": True, "id": "<1.2@example.net>"}) == (
        "to pat@example.com, lee@example.org, 5 characters, 2 file(s), <1.2@example.net>")


def test_a_row_that_ends_in_an_errors_words_or_was_cut_before_its_id_has_no_id(tmp_path):
    r, row, _ = sent_by_the_tool(tmp_path, [PAT], mode="drop")
    assert row["decision"] == "maybe sent" and row["detail"] == f"to {PAT}, 45 characters, 1 file(s), {words.EMAIL_MAYBE}"[:300]
    assert emails.receipt_read(row["detail"]) is None
    c, ok = {"to": [PAT] * 15, "text": "x", "files": []}, {"ok": True, "id": "<1.2@example.net>"}
    assert len(emails.receipt(c, ok)) == 300 and emails.receipt_read(emails.receipt(c, ok)) == ([PAT] * 15, "<1.2@example.net>")
    cut = emails.receipt(c, {"ok": True, "id": "<1.23@example.net>"})                         # one character longer: cut
    assert cut == emails.receipt(c, ok)[:-17] + "<1.23@example.net" and emails.receipt_read(cut) is None
    for bad in ("<1.2 @example.net>", "<1.2example.net>", "1.2@example.net"):
        assert emails.receipt_read(f"to {PAT}, 1 characters, 0 file(s), {bad}") is None
