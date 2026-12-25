"""Checks a text into a group chat the owner already has (texts.py): the `text` tool's `to` names everyone in it but the
owner, comma-separated, the room is shown the group's people before the owner's word, and on that word the text goes once
into the one chat the Mac's bridge lists with exactly those people, by that chat's id, never to a new group and never to
a chat with one person more or less. The case behind it (need-2026-12-02-145): a room asked to post the owner's replies
into a group chat they have had a text tool that took one phone number or address, so a group could not be named and
the room texted one of its people alone. A fake bridge here stands in for the Mac: nothing leaves the machine, and every
number, address and chat is a placeholder."""
from __future__ import annotations

import asyncio
import json
import sys
from itertools import count
from pathlib import Path

from test_gates import Rec
from test_texts import asked, at, held, pre, setup, text, word
from yerk_ai import mcp_server, texts, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

# the Mac's bridge as imsg serves it: the status, the chats it lists (a file), then the send, answered by `mode`
FAKE = '''
import json, sys
mode, log, listed = sys.argv[1], sys.argv[2], sys.argv[3]
if mode == "gone":                      # ssh could not reach the Mac: it ends before a word
    sys.exit(255)
for line in sys.stdin:
    req = json.loads(line)
    with open(log, "a") as f:
        f.write(json.dumps(req) + "\\n")
    rid, m = req["id"], req["method"]
    if m == "status":
        out = {"result": {"ready": True}}
    elif m == "chats.list" and mode == "hush":
        continue
    elif m == "chats.list" and mode == "unlisted":
        out = {"error": {"code": -32002, "message": "database unavailable"}}
    elif m == "chats.list":
        with open(listed) as f:
            out = {"result": {"chats": json.load(f)}}
    elif mode == "maybe":
        out = {"error": {"code": -32001, "message": "may have completed", "data": {"retry_safe": False}}}
    elif mode == "refuse":
        out = {"error": {"code": -32602, "message": "chat not found"}}
    else:
        out = {"result": {"ok": True, "id": 41, "guid": "GUID-0002"}}
    print(json.dumps({"jsonrpc": "2.0", "id": rid, **out}), flush=True)
'''
A, B, C, D = "+15550001111", "+15550002222", "+15550003333", "+15550004444"
OWN = at(["owner", "example.test"])                # the owner's own account, as a chat's routing fields name it
WORDS = "Bring the blue umbrella, the forecast says rain.\nSee you both there."
CHATS = [                                          # chats.list, newest first as imsg lists them
    {"id": 3, "guid": f"iMessage;-;{A}", "is_group": False, "participants": [A], "last_message_at": "2001-01-05T00:00:00Z"},
    {"id": 6, "guid": "iMessage;+;chat6", "is_group": True, "participants": [A, B, C], "last_message_at": "2001-01-04T00:00:00Z"},
    {"id": 8, "guid": "iMessage;+;chat8", "is_group": True, "participants": [B, A], "account_login": f"E:{OWN}",
     "display_name": "", "last_message_at": "2001-01-03T00:00:00Z"},
    {"id": 7, "guid": "SMS;+;chat7", "is_group": True, "participants": [A, B], "account_login": f"E:{OWN}",
     "display_name": "Weekend", "last_message_at": "2001-01-01T00:00:00Z"},
]
GROUP = f"the group chat with {A}, {B}"
runs = count()


def bridge(tmp_path: Path, mode: str = "ok", chats: list | None = None, **extra: object) -> tuple[dict, Path]:
    """[imessage] for the fake bridge in `mode` listing `chats`, and the file its requests land in (one a call)."""
    (script := tmp_path / "group-bridge.py").write_text(FAKE)
    (listed := tmp_path / "chats.json").write_text(json.dumps(CHATS if chats is None else chats))
    log = tmp_path / f"group-{mode}-{next(runs)}.jsonl"
    return {"command": [sys.executable, "-I", str(script), mode, str(log), str(listed)], "send_timeout": 1, **extra}, log


def room(tmp_path: Path, mode: str = "ok") -> tuple[Yerkd, object, Rec, Path]:
    y, r, ch, _ = setup(tmp_path)                  # the example owner room with its session bound, as the text tests have it
    y.conf["imessage"], log = bridge(tmp_path, mode)
    return y, r, ch, log


def test_every_room_s_text_tool_names_a_group_chat_by_its_people_where_it_took_one_person(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    tool = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}["text"]
    assert list(tool.inputSchema["properties"]) == ["to", "text", "many"]        # a group is named in `to`: the same exact-call word
    assert "for a group chat" in str(tool.description) and "comma-separated" in str(tool.description)


def test_a_text_into_a_group_chat_is_held_with_its_people_and_goes_once_into_that_chat_on_the_word(tmp_path):
    """The wall: `to` naming two people was refused at the gate as no phone number or address, so the owner could not be
    asked at all. Now it is held, its first line the group's people as the send has them, and the word sends it once into
    the chat with exactly them: the newest of the two that have them, never the one with a third person, never the
    one-to-one chat."""
    y, r, ch, log = room(tmp_path)
    ti = {"to": f"{A}, {B}", "text": WORDS}
    assert held(pre(y, ti)) and ch.notes == [f"{words.WORKING} held: a text in your name\nsay approve here to let it run once\n"
                                             f"```\nto: {GROUP}\n{WORDS}\n```"]
    assert text(y, ti)["error"] == words.TEXT_NOT_RELEASED and asked(log) == []
    word(y, r)
    assert pre(y, ti) == {} and text(y, ti) == {"ok": True, "to": GROUP, "guid": "GUID-0002"}
    assert asked(log) == [("status", {}), ("chats.list", {"limit": texts.CHATS}), ("send", {"chat_id": 8, "text": WORDS})]
    assert text(y, ti)["error"] == words.TEXT_NOT_RELEASED and len(asked(log)) == 3      # once: never again on that word
    assert [(g["gate"], g["decision"]) for g in reversed(y.ledger.rows(4, "gates"))] == [
        ("approval", "hold"), ("approval", "approved"), ("approval", "release"), ("text", "sent")]
    assert y.ledger.rows(1, "gates")[0]["detail"].startswith(f"to {GROUP}, {len(WORDS)} characters, GUID-0002")


def test_the_chat_is_the_one_with_exactly_those_people_however_the_room_wrote_them_and_never_a_new_one():
    listed = {"chats": CHATS}
    for people in ([A, B], [B, A], ["1 555 0002222", "+1 (555) 0001111"], [A, B, OWN]):    # the owner's own never counted
        assert (texts.chat_for(listed, [texts.handle(p) for p in people]) or {}).get("id") == 8, people
    assert texts.chat_for(listed, [A, B, C])["id"] == 6                          # a third person is another chat
    assert texts.chat_for(listed, [A, D]) is None and texts.chat_for(listed, [A]) is None      # never a new group or a 1:1
    mail = {"chats": [{"id": 5, "is_group": True, "participants": [at(["kettle", "example.test"]), C],
                       "last_addressed_handle": "+15550009999"}]}
    assert texts.chat_for(mail, [C, at(["Kettle", "Example.Test"])])["id"] == 5             # an address in any case
    assert texts.chat_for(mail, [C, at(["kettle", "example.test"]), "+15550009999"])["id"] == 5    # the owner's number too
    odd = [{"id": "5", "is_group": True, "participants": [A, B]}, {"id": True, "is_group": True, "participants": [A, B]},
           {"id": 5, "is_group": "true", "participants": [A, B]}, {"id": 5, "participants": [A, B]},
           {"id": 5, "is_group": True, "participants": f"{A}, {B}"}, {"id": 5, "is_group": True, "participants": [A, None]},
           {"id": 5, "is_group": True, "participants": []}, "chat", None]
    assert texts.chat_for({"chats": odd}, [A, B]) is None and texts.chat_for(None, [A, B]) is None
    assert texts.chat_for({"chats": "none"}, [A, B]) is None


def test_a_group_named_by_a_name_or_by_one_person_twice_is_refused_before_the_owner_is_asked(tmp_path):
    y, r, ch, log = room(tmp_path)
    for to, why in [(f"{A}, Kettle Person", words.TEXT_NO_HANDLE.format(given="Kettle Person")),
                    (f"{A}, +1 555 0001111", words.TEXT_GROUP_TWO), (f"{A},", words.TEXT_GROUP_TWO), (",", words.TEXT_GROUP_TWO)]:
        out = pre(y, {"to": to, "text": WORDS})["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"] == words.TEXT_NOT_SENT.format(why=why), to
    assert pre(y, {"to": f"{A}, {B}", "text": " "})["hookSpecificOutput"]["permissionDecisionReason"] == words.TEXT_NOT_SENT.format(
        why=words.TEXT_EMPTY)
    assert ch.notes == [] and y.ledger.rows(5, "approvals") == [] and asked(log) == []
    word(y, r)
    assert text(y, {"to": f"{A}, Kettle Person", "text": WORDS})["error"] == words.TEXT_NOT_SENT.format(
        why=words.TEXT_NO_HANDLE.format(given="Kettle Person")) and asked(log) == []


def test_a_group_text_that_did_not_go_is_told_apart_from_one_that_may_have(tmp_path, monkeypatch):
    def send(mode: str, to: str = f"{A}, {B}", **extra: object) -> tuple[dict, list[tuple[str, dict]]]:
        conf, log = bridge(tmp_path, mode, **extra)
        return asyncio.run(texts.send(conf, to, WORDS)), asked(log)

    def no(why: str) -> dict:
        return {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_SENT.format(why=why)}
    listed = [("status", {}), ("chats.list", {"limit": texts.CHATS})]
    assert send("ok", f"{A}, {D}") == (no(words.TEXT_NO_GROUP), listed)          # no such chat: nothing sent, no group made
    assert send("unlisted") == (no(words.TEXT_NO_CHATS), listed)
    assert send("maybe") == ({"ok": False, "maybe_sent": True, "error": words.TEXT_MAYBE}, [*listed, ("send", {"chat_id": 8, "text": WORDS})])
    assert send("refuse")[0] == no(words.TEXT_WHY[-32602])
    r, got = send("ok", service="sms", send_transport="bridge")                  # the chat's own service, the setting's way
    assert r["ok"] and got[2] == ("send", {"chat_id": 8, "text": WORDS, "transport": "bridge"})
    assert send("ok", A) == ({"ok": True, "to": A, "guid": "GUID-0002"}, [("status", {}), ("send", {"to": A, "text": WORDS, "service": "auto"})])
    assert send("gone") == (no(words.TEXT_AWAY), [])
    assert send("ok", f"{A}, Kettle Person") == (no(words.TEXT_NO_HANDLE.format(given="Kettle Person")), [])   # never one-to-one
    monkeypatch.setattr(texts, "HELLO", 0.3)
    assert send("hush") == (no(words.TEXT_NO_CHATS), listed)                     # a list that never came: nothing sent


def test_a_chat_that_names_one_of_its_own_people_as_its_last_used_handle_never_takes_a_text_for_the_rest():
    """The bridge lists a chat's other people only, and a chat's account and last-used handle are its routing notes. A
    chat with a person MORE whose last-used handle was that person's lost them on its own side, and so took a text held
    for the rest: someone the owner was never shown read it. A chat's listed people are counted as listed. Named whole it
    is still that chat's, and the owner's own handle is still dropped from the people named unless the chat lists it."""
    more = {"id": 9, "is_group": True, "participants": [A, B, C], "account_login": f"E:{OWN}", "last_addressed_handle": C,
            "last_message_at": "2001-02-01T00:00:00Z"}                           # written in after every chat of CHATS
    assert texts.chat_for({"chats": [more]}, [A, B]) is None
    assert texts.chat_for({"chats": [more, *CHATS]}, [A, B])["id"] == 8          # the chat of exactly the two, though older
    assert texts.chat_for({"chats": [more, *CHATS]}, [A, B, C])["id"] == 9 and texts.chat_for({"chats": [more]}, [A, B, C, OWN])["id"] == 9
    mine = {"id": 4, "is_group": True, "participants": [A, B, "+15550009999"], "last_addressed_handle": "+15550009999"}
    assert texts.chat_for({"chats": [mine]}, [A, B]) is None and texts.chat_for({"chats": [mine]}, [A, B, "+15550009999"])["id"] == 4


def test_a_chat_with_a_person_fewer_never_takes_the_text_and_the_one_written_in_last_wins_wherever_it_is_listed():
    """One person FEWER is another chat, as one more is: a text held for three never goes to the two of them, though
    their chat was written in later. And of two chats with exactly the people, the one written in last takes it, not
    the one the bridge happens to list first."""
    two = {"id": 2, "is_group": True, "participants": [A, B], "last_message_at": "2001-03-01T00:00:00Z"}
    three = {"id": 5, "is_group": True, "participants": [A, B, C], "last_message_at": "2001-01-01T00:00:00Z"}
    assert texts.chat_for({"chats": [two, three]}, [A, B, C])["id"] == 5 and texts.chat_for({"chats": [two]}, [A, B, C]) is None
    assert texts.chat_for({"chats": [three, {**three, "id": 52, "last_message_at": "2001-06-01T00:00:00Z"}]}, [A, B, C])["id"] == 52


def test_the_chats_are_asked_for_as_texting_s_link_asks_and_a_list_past_a_megabyte_is_still_read(tmp_path):
    """The group chat is looked for among as many chats as texting's own link lists, and the list is one line: one past
    a megabyte, where the bridge's reader once stopped, is read whole and the chat at its end found."""
    from yerk_ai.texting import link
    assert texts.CHATS == link.CHATS >= 1000
    many = [{"id": 1000 + i, "guid": f"iMessage;-;{'9' * 300}{i}", "is_group": False, "participants": [f"+1555{i:07d}"],
             "last_message_at": "2001-02-01T00:00:00Z"} for i in range(4000)]
    conf, log = bridge(tmp_path, "ok", [*many, *CHATS])
    assert len(json.dumps(many)) > 1024 * 1024
    assert asyncio.run(texts.send(conf, f"{A}, {B}", WORDS))["ok"] and asked(log)[-1] == ("send", {"chat_id": 8, "text": WORDS})
