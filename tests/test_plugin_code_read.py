"""Checks that a room whose privacy level is owner can read each plug-in's code, the checkout its rooms run, with Claude Code's Read, Grep and
Glob tools, and that no other room can. A plug-in is an add-on whose code is a local git repository of its own (needs.plugins). The case behind
it (need 152): a room asked to check a plug-in worker's claim about the code its rooms run Grepped that checkout, Claude Code refused the read,
and the only copy open to it was the worker's own worktree. The daemon writes one rule per checkout into every owner room's settings, never as
an --add-dir, and the mechanics' code line says a plug-in's checkout is open and where a `worker` report names it, so every owner room checks
a claim about a plug-in the same way."""
import json
import shutil
import subprocess
from pathlib import Path

from test_trusted_room import TOOLS, covered, layout
from test_worker_folder_read import reads

from yerk_ai import abilities, addons, context, hooks, shape, workers
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, budgets
from yerk_ai.daemon import Yerkd

WID = "4f2a91"                                     # a placeholder worker id
FILES = ("server.mjs", "lib/gate.mjs", "test/run.mjs", "README.md")
ID = ("-c", "user.name=Example Builder", "-c", "user.email=builder-placeholder", "-c", "commit.gpgsign=false")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def plugin(at: Path) -> Path:
    """A plug-in kept in a git repository of its own, on main: its server and the files beside it."""
    for f in FILES:
        (at / f).parent.mkdir(parents=True, exist_ok=True)
        (at / f).write_text("export const gate = 'the page marks';\n")
    git(at, "init", "-q", "-b", "main")
    git(at, "add", ".")
    git(at, *ID, "commit", "-q", "-m", "baseline")
    return at


def attach(y: Yerkd, room: str, *servers: Path, name: str = "example-plugin") -> None:
    """`room` runs each server file as an mcp server, beside Yerk's own web plug-in (in Yerk's checkout, so never a plug-in
    repository of its own)."""
    y.room_confs[room]["mcp"] = {**{f"{name}-{i}" if i else name: {"type": "stdio", "command": "/usr/bin/node", "args": [str(s)]}
                                    for i, s in enumerate(servers)},
                                 "web": {"type": "stdio", "command": "/usr/bin/node", "args": [str(REPO / "plugins" / "web" / "server.mjs")]}}


def test_an_owner_rooms_read_grep_and_glob_reach_each_plugins_checkout_that_its_rooms_run(tmp_path, monkeypatch):
    """The wall: an owner room's rules opened Yerk's own checkout and each worker's folder, so a worker's worktree of a
    plug-in was open and the plug-in's own checkout, the code its rooms run, was not: a Grep there was refused. Every owner
    room now carries one Read rule on each plug-in's checkout, with a shell or without and sealed or not, whether it runs
    that plug-in itself or relays a worker's claim about it: a Grep or a Glob rooted at the checkout and every file in it
    reached, never an --add-dir or a line of the shell's sandbox, and the secrets' denies as they were (deny beats allow)."""
    home, private, state = layout(tmp_path, monkeypatch)
    rooms = private / "rooms.toml"
    rooms.write_text(rooms.read_text().replace("[rooms.example-quiet]\n", "[rooms.example-quiet]\nsealed = true\n", 1))
    y = Yerkd(private, state)
    p = plugin(home / ".local" / "share" / "example-plugin").resolve()
    wt = y.workers.conf.root / WID / "example-plugin-wt"
    wt.parent.mkdir(parents=True)
    git(p, "worktree", "add", "-q", str(wt), "-b", "need-example-1", "main")
    attach(y, "work-room", p / "server.mjs")
    rule = f"Read(/{p}/**)"
    assert y.plugin_reads() == [rule] and y.reader("example-quiet").sealed
    for name in ("work-room", "example-room", "example-quiet"):
        spec = y.spec_for(name)
        perms, code = spec.settings["permissions"], y.code_reads()
        assert perms["allow"][1:2 + len(code)] == [*code, rule], name             # beside Yerk's own checkout
        assert reads(p, perms["allow"]) and all(reads(p / f, perms["allow"]) for f in FILES), name
        assert not any(reads(p / f, [r for r in perms["allow"] if r != rule]) for f in FILES), name   # no rule before it did
        assert reads((wt / "server.mjs").resolve(), perms["allow"]), name         # the worker's own copy, open as before
        assert not any(d.is_relative_to(p) or p.is_relative_to(d) for d in spec.add_dirs), name
        assert perms["deny"] == [*y.never_read(), *y.sign_ins(name)] and "blockReadsOutsideWorkingDirectories" not in perms, name
    box = y.spec_for("work-room").settings["sandbox"]                             # the shell room's sandbox: nothing of it
    assert box["enabled"] is True and str(p) not in json.dumps(box)


def test_a_secret_file_inside_a_plugins_checkout_stays_denied(tmp_path, monkeypatch):
    """A key file yerkd.toml names inside the plug-in's checkout keeps its deny, which beats the checkout's allow."""
    home, private, state = layout(tmp_path, monkeypatch)
    p = plugin(home / ".local" / "share" / "example-plugin").resolve()
    (private / "yerkd.toml").write_text((private / "yerkd.toml").read_text() + f'\n[example]\nkey_file = "{p / "example.key"}"\n')
    y = Yerkd(private, state)
    attach(y, "example-room", p / "server.mjs")
    perms = y.spec_for("example-room").settings["permissions"]
    assert f"Read(/{p}/**)" in perms["allow"] and f"Read(/{p / 'example.key'})" in perms["deny"]


def test_a_room_whose_privacy_is_not_owner_never_reads_a_plugins_checkout(tmp_path, monkeypatch):
    """A room with people, its shell trusted or no shell at all, keeps to its own folders even when it runs the plug-in
    itself: the checkout is an owner room's, as Yerk's own is, and a trusted room's wall keeps its shell off it too."""
    for sub, mom in (("trusted", f'shell = "trusted"\ntools = {TOOLS}\n'), ("no-shell", "")):
        home, private, state = layout(tmp_path / sub, monkeypatch, mom=mom)
        y = Yerkd(private, state)
        p = plugin(home / ".local" / "share" / "example-plugin").resolve()
        attach(y, "family-room", p / "server.mjs")
        assert y.plugin_reads() == [f"Read(/{p}/**)"], sub
        spec = y.spec_for("family-room")
        perms = spec.settings["permissions"]
        assert not reads(p, perms["allow"]) and not any(reads(p / f, perms["allow"]) for f in FILES), sub
        assert not set(y.plugin_reads()) & set(perms["allow"]) and perms["blockReadsOutsideWorkingDirectories"] is True, sub
        if sub == "trusted":
            assert covered(p / "server.mjs", spec.settings["sandbox"]["filesystem"]["denyRead"]), sub
        assert set(y.plugin_reads()) <= set(y.spec_for("work-room").settings["permissions"]["allow"]), sub   # the owner's room beside it


def test_only_a_plugin_kept_in_a_git_repository_of_its_own_opens_a_rule_one_for_each(tmp_path, monkeypatch):
    """Yerk's own web plug-in is in the checkout that runs, which code_reads opens; a server file in a folder git does not
    keep, or a server named by its command alone, is no plug-in. Two rooms running one repository give it one rule, and
    two plug-ins one each."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    loose = home / "loose"
    loose.mkdir()
    (loose / "server.mjs").write_text("export const x = 1;\n")
    attach(y, "example-room", loose / "server.mjs")
    y.room_confs["work-room"]["mcp"] = {"named": {"type": "stdio", "command": "npx", "args": ["example-server"]}}
    assert y.plugin_reads() == []
    one, two = plugin(home / "plugins" / "one").resolve(), plugin(home / "plugins" / "two").resolve()
    attach(y, "example-room", one / "server.mjs", two / "lib" / "gate.mjs")
    attach(y, "work-room", one / "server.mjs")
    assert y.plugin_reads() == [f"Read(/{one}/**)", f"Read(/{two}/**)"]


def test_a_checkout_that_holds_the_private_or_the_state_folder_is_opened_around_them_and_one_inside_them_nowhere(tmp_path, monkeypatch):
    """A plug-in kept in a repository that also holds the private or the state folder is opened around them, each other entry
    by a rule of its own, never the private or the state folder (every room's layer and memory, the ledger, each room's token);
    a checkout inside one of them is opened nowhere, but an add-on `yerk add` keeps under the state folder's addons/, whole;
    and a checkout that is or holds the home folder is opened nowhere."""
    code = plugin(tmp_path / "example-plugin")
    private, state = code / "private", code / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    state.mkdir()
    y = Yerkd(private, state)
    attach(y, "example-room", code / "server.mjs")
    rules = y.plugin_reads()
    assert rules == y.spec_for("example-room").settings["permissions"]["allow"][1 + len(y.code_reads()):1 + len(y.code_reads()) + len(rules)]
    assert f"Read(/{(code / 'README.md').resolve()})" in rules and f"Read(/{(code / 'lib').resolve()}/**)" in rules
    for f in FILES:
        assert reads((code / f).resolve(), rules), f
    for p in (private / "rooms.toml", private / "memory" / "pinned.md", state / "secrets" / "yerk-http.secret", state / "rooms" / "example-room"):
        assert not reads(p.resolve(), rules), p
    inside = [plugin(private / "kept"), plugin(state / "rooms" / "kept")]
    added = plugin(state / addons.DIR / "example-addon").resolve()
    attach(y, "example-room", *(t / "server.mjs" for t in (*inside, added)))
    assert y.plugin_reads() == [f"Read(/{added}/**)"]
    monkeypatch.setenv("HOME", str(code / "home"))                                 # a checkout that holds the home folder
    attach(y, "example-room", code / "server.mjs")
    assert y.plugin_reads() == []


def test_the_checkout_a_worker_report_names_for_a_plugin_branch_is_the_one_the_rule_opens(tmp_path, monkeypatch):
    """The mechanics send a room to the `repo` the `worker` report gives a branch: for a plug-in's worktree that is the
    plug-in's own checkout, the code its rooms run, and the rule opens exactly it, so the claim is read where it runs."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    p = plugin(home / ".local" / "share" / "example-plugin").resolve()
    wt = y.workers.conf.root / WID / "example-plugin-wt"
    wt.parent.mkdir(parents=True)
    git(p, "worktree", "add", "-q", str(wt), "-b", "need-example-1", "main")
    attach(y, "example-room", p / "server.mjs")
    told = workers.branch(wt)
    allow = y.spec_for("example-room").settings["permissions"]["allow"]
    assert Path(told["repo"]).resolve() == p and told["base"] == "main" and told["on_base"] is True
    assert reads(Path(told["repo"]).resolve(), allow) and reads(Path(told["repo"]).resolve() / "lib" / "gate.mjs", allow)


def test_every_room_is_told_a_plugins_checkout_is_open_in_the_mechanics():
    """A rule is no use to a room that does not know it: the code line says a plug-in's code is the checkout its rooms run,
    where the `worker` report names it, and that it is open to an owner room's Read and Grep, inside the mechanics' budget
    and the rule-shape check; the line's older clauses stay."""
    text = context.MECHANICS.read_text()
    line = next(x for x in text.splitlines() if context.CODE in x)
    assert all(w in line for w in ("a plug-in's is the checkout its rooms run", "a branch's `repo` in `worker` report", "Read and Grep",
                                   "how Yerk or a plug-in does a thing", "worker's claim about Yerk or its change", "since"))
    assert shape.offenses(line) == [] and line.replace(context.CODE, str(REPO)) in context.mechanics().splitlines()
    assert context.chars(text.strip().replace(context.CODE, "x" * 130)) <= budgets()["session_start"]["appended"]["mechanics"]


def test_a_room_asked_whether_it_can_read_a_plugins_code_answers_from_the_entry(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can you read the plug-in's code and see whether that change is on the plug-in's main?", y.memory)
    assert [e["key"] for e in found] == ["plugin-code"] and "Read, Grep and Glob" in found[0]["text"]
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
