"""Checks the files of the owner's texts (inbox.py, the `texts` tool's `save`): a voice message or a picture that came in a text is
named beside that text, and copied off the Mac into the room's inbox when the room asks, where Read, `transcribe` and `watch` open it
as they open a file sent to the room. Need 2027-01-02-239: a room asked for the sound of a voice message in a text found that the
texts tool gave a text's words alone, that the Mac's shell gave text alone, and that `transcribe` opens a file of the room's own
folders and no other, so the file had no way from the Mac to the room. No real Mac is reached: an `ssh` of the tests' own runs the
very script the daemon sends, by bash, in a made-up home with a made-up Messages folder and database, and every name, number and
file here is a placeholder."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import stat
import sys
import time
from pathlib import Path

import pytest
from mcp import types
from test_inbox import FILE_TABLES, SCHEMA

from yerk_ai import abilities, hooks, inbox, mcp_server, memory, setup, transcribe, words
from yerk_ai.config import EXAMPLE_PRIVATE, budgets
from yerk_ai.daemon import Yerkd

ROOM, MAC, PAT = "example-room", "mac.example", "+15550100200"
SOUND, PHOTO = b"caff" + bytes(range(256)) * 40, b"a made-up picture of a kettle"
T0 = 1_762_300_000
FOLDER = "~/Library/Messages/Attachments/ab/11"
# the Mac's own programs as far as the scripts use them: sqlite3 (this box may have none) and sips, which marks what it made
SQLITE3 = f'''#!{sys.executable}
import sqlite3, sys
a, sep = sys.argv[1:], {{"-separator": "|", "-newline": "\\n"}}
assert a.pop(0) == "-readonly"
while a[0] in sep:
    sep[a[0]], a = a[1], a[2:]
for row in sqlite3.connect(f"file:{{a[0]}}?mode=ro", uri=True).execute(a[1]):
    sys.stdout.write(sep["-separator"].join("" if v is None else str(v) for v in row) + sep["-newline"])
'''
SIPS = '''#!/bin/bash
[ "$1 $2 $3 $4 $5 $6 $8" = "-s format jpeg -s formatOptions 90 --out" ] || exit 64
grep -q broken "$7" && exit 1
{ printf '\\377\\330\\377'; cat "$7"; } >"$9"
'''
# ssh to it: what the daemon handed over kept, a line a call, then run there. A `down` file: how many calls it still answers
SSH = '''#!/bin/bash
echo "$*" >>"{log}/argv"
echo "a made-up banner of 2 lines, as a login prints one:
12 cups" >&2
if [ -f "{log}/down" ]; then left=$(cat "{log}/down"); [ "$left" -gt 0 ] || exit 255; echo $((left - 1)) >"{log}/down"; fi
while [ "$1" != "{mac}" ]; do shift || exit 64; done; shift
tee -a "{log}/scripts" | HOME="{home}" PATH="{bin}:$PATH" TMPDIR="{tmp}" "$@"
exit "${{PIPESTATUS[1]}}"
'''


class Mac:
    """A made-up Mac: its home, its Messages database and folder, and the programs an ssh to it finds."""

    def __init__(self, top: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.home, self.bin, self.log, self.tmp = (top / n for n in ("home", "macbin", "log", "mactmp"))
        for d in (self.home / "Library" / "Messages", self.bin, self.log, self.tmp, top / "bin"):
            d.mkdir(parents=True)
        self.program(self.bin / "sqlite3", SQLITE3)
        self.program(self.bin / "sips", SIPS)
        self.program(top / "bin" / "ssh", SSH.format(log=self.log, mac=MAC, home=self.home, bin=self.bin, tmp=self.tmp))
        monkeypatch.setenv("PATH", f"{top / 'bin'}:{os.environ['PATH']}")
        self.db = sqlite3.connect(self.home / inbox.DB)
        self.db.executescript(SCHEMA)
        self.db.execute("insert into handle values (1, ?)", (PAT,))
        self.texts = self.files = 0

    def program(self, at: Path, text: str) -> None:
        at.write_text(text)
        at.chmod(0o755)

    def text(self, words_: str | None, *files: dict, mine: int = 0) -> list[int]:
        """A text from (or to) Pat with its files, newer than the one before; each file's id. A file is its `name`, its `data` (None: a
        row with nothing on the disk), and what its row says where that is not the plain thing: `filename`, `type`, `uti`, `hidden`."""
        self.texts += 1
        self.db.execute("insert into message (text, handle_id, is_from_me, date) values (?, 1, ?, ?)",
                        (words_, mine, (T0 + self.texts - inbox.APPLE) * 10**9))
        ids = []
        for f in files:
            self.files += 1
            at = f.get("filename", f"{FOLDER}/F00D-{self.files}/{f['name']}")
            if f.get("data") is not None:
                (p := Path(at.replace("~", str(self.home), 1))).parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(f["data"])
            self.db.execute("insert into attachment (filename, uti, mime_type, transfer_name, total_bytes, hide_attachment) values (?, ?, ?, ?, ?, ?)",
                            (at, f.get("uti"), f.get("type"), f["name"], len(f.get("data") or b""), f.get("hidden", 0)))
            self.db.execute("insert into message_attachment_join values (?, ?)", (self.texts, self.files))
            ids.append(self.files)
        self.db.commit()
        return ids

    def calls(self) -> int:
        return len((self.log / "argv").read_text().splitlines()) if (self.log / "argv").exists() else 0

    def scripts(self) -> str:
        return (self.log / "scripts").read_text() if (self.log / "scripts").exists() else ""

    def held(self) -> dict[str, tuple[bytes, int]]:
        """Every file under its home, as it stands: its bytes and when it was last written."""
        return {str(p.relative_to(self.home)): (p.read_bytes(), p.stat().st_mtime_ns) for p in self.home.rglob("*") if p.is_file()}


@pytest.fixture
def mac(tmp_path, monkeypatch) -> Mac:
    return Mac(tmp_path / "mac", monkeypatch)


def daemon(tmp_path: Path, **room: object) -> Yerkd:
    (state := tmp_path / "state").mkdir(parents=True)
    y = Yerkd(EXAMPLE_PRIVATE, state)
    y.conf["imessage"] = {"host": MAC}
    y.room_confs[ROOM] = {**y.room_confs[ROOM], **room}
    y.add_room(ROOM, object())
    return y


def texts(y: Yerkd, **ask: object) -> dict:
    return asyncio.run(y.tool_texts(ROOM, **ask))       # type: ignore[arg-type]


def kept(y: Yerkd) -> list[str]:
    """What the room's inbox holds, below it, a file that is still on its way too."""
    box = y.state / "rooms" / ROOM / "work" / "inbox"
    return sorted(str(p.relative_to(box)) for p in box.rglob("*") if p.is_file())


def test_the_wall_a_voice_message_in_a_text_is_named_and_copied_where_transcribe_opens_it(tmp_path, mac, monkeypatch):
    mac.text("call me when you can")
    [n] = mac.text("\ufffc", {"name": "note.caf", "data": SOUND, "uti": "com.apple.coreaudio-format"})      # Messages gives one no other type
    y, was = daemon(tmp_path), mac.held()
    newest = texts(y, who=PAT)["messages"][0]
    assert newest["files"] == [{"id": n, "name": "note.caf", "type": "com.apple.coreaudio-format", "size": len(SOUND)}]      # what it is, not only that it is
    assert newest["text"] == "" and newest["blank"] == words.TEXTS_BLANK["file"]
    out = texts(y, save=[n])
    at = y.state / "rooms" / ROOM / "work" / "inbox" / f"text-{n}" / "note.caf"
    assert out == {"ok": True, "files": [{**newest["files"][0], "path": str(at)}], "next": words.TEXTS_SAVED}
    assert at.read_bytes() == SOUND and stat.S_IMODE(at.stat().st_mode) == 0o600 and kept(y) == [f"text-{n}/note.caf"]
    assert mac.held() == was                                # the Mac is read and no more: not a byte, not a time of its files changed
    heard = []

    def run(path: Path, *a: object, **k: object) -> dict:
        heard.append(path.read_bytes())
        return {"ok": True, "segments": 1, "uncertain": 0, "text": "the kettle is on"}
    monkeypatch.setattr(transcribe, "run", run)
    assert asyncio.run(y.tool_transcribe(ROOM, out["files"][0]["path"]))["ok"] and heard == [SOUND]      # the wall: it opened no such file


def test_an_iphones_picture_comes_as_a_jpeg_read_opens_and_nothing_is_left_on_the_mac(tmp_path, mac):
    [a, b] = mac.text("look at this", {"name": "IMG_0001.HEIC", "data": PHOTO, "type": "image/heic"}, {"name": "kettle", "data": PHOTO, "uti": "public.heif"})
    whole = f"{mac.home}/Library/Messages/Attachments/cd/shelf.png"                     # a path Messages wrote whole, not from ~
    [c] = mac.text("\ufffc", {"name": "shelf.png", "filename": whole, "data": PHOTO, "uti": "public.png"}, mine=1)
    y, was = daemon(tmp_path), mac.held()
    rows = texts(y)["messages"]
    assert [[f["name"] for f in m.get("files", [])] for m in rows] == [["shelf.png"], ["IMG_0001.HEIC", "kettle"]]
    assert rows[1]["text"] == "look at this" and "blank" not in rows[1]                 # words and pictures in one text: both
    got = texts(y, save=[a, b, c])["files"]
    assert [(f["id"], f["name"], f["type"], f["size"]) for f in got] == [(a, "IMG_0001.jpg", "image/jpeg", len(PHOTO) + 3), (b, "kettle.jpg", "image/jpeg",
                                                                          len(PHOTO) + 3), (c, "shelf.png", "image/png", len(PHOTO))]
    assert [Path(f["path"]).read_bytes() for f in got] == [b"\xff\xd8\xff" + PHOTO] * 2 + [PHOTO]
    assert mac.held() == was and list(mac.tmp.iterdir()) == []                          # its own folder for the JPEG is gone
    # and `seen` files what the room read on one, as on a picture sent to it
    assert asyncio.run(y.tool_seen(ROOM, got[0]["path"], "TEA", "a kettle on a shelf"))["ok"]
    assert f"text-{a}/IMG_0001.seen.txt" in kept(y)


def test_each_file_that_is_not_saved_is_said_with_its_reason_and_the_others_are_there(tmp_path, mac, monkeypatch):
    monkeypatch.setattr(inbox, "MOST_BYTES", len(SOUND))
    (mac.home / "diary.txt").write_text("nobody's business")
    linked = mac.home / "Library" / "Messages" / "Attachments" / "link.png"
    linked.parent.mkdir(parents=True)
    linked.symlink_to(mac.home / "diary.txt")
    why, cases = words.TEXTS_FILE, [
        ({"name": "in-the-cloud.mov"}, 4),                                              # a row, and no file on the Mac's disk
        ({"name": "no-path.png", "filename": None}, 4),
        ({"name": "diary.txt", "filename": "~/diary.txt"}, 3),                          # what a row names outside Messages' folder is not Messages'
        ({"name": "up.txt", "filename": "~/Library/Messages/Attachments/../../../diary.txt"}, 3),
        ({"name": "link.png", "filename": "~/Library/Messages/Attachments/link.png"}, 3),
        ({"name": "long.mov", "data": SOUND + b"x"}, 6),
        ({"name": "torn.heic", "data": b"broken"}, 5)]
    ids = mac.text("a few things", *({"filename": f"{FOLDER}/{i}/{f['name']}", **f} if f.get("filename", "") == "" else f for i, (f, _) in enumerate(cases)),
                   {"name": "note.caf", "data": SOUND})
    y = daemon(tmp_path)
    out = texts(y, save=[*ids, 404, ids[-1]])
    assert out["ok"] and [f["name"] for f in out["files"]] == ["note.caf"] and kept(y) == [f"text-{ids[-1]}/note.caf"]    # once, asked for twice
    assert out["note"] == "; ".join([words.TEXTS_FILE_MISSED.format(name=f["name"], why=why[k]) for f, k in cases]
                                    + [words.TEXTS_FILE_MISSED.format(name=404, why=words.TEXTS_FILE_NONE)])
    none = texts(y, save=[ids[2]])                          # not one of them saved: a refusal, in the same words
    assert none == {"ok": False, "error": words.TEXTS_FILE_MISSED.format(name="diary.txt", why=why[3])}
    assert "nobody's business" not in json.dumps(out) and list(mac.tmp.iterdir()) == []


def test_a_name_its_sender_picked_runs_nothing_on_the_mac_and_stays_one_name_in_the_rooms_folder(tmp_path, mac, caplog):
    caplog.set_level(logging.DEBUG)
    odd = ["$(touch ran).caf", "`touch ran`.caf", "a\"; touch ran; \".caf", "'; touch ran; '.caf", "two\nlines.caf", "-rf .caf", "half\x1fa\x1erow.caf"]
    ids = mac.text("\ufffc", *({"name": n, "data": SOUND + n.encode()} for n in odd))
    [far] = mac.text("\ufffc", {"name": "../../up.caf", "filename": f"{FOLDER}/far/up.caf", "data": SOUND})
    [long] = mac.text("\ufffc", {"name": "k" * 180 + ".caf", "data": SOUND})
    y = daemon(tmp_path)
    assert [m["files"][0]["name"] for m in texts(y)["messages"]][:2] == ["k" * 180 + ".caf", "up.caf"]
    got = texts(y, save=[*ids, far, long])
    assert "note" not in got and [Path(f["path"]).read_bytes() for f in got["files"]] == [SOUND + n.encode() for n in odd] + [SOUND] * 2
    box = y.state / "rooms" / ROOM / "work" / "inbox"
    for f, n in zip(got["files"], [*ids, far, long], strict=True):
        p = Path(f["path"])
        assert p.parent == box / f"text-{n}" and p.suffix == ".caf" and p.name == f["name"] and not set(p.name) & set("$`\"';\n\x1f\x1e/")
    assert not list(tmp_path.rglob("ran")) and not Path("ran").exists()
    assert "touch" not in mac.scripts() and "touch" not in caplog.text and "up.caf" not in caplog.text        # in no command, and in no log


def test_with_the_mac_asleep_it_says_so_and_writes_nothing_and_one_gone_midway_is_asked_no_more(tmp_path, mac):
    ids = mac.text("\ufffc", *({"name": f"{i}.png", "data": PHOTO} for i in range(4)))
    y = daemon(tmp_path)
    assert texts(y)["awake"] is True
    (mac.log / "down").write_text("0")
    asleep = texts(y)                                       # the last copy still names what each text carries
    assert asleep["awake"] is False and [f["id"] for f in asleep["messages"][0]["files"]] == ids
    assert texts(y, save=ids) == {"ok": False, "error": words.TEXTS_SAVE_AWAY}
    assert not (y.state / "rooms" / ROOM / "work" / "inbox").exists()
    (mac.log / "down").write_text("2")                      # it answers what there is and the first file, then sleeps
    was = mac.calls()
    out = texts(y, save=ids)
    assert out["ok"] and [f["name"] for f in out["files"]] == ["0.png"] and kept(y) == [f"text-{ids[0]}/0.png"]
    assert not (y.state / "rooms" / ROOM / "work" / "inbox" / f"text-{ids[2]}").exists()
    assert out["note"] == "; ".join(words.TEXTS_FILE_MISSED.format(name=f"{i}.png", why=words.TEXTS_FILE[255]) for i in (1, 2, 3))
    assert mac.calls() - was == 3                           # the list, the first and the one it slept under: the last two are not tried
    (mac.log / "down").unlink()
    assert len(texts(y, save=ids)["files"]) == 4            # awake again, asked again: all of them


def test_a_copy_that_comes_short_or_takes_too_long_is_not_kept(tmp_path, mac, monkeypatch):
    [n] = mac.text("\ufffc", {"name": "note.caf", "data": SOUND})
    y = daemon(tmp_path)
    mac.program(mac.bin / "cat", '#!/bin/bash\nhead -c 9 "$1"\n')
    assert texts(y, save=[n]) == {"ok": False, "error": words.TEXTS_FILE_MISSED.format(name="note.caf", why=words.TEXTS_FILE[0])}
    assert kept(y) == []                                    # a part of a voice message is never there to be taken for all of it
    mac.program(mac.bin / "cat", '#!/bin/bash\n/bin/cat "$1"\nexit 1\n')
    assert words.TEXTS_FILE[1] in texts(y, save=[n])["error"] and kept(y) == []
    mac.program(mac.bin / "cat", "#!/bin/bash\nexec sleep 30\n")
    monkeypatch.setattr(inbox, "COPY_TIMEOUT", 0.5)
    t0 = time.monotonic()
    assert words.TEXTS_FILE[124] in texts(y, save=[n])["error"] and kept(y) == [] and time.monotonic() - t0 < 25
    (mac.bin / "cat").unlink()
    (mac.home / inbox.DB).write_bytes(b"not a database")
    assert texts(y, save=[n]) == {"ok": False, "error": words.TEXTS_SAVE_UNREAD}


def test_a_room_with_people_and_an_install_with_no_mac_are_refused_before_the_mac_is_asked(tmp_path, mac):
    [n] = mac.text("\ufffc", {"name": "note.caf", "data": SOUND})
    y = daemon(tmp_path, privacy="family", people=[31])
    assert texts(y, save=[n]) == {"ok": False, "error": words.TEXTS_OWNER_ROOMS}
    y2 = daemon(tmp_path / "b")
    y2.conf["imessage"] = {}
    assert texts(y2, save=[n]) == {"ok": False, "error": words.TEXTS_NO_SETUP}
    assert mac.calls() == 0 and kept(y) == kept(y2) == []


def test_a_link_in_the_rooms_work_folder_sends_no_file_elsewhere(tmp_path, mac):
    [n] = mac.text("\ufffc", {"name": "note.caf", "data": SOUND})
    y = daemon(tmp_path)
    (away := tmp_path / "away").mkdir()
    (work := y.state / "rooms" / ROOM / "work").mkdir(parents=True)
    (work / "inbox").symlink_to(away)                       # as a shell of the room can make one
    out = texts(y, save=[n])
    assert out["ok"] is False and "link" in out["error"] and list(away.iterdir()) == []


def test_only_what_somebody_sent_is_named_and_a_text_with_none_reads_as_before(tmp_path, mac):
    mac.text("see https://example.com/kettles", {"name": "F00D.pluginPayloadAttachment", "data": b"x"}, {"name": "hidden.png", "data": b"x", "hidden": 1})
    [n] = mac.text(None, {"name": "", "filename": f"{FOLDER}/only/path.pdf", "data": b"%PDF-"})
    [file, link] = texts(daemon(tmp_path))["messages"]
    assert link == {"at": T0 + 1.0, "from_me": False, "who": PAT, "text": "see https://example.com/kettles"}      # its preview is nobody's file
    assert file["files"] == [{"id": n, "name": "path.pdf", "type": "application/pdf", "size": 5}]                 # named by its path, its type by its name
    assert file["blank"] == words.TEXTS_BLANK["file"]                                                             # no mark where it sat: a file all the same
    row = inbox.US.join(["1.0", "0", PAT, "hello", "", "7,x,,00;;8,1"]) + inbox.RS
    assert inbox.parse(row) == [{"at": 1.0, "from_me": False, "who": PAT, "text": "hello"}]                       # a field that is no file costs no text


def test_the_model_asks_for_a_file_by_its_id_through_the_tool_and_is_told_how(tmp_path, mac, monkeypatch):
    [n] = mac.text("\ufffc", {"name": "note.caf", "data": SOUND})
    y = daemon(tmp_path)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: ROOM)
    server = mcp_server.build(y, y.port, y.hook)
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["texts"]
    assert all(f"`{w}`" in str(tool.description) for w in ("files", "id", "save", "transcribe", "watch"))

    def call(**arguments: object) -> dict:
        req = types.CallToolRequest(method="tools/call", params=types.CallToolRequestParams(name="texts", arguments=arguments))
        got = asyncio.run(server._mcp_server.request_handlers[types.CallToolRequest](req)).root
        assert not got.isError, got.content
        return json.loads(got.content[0].text)
    [file] = call(who=PAT)["messages"][0]["files"]
    assert file["id"] == n and Path(call(save=[file["id"]])["files"][0]["path"]).read_bytes() == SOUND


def test_the_discord_tool_handed_a_texts_own_id_names_the_tool_that_copies_its_file(tmp_path):
    said = asyncio.run(daemon(tmp_path).tool_attachments(ROOM, "F00D0000-0000-4000-8000-000000000001", ""))
    assert said["ok"] is False and "`texts`" in said["error"] and "`save`" in said["error"]


@pytest.mark.parametrize("said", [words.TEXTS_SAVED, words.TEXTS_SAVE_AWAY, words.TEXTS_SAVE_UNREAD, words.TEXTS_FILE_MISSED, words.TEXTS_FILE_NONE,
                                  *words.TEXTS_FILE.values()])
def test_the_words_hold_no_path_no_exit_code_and_no_em_dash(said):
    assert words.no_paths(said) == said and "\u2014" not in said and "exit" not in said and said[-1] not in " ;,"


def test_a_room_asked_for_a_file_in_a_text_is_told_it_can_and_a_need_for_it_is_met(tmp_path):
    s, tab = memory.settings(EXAMPLE_PRIVATE, tmp_path), abilities.manifest()
    cap = int(budgets()["per_message"]["on_hit"]["recall"])
    for asked in ("pat texted me a voice message, what does it say", "look at the photo she texted me", "a way to copy an attachment of a text"):
        [found] = [e for e in abilities.asked(asked, s, tab) if e["key"] == "text-files"]
        assert found["text"] in hooks.render_recall([found], [], cap), asked            # whole, under the recall cap
        assert (abilities.met([asked], s) or {})["name"] == "text-files", asked         # ahead of transcribe and the voice notes a room makes
    for other in ("text her the photo", "send him a voice note", "transcribe this recording", "did she text me back", "send a picture in a text"):
        assert "text-files" not in [e["key"] for e in abilities.asked(other, s, tab)], other
    assert "text-files" in setup.menu()["texting"]["abilities"] and FILE_TABLES in SCHEMA
