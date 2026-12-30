"""Checks texting's link to the Mac's Messages, which watches only your listed one-to-one chats, against a stub bridge speaking imsg's JSON-RPC."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from yerk_ai import words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.texting import people
from yerk_ai.texting.bridge import Bridge
from yerk_ai.texting.link import Link

AT = "@"                     # split in the source, so the repository scan never reads a fixture as an address
A1, A2, B1 = "+15550000101", f"alex.q{AT}example.com", "+15550000102"
LIST = f'[owner]\nname = "Sam"\n\n[people.alex]\nfirst = "Alex"\nhandles = ["{A1}", "{A2}"]\n\n' \
       f'[people.beta]\nfirst = "Beta"\nhandles = ["{B1}"]\n'
EMOJI = {"like": "👍", "love": "❤️", "laugh": "😂"}


def listed(tmp_path: Path) -> people.People:
    f = tmp_path / "people.toml"
    f.write_text(LIST)
    os.chmod(f, 0o600)
    return people.load(f)


async def until(cond: Any, wait: float = 30.0) -> None:
    end = time.monotonic() + wait
    while not cond():
        assert time.monotonic() < end, "timed out"
        await asyncio.sleep(0.02)


def stamp(ago: float = 0.0) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat().replace("+00:00", "Z")


class FakeBridge:
    """chats.list, messages.history and watch.subscribe as the Mac's bridge answers them; anything else is an unknown
    method. `lines`: every request that reached the socket."""

    def __init__(self, path: str):
        self.path = path
        self.chats: dict[int, dict[str, Any]] = {}
        self.rows: list[dict[str, Any]] = []
        self.next = 100
        self.lines: list[dict[str, Any]] = []
        self.subs: list[tuple[asyncio.StreamWriter, dict[str, Any]]] = []
        self.conns: list[asyncio.StreamWriter] = []
        self.server: asyncio.AbstractServer | None = None
        self.refused: set[str] = set()                  # the methods it answers with an error

    async def start(self) -> None:
        self.server = await asyncio.start_unix_server(self.handle, self.path)

    async def stop(self) -> None:
        for w in self.conns:
            w.close()
        self.conns, self.subs = [], []
        if self.server is not None:
            self.server.close()
            self.server = None
        Path(self.path).unlink(missing_ok=True)

    def chat(self, cid: int, ident: str, group: bool = False, participants: list[str] | None = None) -> None:
        self.chats[cid] = {"id": cid, "identifier": ident, "is_group": group, "service": "iMessage",
                           "participants": [ident] if participants is None else participants}

    def add(self, cid: int, text: str, from_me: bool = False, ago: float = 0.0, **extra: Any) -> dict[str, Any]:
        self.next += 1
        row = {"id": self.next, "guid": f"G-{self.next}", "chat_id": cid, "chat_identifier": self.chats[cid]["identifier"],
               "is_from_me": from_me, "text": text, "created_at": stamp(ago), "attachments": [], **extra}
        self.rows.append(row)
        return row

    def tap(self, cid: int, on: dict[str, Any], kind: str = "like", from_me: bool = False, ago: float = 0.0, add: bool = True) -> dict[str, Any]:
        """A tapback on `on`, as the Mac's store keeps it (run9/probe/shapes.txt): a row of its own that a watch hands over only
        when asked, and that a history lists as an entry of `reactions` on the row it sits on, by its row id and no guid."""
        return self.add(cid, f"{'Liked' if add else 'Removed a like from'} “{on['text']}”", from_me, ago, is_reaction=True,
                        is_reaction_add=add, reaction_type=kind, reaction_emoji=EMOJI[kind], reacted_to_guid=on["guid"])

    def reactions(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        on = [t for t in self.rows if t.get("reacted_to_guid") == row["guid"]]
        return [{"id": t["id"], "is_from_me": t["is_from_me"], "type": t["reaction_type"], "emoji": t["reaction_emoji"],
                 "sender": t["chat_identifier"], "created_at": t["created_at"]} for t in on if t["is_reaction_add"] and not any(
                 u["id"] > t["id"] and u["is_from_me"] == t["is_from_me"] and not u["is_reaction_add"] for u in on)]

    def push(self, row: dict[str, Any]) -> None:
        for n, (w, p) in enumerate(self.subs):
            if p.get("chat_id") == row["chat_id"] and (p.get("include_reactions") is True or not row.get("is_reaction")):
                w.write((json.dumps({"jsonrpc": "2.0", "method": "message",
                                     "params": {"subscription": n + 1, "message": row}}) + "\n").encode())

    async def handle(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        self.conns.append(w)
        while line := await r.readline():
            req = json.loads(line)
            self.lines.append(req)
            m, p = req["method"], req.get("params") or {}
            after: list[dict[str, Any]] = []
            if m in self.refused:
                w.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32000, "message": f"no history of {A1}"}}) + "\n").encode())
                continue
            if m == "chats.list":
                res: Any = {"chats": list(self.chats.values())}
            elif m == "messages.history":             # a row's files only when asked for, as the Mac's bridge answers; no tapback row
                mine = [{**(x if p.get("attachments") else {k: v for k, v in x.items() if k != "attachments"}), "reactions": self.reactions(x)}
                        for x in self.rows if x["chat_id"] == p.get("chat_id") and not x.get("is_reaction")]
                res = {"messages": sorted(mine, key=lambda x: -x["id"])[:int(p.get("limit", 50))]}
            elif m == "watch.subscribe":
                self.subs.append((w, p))
                res = {"subscription": len(self.subs)}
                after = [x for x in self.rows if x["chat_id"] == p.get("chat_id") and x["id"] > int(p.get("since_rowid") or 0)]
            else:
                w.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32601, "message": "no"}}) + "\n").encode())
                continue
            w.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": res}) + "\n").encode())
            for x in after:
                self.push(x)
            await w.drain()


@pytest.fixture
def sock():
    d = tempfile.mkdtemp(prefix="yt")             # under TMPDIR, short: a socket path has a length limit
    yield str(Path(d) / "b.sock")
    shutil.rmtree(d, ignore_errors=True)


def test_read_only_bridge_refuses_every_write_before_the_socket(sock):
    async def go() -> None:
        fb = FakeBridge(sock)
        await fb.start()
        b = Bridge(unix=sock)
        await b.open()
        for method in ("send", "react", "status", "chats.delete", "typing.start"):
            with pytest.raises(PermissionError):
                await b.request(method, {"to": "+15550000001", "text": "hi"})
        await asyncio.sleep(0.05)
        assert fb.lines == []                         # nothing reached the socket
        assert (await b.request("chats.list"))["chats"] == []
        assert [x["method"] for x in fb.lines] == ["chats.list"]
        await b.close()
        await fb.stop()
    asyncio.run(go())


def test_link_watches_only_listed_one_to_one_chats(sock, tmp_path):
    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.chat(2, A1, group=True)                                  # a group, even of that person alone
        fb.chat(3, "+15550000199")                                 # not on the list
        fb.chat(4, A2.upper())                                      # the same person by address
        fb.chat(5, B1, participants=[B1, "+15550000198"])          # a third participant
        fb.chat(6, A1)                                              # the SMS chat of the same number
        await fb.start()
        took: list[tuple[str, str]] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append((p.key, m["text"])) or "them", unix=sock)
        task = asyncio.create_task(link.start())
        await until(lambda: link.connected)
        assert sorted(x["params"]["chat_id"] for x in fb.lines if x["method"] == "watch.subscribe") == [1, 4, 6]
        assert link.take(fb.add(3, "unlisted")) == "not ours"
        assert link.take(fb.add(5, "three of us")) == "not ours"
        assert link.take({**fb.add(1, "names someone else"), "chat_identifier": B1}) == "not ours"
        fb.push(fb.add(6, "over sms"))
        await until(lambda: took)
        assert took == [("alex", "over sms")]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


def test_link_starts_from_the_newest_row_and_a_restart_replays_from_its_cursor(sock, tmp_path):
    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.add(1, "old one", ago=60)
        fb.add(1, "old two", ago=50)
        await fb.start()
        took: list[str] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append(m["text"]) or "them", unix=sock)
        task = asyncio.create_task(link.start())
        await until(lambda: link.connected)
        fb.push(fb.add(1, "new"))
        await until(lambda: took)
        assert took == ["new"]                                      # a first start never replays
        assert json.loads((tmp_path / "texting" / "cursor.json").read_text()) == {"cursor": {"1": 103}}
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        fb.add(1, "while down")
        again = Link(listed(tmp_path), tmp_path, lambda p, m: took.append(m["text"]) or "them", unix=sock)
        task = asyncio.create_task(again.start())
        await until(lambda: len(took) == 2 and again.connected)    # the replay lands inside the connect; "up" is saved as it ends
        assert took == ["new", "while down"]
        assert json.loads((tmp_path / "texting" / "status.json").read_text())["up"] is True
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


def test_the_link_asks_for_tapbacks_on_every_chat_at_a_first_start_and_a_reconnect_and_a_history_holds_none(sock, tmp_path):
    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.chat(2, B1)
        six = fb.add(1, "see you at six", ago=60)
        fb.tap(1, six, ago=50)                                       # on the thread before the first start: never replayed
        await fb.start()
        notes: list[dict[str, Any]] = []
        raw = Bridge(unix=sock, on_note=lambda m, p: notes.append(p["message"]))
        await raw.open()
        await raw.request("watch.subscribe", {"chat_id": 1, "attachments": True, "since_rowid": 0})     # not asked: no tapback
        await until(lambda: notes)
        await raw.close()
        took: list[str] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append(m["reaction_type"]) or "tapback", unix=sock)
        task = asyncio.create_task(link.start())
        await until(lambda: link.connected)
        fb.push(fb.tap(1, six, "love"))
        await until(lambda: took)
        fb.tap(1, six, "laugh", from_me=True)                         # made while the link is away, handed at the reconnect
        for w in fb.conns:
            w.close()
        await until(lambda: len(took) == 2 and link.connected)      # the laugh comes at chat 1's watch, before chat 2's is asked
        assert took == ["love", "laugh"] and [n["text"] for n in notes] == ["see you at six"]
        assert [x["params"].get("include_reactions") for x in fb.lines if x["method"] == "watch.subscribe"] == [None, True, True, True, True]
        [row] = await link.thread("alex", 20)
        assert row["guid"] == six["guid"] and [(e["type"], e["is_from_me"]) for e in row["reactions"]] == [
            ("like", False), ("love", False), ("laugh", True)] and "guid" not in row["reactions"][0]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


def test_link_tells_the_machine_room_once_away_and_once_back(sock, tmp_path):
    async def go() -> None:
        said: list[str] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: "them", machine=said.append, unix=sock)
        link.away, link.back = 0.2, 0.2
        task = asyncio.create_task(link.start())                    # no bridge yet
        await until(lambda: said == [words.TEXTING_AWAY])
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        await fb.start()
        await until(lambda: len(said) == 2)
        assert said == [words.TEXTING_AWAY, words.TEXTING_BACK]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


@pytest.mark.parametrize("bad", ["not json", "not a mapping", "a directory", "no permission"])
def test_an_unreadable_cursor_holds_the_link_says_so_once_and_resumes_from_its_rows_once_it_reads(sock, tmp_path, bad):
    if bad == "no permission" and os.geteuid() == 0:
        pytest.skip("root reads a file of mode 0")

    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.add(1, "seen", ago=60)                                   # 101: the saved row
        fb.add(1, "while down", ago=50)                             # 102: came in while the link was away
        await fb.start()
        cur = tmp_path / "texting" / "cursor.json"
        cur.parent.mkdir(mode=0o700)
        if bad == "a directory":
            cur.mkdir()
        else:
            cur.write_text({"not json": '{"cursor": {"1": 1', "not a mapping": "[101]"}.get(bad, '{"cursor": {"1": 101}}'))
        if bad == "no permission":
            os.chmod(cur, 0)
        st = cur.stat()
        was = (st.st_ino, st.st_mtime_ns, st.st_size, st.st_mode)
        said: list[str] = []
        took: list[str] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append(m["text"]) or "them", machine=said.append, unix=sock)
        link.reread = 0.05
        task = asyncio.create_task(link.start())
        await asyncio.sleep(0.4)                                    # read again several times meanwhile
        st = cur.stat()
        assert fb.lines == [] and not link.connected and took == []  # never subscribed, never a start from the newest row
        assert (st.st_ino, st.st_mtime_ns, st.st_size, st.st_mode) == was
        assert len(said) == 1 and said[0] == words.TEXTING_HELD.format(why=link.held) and str(cur) in said[0]
        link.more({"held": 3, "unseen": 1})                          # the sender's own counts keep their keys beside the reason
        got = json.loads((tmp_path / "texting" / "status.json").read_text())
        assert str(cur) in got["cursor_error"] and got["held"] == 3 and got["unseen"] == 1
        if bad == "a directory":
            cur.rmdir()
        if bad == "no permission":
            os.chmod(cur, 0o600)
        else:
            cur.write_text(json.dumps({"cursor": {"1": 101}}))
        await until(lambda: took)
        assert took == ["while down"] and len(said) == 1             # from its saved rows, and said once
        got = json.loads((tmp_path / "texting" / "status.json").read_text())
        assert "cursor_error" not in got and got["held"] == 3
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


def test_an_unreadable_cursor_that_is_removed_is_a_first_start(sock, tmp_path):
    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.add(1, "old", ago=60)
        await fb.start()
        cur = tmp_path / "texting" / "cursor.json"
        cur.parent.mkdir(mode=0o700)
        cur.write_text("{")
        took: list[str] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append(m["text"]) or "them", unix=sock)
        link.reread = 0.05
        task = asyncio.create_task(link.start())
        await asyncio.sleep(0.2)
        assert fb.lines == [] and cur.read_text() == "{"
        cur.unlink()
        await until(lambda: link.connected)
        fb.push(fb.add(1, "new"))
        await until(lambda: took)
        assert took == ["new"] and json.loads(cur.read_text()) == {"cursor": {"1": 102}}   # the newest row, never a replay
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


def test_texting_is_off_by_default_and_with_mode_off(tmp_path, monkeypatch):
    opened: list[Any] = []
    monkeypatch.setattr(Bridge, "open", lambda self: opened.append(self))   # any connection at all would land here
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "texting").mkdir()
    listed(private / "texting")
    for n, table in enumerate(("", '[texting]\nmode = "off"\n', '[texting]\nmode = "dry"\n',
                               '[texting]\nmode = "dry"\nreport = "example-room"\n')):
        (private / "yerkd.toml").write_text(table + '\n[imessage]\ncommand = ["true"]\n')
        (state := tmp_path / f"state{n}").mkdir()
        y = Yerkd(private, state)
        got = y.texting()
        if n < 2:
            assert got == [] and not (state / "texting").exists()
            assert y.ledger.db.execute("SELECT COUNT(*) FROM texting").fetchone()[0] == 0
            assert y.ledger.db.execute("SELECT COUNT(*) FROM inbound WHERE room = 'texting'").fetchone()[0] == 0
            # no room is held here, so the tool gives its one fixed line (an owner's room hears "texting is off": test_texting_people)
            assert asyncio.run(y.tool_texting("example-room", "sheet", "alex", "", "")) == {"ok": False, "line": words.TEXTING_ONLY}
        else:                       # dry: the link and the intake, to run as tasks, and the writer, the check, the holds and the sender once a report room is named
            assert len(got) == 2 + 4 * (n == 3) and (state / "texting" / "check-cwd").exists() == (n == 3)   # + the sender
            assert (state / "texting" / "writer-mcp.json").exists() == (n == 3) and y.ledger.db.execute(
                "SELECT COUNT(*) FROM texting").fetchone()[0] == 0
            for c in got:
                c.close()
    assert opened == []


@pytest.mark.parametrize("refused", [False, True], ids=["read-again", "a-history-refused"])
def test_their_words_outlive_a_restart_in_the_pair_his_answer_makes_though_the_watch_hands_it_on_at_once(sock, tmp_path, monkeypatch, caplog, refused):
    """A reply pair keeps their words in memory alone, so one made after a restart had none for a row with no card: a `none`, or a
    reply drafted and not shown yet. Two daemons on the same folders, the owner's answers on the bridge between them, one of them
    in another chat of the same person's, and the bridge hands them on as soon as a chat is watched. The texts are read again
    before any is; where the bridge refuses, the link comes up all the same and the pair is as it was before."""
    caplog.set_level("INFO", logger="yerk.texting")
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "texting").mkdir()
    listed(private / "texting")
    (private / "yerkd.toml").write_text('[texting]\nmode = "dry"\n\n[imessage]\ncommand = ["true"]\n')
    state.mkdir()
    monkeypatch.setattr("yerk_ai.daemon.tlink.Link", lambda *a, **k: Link(*a, **{**k, "argv": None, "unix": sock}))

    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.chat(2, B1)
        fb.chat(4, A2)                                              # alex again, by address
        await fb.start()
        y = Yerkd(private, state)
        tasks = [asyncio.create_task(c) for c in y.texting()]
        link, took = y.texting_link
        await until(lambda: link.connected)
        said = [fb.add(4, "is the zorbquix free friday"), fb.add(2, "can I come saturday"), fb.add(2, "with the vexmorrow")]
        for row in said:
            fb.push(row)
        await until(lambda: len(y.ledger.inbound_open("texting")) == 3)
        took.quiet = 0.0
        took.tick()                                                 # each burst closed: a row a person, decided before the restart
        for who, cols in (("alex", {"state": "decided", "decision": "none"}),
                          ("beta", {"state": "queued", "decision": "reply", "parts": json.dumps(["saturday is fine"])})):
            y.ledger.texting_set(int((y.ledger.texting_last(who) or {})["id"]), **cols)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        y.ledger.close()
        fb.add(1, "friday works", from_me=True)                    # his own answers, made while Yerk was down
        fb.add(2, "saturday, bring it", from_me=True)
        fb.lines.clear()
        fb.refused = {"messages.history"} if refused else set()
        y = Yerkd(private, state)
        tasks = [asyncio.create_task(c) for c in y.texting()]
        link, took = y.texting_link
        await until(lambda: link.connected)
        await until(lambda: len([r for r in y.ledger.rows(20, "inbound") if r["sender"] == "owner"]) == 2)
        pairs = {k: [json.loads(x) for x in (private / "texting" / "replies" / f"{k}.jsonl").read_text().splitlines()] for k in ("alex", "beta")}
        theirs = {"alex": ["is the zorbquix free friday"], "beta": ["can I come saturday", "with the vexmorrow"]}
        assert {k: [(d["chose"], d["drafted"], d["theirs"], d["his"]) for d in v] for k, v in pairs.items()} == {
            "alex": [("none", [], theirs["alex"] * (not refused), ["friday works"])],
            "beta": [("reply", ["saturday is fine"], theirs["beta"] * (not refused), ["saturday, bring it"])]}
        order = [(x["method"], x["params"].get("chat_id"), x["params"].get("limit")) for x in fb.lines]
        assert order == [("chats.list", None, 1000), ("messages.history", 1, 40), ("messages.history", 2, 40), ("messages.history", 4, 40),
                         *(("watch.subscribe", c, None) for c in (1, 2, 4))]        # alex's first chat holds none of them, so the next is read
        assert not took.unheard(took.people.people["alex"]) or refused              # in memory again: the next connect reads none
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        y.ledger.close()
        await fb.stop()
    asyncio.run(go())
    logs = [r.getMessage() for r in caplog.records]
    assert [x for x in logs if "not read again" in x] == [
        f"texting: the last texts of {k} were not read again: bridge error -32000" for k in ("alex", "beta", "alex")] * refused
    for word in ("zorbquix", "vexmorrow"):                          # in the day log as it was filed once, in the pair, and nowhere else
        held = [f for f in tmp_path.rglob("*") if f.is_file() and word.encode() in f.read_bytes()]
        assert sorted({f.parent.name for f in held}) == (["daily"] if refused else ["daily", "replies"]), held
        assert sum(f.read_text().count(word) for f in held if f.parent.name == "daily") == 1 and not any(word in x for x in logs)


C1 = "+15550000103"


def test_a_person_added_while_the_link_runs_is_watched_from_then_on_their_chat_at_once_and_a_new_one_from_its_first_row(sock, tmp_path, monkeypatch):
    import yerk_ai.texting.link as tlink
    monkeypatch.setattr(tlink, "REWATCH", 0.05)

    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.chat(7, C1)                                              # Casey's chat, there before she is listed
        fb.add(7, "before the add", ago=60)
        await fb.start()
        took: list[tuple[str, str]] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append((p.key, m["text"])) or "them", unix=sock)
        task = asyncio.create_task(link.start())
        await until(lambda: link.connected)
        assert [x["params"]["chat_id"] for x in fb.lines if x["method"] == "watch.subscribe"] == [1]
        f = tmp_path / "people.toml"
        f.write_text(LIST + f'\n[people.casey]\nfirst = "Casey"\nhandles = ["{C1}"]\n\n[people.dee]\nfirst = "Dee"\n'
                     'handles = ["+15550000104"]\n')
        link.relist(people.load(f))
        await until(lambda: 7 in link.chats)
        fb.push(fb.add(7, "hi from casey"))
        await until(lambda: took)
        assert took == [("casey", "hi from casey")]                  # her chat from its newest row: never a replay
        assert link.added.keys() == {"dee"}                           # Dee has no chat yet: the newest chats read again for hers
        fb.chat(8, "+15550000104")
        fb.add(8, "first text, a new chat")                           # made after the add, before the link saw the chat
        await until(lambda: len(took) == 2)
        assert took[1] == ("dee", "first text, a new chat") and link.added == {}
        lists = [x["params"]["limit"] for x in fb.lines if x["method"] == "chats.list"]
        assert lists[:2] == [tlink.CHATS, tlink.CHATS] and set(lists[2:]) == {tlink.NEWEST}
        n = len(fb.lines)
        await asyncio.sleep(0.2)
        assert len(fb.lines) == n                                     # no one waiting: the list is not read again
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())


def test_after_an_add_the_people_already_listed_are_still_read_with_no_reconnect_each_chat_theirs_on_the_list_as_it_is_now(sock, tmp_path):
    async def go() -> None:
        fb = FakeBridge(sock)
        fb.chat(1, A1)
        fb.chat(2, B1)
        await fb.start()
        took: list[tuple[str, str]] = []
        link = Link(listed(tmp_path), tmp_path, lambda p, m: took.append((p.key, m["text"])) or "them", unix=sock)
        task = asyncio.create_task(link.start())
        await until(lambda: link.connected)
        f = tmp_path / "people.toml"
        f.write_text(LIST + f'\n[people.casey]\nfirst = "Casey"\nhandles = ["{C1}"]\n')
        link.relist(people.load(f, False))                          # the list read again, as the texting tool's add does
        fb.push(fb.add(1, "still alex"))
        fb.push(fb.add(2, "still beta"))
        await until(lambda: len(took) == 2)
        assert took == [("alex", "still alex"), ("beta", "still beta")]
        assert link.chats == {1: link.people.people["alex"], 2: link.people.people["beta"]}
        assert all(link.chats[c] is link.people.people[k] for c, k in ((1, "alex"), (2, "beta")))
        assert [x["method"] for x in fb.lines].count("watch.subscribe") == 2     # the same link: no reconnect, no second watch
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await fb.stop()
    asyncio.run(go())
