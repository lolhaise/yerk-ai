"""Checks that every room reads Yerk AI's own docs (docs.own): a room whose privacy is not owner, asked how Yerk is built and
what each of its tools is for, found no Yerk docs in its own folders, and the checkout that holds them is open to owner rooms
only. yerkd now copies the public docs of the checkout that runs into the docs root at its start, byte for byte beside a
sidecar of class shared, so recall and read_memory reach them from a room of any privacy, a sealed room's Read rule opens
them beside the Claude docs, and the mechanics say where they are."""
import asyncio
import shutil
import subprocess
import types
from pathlib import Path

from test_trusted_room import layout
from test_worktree_read import reaches

from yerk_ai import abilities, context, daemon, docs, hooks, memindex, memory, shape
from yerk_ai.config import REPO
from yerk_ai.daemon import Yerkd

CHANGE = "### example-kettle (the example kettle says when it boils)\n\n- A placeholder line on the kettle.\n"     # a change's own file
PAGE = "The relay checklist names each step the example relay takes, in order.\n"     # a placeholder line on a placeholder page
MINE = ["README.md", "CHANGELOG.md", "changes/README.md", "changes/example-kettle.md", "docs/GUIDE.md", "docs/tools.md", "pkg/README.md", "pkg/inner/README.md"]      # checkout's pages


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def checkout(root: Path) -> Path:
    """A placeholder checkout git keeps: the pages OWN names, beside what is no doc of Yerk's (code, a page no pattern names, a
    tool's cache, a private layer's file, a page git does not keep) and a folder that is a link out of the tree."""
    files = {"pyproject.toml": "[project]\nname = \"example\"\n", "README.md": "# Example\n\nAn example front page.\n",
             "CHANGELOG.md": "# Changelog\n\n- an example change\n", "changes/README.md": "# changes\n\nThe example folder.\n",
             "changes/example-kettle.md": CHANGE, "docs/GUIDE.md": f"# Guide\n\n## Relays\n\n{PAGE}",
             "docs/tools.md": "# Tools\n\n## example_tool\n\nAn example tool's description.\n", "pkg/README.md": "# pkg\n\nThe example package.\n",
             "pkg/inner/README.md": "# inner\n", "pkg/code.py": "x = 1\n", "notes.md": "# a page no pattern names\n",
             ".cache/README.md": "# a tool's cache\n", "examples/private/persona.md": "# an example persona\n"}
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (outside := root.parent / "outside").mkdir()
    (outside / "README.md").write_text("# outside the checkout\n")
    (root / "linked").symlink_to(outside)
    git(root, "init", "-q")
    git(root, "add", "-A")
    (root / "scratch").mkdir()                      # after the add: a page the pattern names that git does not keep
    (root / "scratch" / "README.md").write_text("# a scratch page\n")
    return root


def test_the_checkouts_docs_are_copied_byte_for_byte_each_beside_a_shared_sidecar(tmp_path):
    repo, state = checkout(tmp_path / "repo"), tmp_path / "state"
    got, mine = docs.own(state, repo), MINE
    assert sorted(got["written"]) == sorted(mine) and got["same"] == got["removed"] == []
    folder = docs.root(state) / docs.YERK
    for name in mine:
        assert (folder / name).read_bytes() == (repo / name).read_bytes(), name
        assert (folder / f"{name}.class").read_text() == "shared\n" and memory.file_class(folder / name) == ("shared", ""), name
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.md")) == sorted(mine)   # no code, cache, link or scratch
    assert docs.own(state, repo) == {"written": [], "same": mine, "removed": []}
    (repo / "docs" / "GUIDE.md").write_text("# Guide\n\nA changed page.\n")
    (repo / "pkg" / "inner" / "README.md").unlink()
    again = docs.own(state, repo)
    assert again["written"] == ["docs/GUIDE.md"] and again["removed"] == ["pkg/inner/README.md"]
    assert (folder / "docs" / "GUIDE.md").read_text() == "# Guide\n\nA changed page.\n"
    assert not (folder / "pkg" / "inner" / "README.md").exists() and not (folder / "pkg" / "inner" / "README.md.class").exists()
    (repo / "pyproject.toml").unlink()                       # no checkout (a package in site-packages): nothing of its neighbours
    assert sorted(docs.own(state, repo)["removed"]) == sorted(set(mine) - {"pkg/inner/README.md"}) and not list(folder.rglob("*"))


def test_only_a_page_git_keeps_is_copied_and_never_one_in_the_private_or_the_state_folder(tmp_path):
    """A page of the checkout git does not keep (a scratch copy) is none, and a checkout holding the private and the state folder
    (a clone run on its example layer) has nothing copied from inside either, git keeping the page there or not, so no room reads
    a private file through the copy; without them kept out the same pages are copied, so the keeping out is what holds them. A
    tree git does not keep is no checkout: the copy is emptied."""
    repo = checkout(tmp_path / "repo")
    private, state, theirs = repo / "private", repo / "state", ["private/README.md", "private/memory/README.md", "state/notes/README.md"]
    for name in theirs:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("# a placeholder page of the install's own\n")
    git(repo, "add", "private", "state")
    got = docs.own(state, repo, private)
    assert sorted(got["written"]) == sorted(MINE) and not [p for p in (docs.root(state) / docs.YERK).rglob("*") if "scratch" in p.parts]
    assert sorted(docs.own(tmp_path / "elsewhere", repo)["written"]) == sorted([*MINE, *theirs])      # nothing kept out: theirs too
    shutil.rmtree(repo / ".git")
    assert sorted(docs.own(state, repo, private)["removed"]) == sorted(MINE) and not list((docs.root(state) / docs.YERK).rglob("*"))


def test_the_real_checkout_gives_the_front_page_the_guide_and_the_tools_page(tmp_path):
    """The pages a room asked how Yerk is built reads first are in the copy of this checkout, as the checkout has them."""
    got = docs.own(tmp_path)
    for name in ("README.md", "docs/HOW-IT-WORKS.md", "docs/GUIDE.md", "docs/tools.md", "docs/STATUS.md", "CHANGELOG.md", "changes/README.md", "yerk_ai/README.md"):
        assert name in got["written"] and (docs.root(tmp_path) / docs.YERK / name).read_bytes() == (REPO / name).read_bytes(), name
    assert not [n for n in got["written"] if not n.endswith(".md") or n.startswith(("examples/private", "."))]
    folder = docs.root(tmp_path) / docs.YERK          # a page opening with front matter would be read by it, never by its sidecar
    assert [n for n in got["written"] if memory.file_class(folder / n) != ("shared", "")] == []


def test_a_person_rooms_read_memory_and_recall_reach_yerks_own_docs(tmp_path, monkeypatch):
    """The wall: a room whose privacy is not owner keeps its Read and Grep to its own folders, the checkout is open to owner
    rooms only, and the docs root held no Yerk docs, so read_memory found none. After the copy, its read_memory reads a page
    on the checkout's own line and its own recall finds it; an owner room's recall puts the owner's note above it."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    perms, reader = y.spec_for("family-room").settings["permissions"], y.reader("family-room")
    assert not any(reaches((REPO / "docs" / "GUIDE.md").resolve(), [r]) for r in perms["allow"]) and not set(y.code_reads()) & set(perms["allow"])
    assert not memory.read(y.memory, "docs/yerk/docs/GUIDE.md", reader=reader)["ok"]                    # the wall: no copy
    repo = checkout(tmp_path / "repo")
    docs.own(state, repo)
    n = (repo / "docs" / "GUIDE.md").read_text().splitlines().index(PAGE.strip()) + 1
    got = asyncio.run(y.tool_read_memory("family-room", f"docs/yerk/docs/GUIDE.md:{n}", 1, 1))
    assert got["ok"] and got["text"] == PAGE.strip()
    (private / "memory" / "garden.md").write_text("# Garden\n\nThe relay checklist for the example garden hangs by the gate.\n")
    memindex.Index(y.memory.index_db, y.memory.scope).sync()
    monkeypatch.setattr(memory, "meaning", lambda s, q, **wait: ("off", []))
    theirs = [h["cite"] for h in asyncio.run(y.tool_recall("family-room", "relay checklist", 6))["hits"]]
    assert [c for c in theirs if c.startswith("docs/yerk/docs/GUIDE.md:")] and not [c for c in theirs if "garden" in c]
    ours = [h["cite"].rpartition(":")[0] for h in asyncio.run(y.tool_recall("example-room", "relay checklist", 6))["hits"]]
    assert ours.index("memory/garden.md") < ours.index("docs/yerk/docs/GUIDE.md")
    named, _, past, _ = y.recall_for("family-room", "what does the relay checklist say?")
    assert not [h for h in [*named, *past] if str(h.get("cite", "")).startswith("docs/")]           # never handed per message


def test_a_rooms_read_memory_and_recall_reach_a_changes_own_file_as_they_reach_the_changelog(tmp_path, monkeypatch):
    """A change's record is a file under changes/ until it is gathered into CHANGELOG.md, so a room asked what is new reads both the
    same way, at once; after the gathering the file's copy goes and its block is in the changelog's copy, found there."""
    home, private, state = layout(tmp_path, monkeypatch)
    y, repo = Yerkd(private, state), checkout(tmp_path / "repo")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 2026-01-03\n\n### example-lamp (the example lamp dims)\n\n- A placeholder line on the lamp.\n")
    monkeypatch.setattr(memory, "meaning", lambda s, q, **wait: ("off", []))

    def found(room: str, asked: str) -> list[str]:
        memindex.Index(y.memory.index_db, y.memory.scope).sync()
        return [h["cite"].rpartition(":")[0] for h in asyncio.run(y.tool_recall(room, asked, 6))["hits"]]
    docs.own(state, repo)
    for room in ("family-room", "example-room"):
        assert "docs/yerk/changes/example-kettle.md" in found(room, "example kettle boils") and "docs/yerk/CHANGELOG.md" in found(room, "example lamp dims"), room
        for page in ("changes/example-kettle.md", "CHANGELOG.md"):
            got = asyncio.run(y.tool_read_memory(room, f"docs/yerk/{page}", 1, 20))
            assert got["ok"] and got["text"].rstrip() == (repo / page).read_text().rstrip(), (room, page)
    (repo / "CHANGELOG.md").write_text((repo / "CHANGELOG.md").read_text().replace("## 2026-01-03", f"## 2026-01-04\n\n{CHANGE}\n## 2026-01-03"))
    (repo / "changes" / "example-kettle.md").unlink()
    assert docs.own(state, repo)["removed"] == ["changes/example-kettle.md"]
    for room in ("family-room", "example-room"):
        assert (hits := found(room, "example kettle boils")) and "docs/yerk/CHANGELOG.md" in hits and not [c for c in hits if "/changes/example" in c], room


def test_an_owner_rooms_and_a_sealed_rooms_read_rules_reach_the_copy(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch)
    block = (private / "rooms.toml").read_text().split("[rooms.example-room]\n", 1)[1].split("\n[rooms.", 1)[0]
    with (private / "rooms.toml").open("a") as f:
        f.write(f"\n[rooms.sealed-room]\n{block.replace('CHANNEL_ID', 'SEALED_ID')}sealed = true\n")
    y = Yerkd(private, state)
    docs.own(state, checkout(tmp_path / "repo"))
    page = (docs.root(state) / docs.YERK / "docs" / "GUIDE.md").resolve()
    for name in ("example-room", "work-room", "sealed-room"):
        assert reaches(page, y.spec_for(name).settings["permissions"]["allow"]), name
    assert not reaches((docs.root(state) / "shape" / "example-room.md").resolve(), y.docs_reads("sealed-room"))


def test_every_room_is_told_where_yerks_own_docs_are_in_the_mechanics(tmp_path, monkeypatch):
    line = next(x for x in context.MECHANICS.read_text().splitlines() if "`doctor.json`" in x)
    assert all(w in line for w in ("On Yerk, the harness or your rules", "`docs/yerk/`", "Yerk's own docs as the checkout that runs has them",
                                   "`read_memory` reads the docs in every room", "a sealed room's: the Claude docs and Yerk's"))
    assert shape.offenses(line) == [] and line in context.mechanics().splitlines()
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    docs.own(state, checkout(tmp_path / "repo"))
    for name in ("work-room", "example-room", "family-room"):
        there = Path(str(y.spec_for(name).cwd).rpartition("/rooms/")[0])       # the line's way, from the room's own work folder
        assert (there / "docs" / "yerk" / "README.md").read_text() == "# Example\n\nAn example front page.\n", name


def test_yerkd_copies_them_at_its_start_and_a_copy_that_fails_never_stops_it(tmp_path, monkeypatch):
    private, state = tmp_path / "private", tmp_path / "state"
    monkeypatch.setattr(daemon, "claim", lambda state: 0)
    monkeypatch.setattr(daemon, "Yerkd", lambda *a, **k: types.SimpleNamespace(run_discord=lambda: None))
    monkeypatch.setattr(daemon.asyncio, "run", lambda c: None)
    assert daemon.main(["--private", str(private), "--state", str(state)]) == 0
    assert (docs.root(state) / docs.YERK / "README.md").read_bytes() == (REPO / "README.md").read_bytes()
    (blocked := tmp_path / "blocked").mkdir()
    (blocked / "docs").write_text("a file where the docs root goes\n")
    assert docs.start(blocked, private).startswith("docs: Yerk's own docs not copied, NotADirectoryError: ")
    (docs.root(state) / docs.YERK / "README.md.class").write_bytes(b"\xff\n")              # a sidecar that is no text
    assert docs.start(state, private).startswith("docs: Yerk's own docs not copied, UnicodeDecodeError: ")


def test_a_room_asked_where_yerks_own_docs_are_answers_from_the_entry(tmp_path):
    y = Yerkd(REPO / "examples" / "private", tmp_path)
    found = abilities.asked("where are yerk's own docs kept?", y.memory)
    assert [e["key"] for e in found] == ["yerk-docs"] and "docs/yerk/" in found[0]["text"] and "a person's room" in found[0]["text"]
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
