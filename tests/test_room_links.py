"""A link a shell of the room planted in its work folder is never followed by what the owner's user writes there.

The room's work folder is written by the room's own trusted shell and by its people worker's shell; the daemon writes in it
as the owner's user, outside every wall. Every folder it makes or writes there is opened part by part from the room's own
folder with O_NOFOLLOW (yerk_ai/nolink.py), so a link at any part is refused, never followed and never removed. Rooms,
people, ids and files made up."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from test_discord import Attachment

from yerk_ai import words
from yerk_ai.accounts import Account, Cooldowns
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import table
from yerk_ai.engine import RoomSpec
from yerk_ai.ledger import Ledger
from yerk_ai.lifted.classify import FailureTable
from yerk_ai.room import Room


class Chan:
    def open_card(self, *a, **k):
        pass

    def progress(self, *a, **k):
        pass

    def reply(self, *a, **k):
        return ["m1"]

    def notice(self, *a, **k):
        return ["n1"]

    def silent(self, *a, **k):
        return ["c1"]


def outside_of(tmp_path):
    """A folder of the owner's user outside the room: what a link points at."""
    (out := tmp_path / "not-the-rooms").mkdir()
    return out


def landed(outside):
    return sorted(str(p.relative_to(outside)) for p in outside.rglob("*") if p.is_file())


def staged(tmp_path, plant, mid=4411, data=b"a person's own file"):
    """One attachment staged through the adapter's own code after `plant(work)` put its link; (files, the ledger's rows,
    the notices said)."""
    ledger = Ledger(tmp_path / "ledger.sqlite")
    room = Room("r", {"privacy": "family", "people": [11]}, lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"]),
                [Account("one", tmp_path / "cfg")], Chan(), tmp_path, ledger, FailureTable.load(table("failures.toml")),
                Cooldowns(tmp_path / "cooldowns.json"))
    (work := tmp_path / "rooms" / "r" / "work").mkdir(parents=True, exist_ok=True)
    plant(work)
    said = []

    async def post(*a, **k):
        said.append(a)
    me = SimpleNamespace(ledger=ledger, daemon=None, _post=post)
    files = asyncio.run(DiscordChannel.stage(me, room, SimpleNamespace(id=mid, attachments=[Attachment("notes.txt", data)])))
    rows = ledger._select("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", (str(mid),))
    return files, [(r["name"], r["state"]) for r in rows], said


def missing_and_told(files, rows, said):
    assert [f["ok"] for f in files] == [False] and "path" not in files[0]
    assert rows == [("notes.txt", "missing")]
    assert said == [("r", f"{words.NOT_DONE} {words.NOT_FETCHED.format(name='notes.txt')}", "notice", ["4411"])]


def test_w7_a_link_planted_at_the_rooms_inbox_never_takes_a_persons_file_out_of_the_rooms_folder(tmp_path):
    """T1, the judge's W7: `ln -s <a folder> inbox` in the room's work folder; the next message's file is not saved."""
    outside = outside_of(tmp_path)
    files, rows, said = staged(tmp_path, lambda work: (work / "inbox").symlink_to(outside))
    assert not landed(outside), f"a person's file landed outside the room's folder: {landed(outside)}"
    missing_and_told(files, rows, said)
    assert (tmp_path / "rooms" / "r" / "work" / "inbox").is_symlink()          # refused, never removed


def test_a_link_at_the_messages_own_folder_is_refused_too(tmp_path):
    """T2: the link one part deeper, at inbox/<message id>."""
    outside = outside_of(tmp_path)

    def plant(work):
        (work / "inbox").mkdir()
        (work / "inbox" / "4411").symlink_to(outside)
    files, rows, said = staged(tmp_path, plant)
    assert not landed(outside)
    missing_and_told(files, rows, said)


def test_a_link_at_the_files_own_name_leaves_its_target_as_it_was(tmp_path):
    """T3: a real inbox/<message id>, the link at the file's own name: the file it points at unchanged."""
    outside = outside_of(tmp_path)
    (target := outside / "kept.txt").write_bytes(b"the owner's own, longer than the person's file")

    def plant(work):
        (work / "inbox" / "4411").mkdir(parents=True)
        (work / "inbox" / "4411" / "notes.txt").symlink_to(target)
    files, rows, said = staged(tmp_path, plant)
    assert target.read_bytes() == b"the owner's own, longer than the person's file"
    missing_and_told(files, rows, said)
    assert (tmp_path / "rooms" / "r" / "work" / "inbox" / "4411" / "notes.txt").is_symlink()


def test_the_plain_road_stages_the_file_in_the_rooms_inbox(tmp_path):
    """T6's own guard: no link, the file lands where it always did."""
    files, rows, said = staged(tmp_path, lambda work: None)
    dest = tmp_path / "rooms" / "r" / "work" / "inbox" / "4411" / "notes.txt"
    assert dest.read_bytes() == b"a person's own file" and not said
    assert files[0]["ok"] and files[0]["path"] == str(dest) and rows == [("notes.txt", "staged")]
