"""Checks abilities.toml's [menu.*] family, what `yerk setup list`, `on NAME`, `off NAME` and /setup read (setup.menu): every
built ability in exactly one entry (core included) and no described one in any; each entry's keys of a known kind (its
needs typed, its allow tools ones the web plug-in serves, its requires naming entries with no cycle, its secret asks a key
or a file under secrets/, its job's command a yerk subcommand); and the family read by setup alone, so the "what can you
do" answer and `yerk abilities` are byte for byte what they were without it."""
import json
import re
import shlex
import tomllib
from pathlib import Path

import pytest

from yerk_ai import abilities, cli, config, memory, setup
from yerk_ai.config import REPO

GROUPS = {"reach", "mail", "media", "self", "core"}
KINDS = {"node": False, "chromium": False, "mac": False, "later": False, "private": False, "login": True, "key": True, "program": True}
SWITCHES = ("server", "allow", "ask", "yerkd", "job")


def doc() -> dict:
    return tomllib.loads((REPO / "abilities.toml").read_text())


def misplaced(d: dict) -> list[str]:
    """Each built ability in no [menu] entry or in more than one, each described one in any, by name."""
    seen: dict[str, list[str]] = {}
    for entry, e in d.get("menu", {}).items():
        for a in e.get("abilities", []):
            seen.setdefault(a, []).append(entry)
    out = []
    for name, ab in d["abilities"].items():
        where = seen.get(name, [])
        if ab.get("state", "built") == "built" and len(where) != 1:
            out.append(f"{name}: in {len(where)} entries ({', '.join(where) or 'none'})")
        elif ab.get("state", "built") == "described" and where:
            out.append(f"{name}: described, yet in {', '.join(where)}")
    out += [f"{a}: no ability of that name" for a in seen if a not in d["abilities"]]
    return out


def served() -> set[str]:
    """The tools plugins/web/lib/tools.mjs serves, by name."""
    text = (REPO / "plugins" / "web" / "lib" / "tools.mjs").read_text()
    return set(re.findall(r'^\s*name: "(\w+)",$', text, re.M))


def test_every_built_ability_sits_in_exactly_one_menu_entry_and_no_described_one_in_any():
    d = doc()
    assert len(d["menu"]) == 14 and "core" in d["menu"]
    assert misplaced(d) == []
    assert sum(len(e["abilities"]) for e in d["menu"].values()) == sum(a.get("state", "built") == "built" for a in d["abilities"].values())
    # a stand-in file: one built ability in no entry, one in two: both named
    bad = tomllib.loads((REPO / "abilities.toml").read_text())
    bad["menu"]["research"]["abilities"].remove("web-watch")
    bad["menu"]["email"]["abilities"].append("mail-watch")
    said = misplaced(bad)
    assert sorted(said) == ["mail-watch: in 2 entries (email, mail-watch)", "web-watch: in 0 entries (none)"]


def gone(was: dict[str, list[str]], now: dict[str, list[str]]) -> list[str]:
    """What `now` lost of the lists in `was`: each name no longer in its list, and each list whose names stand in another order."""
    out = []
    for entry, names in was.items():
        kept = [a for a in now.get(entry, []) if a in names]
        out += [f"{entry}: {a}" for a in names if a not in kept] or [f"{entry}: in another order"] * (kept != names)
    return out


def test_the_menus_lists_hold_the_names_they_had_on_one_line_in_the_same_order_through_both_readers():
    """Each [menu.*] list was one line until every list was written one name a line; what the two readers give did not change:
    setup.menu's lists, and abilities.manifest's entries those lists name. fixtures/menu.json is the lists as tomllib read them on
    one line, taken once from main at 0b0090c2: `git show 0b0090c2:abilities.toml | python -c 'import json, sys, tomllib;
    print(json.dumps({n: e["abilities"] for n, e in tomllib.loads(sys.stdin.read())["menu"].items()}, indent=1))'`. A name added
    since needs no line there; one dropped or moved fails here."""
    was = json.loads((REPO / "tests" / "fixtures" / "menu.json").read_text())
    now, tab = {n: e["abilities"] for n, e in setup.menu().items()}, abilities.manifest()
    assert (len(was), sum(map(len, was.values()))) == (13, 120)
    assert gone(was, now) == [] and gone(was, {n: [a for a in names if a in tab] for n, names in now.items()}) == []
    bad = {**now, "core": [a for a in now["core"] if a != "jobs"], "email": now["email"][::-1]}      # the check itself: one dropped, one turned round
    assert gone(was, bad) == ["email: in another order", "core: jobs"] and gone(was, {**now, "core": ["a-new-one", *now["core"]]}) == []


def test_each_of_the_menus_lists_is_written_one_name_a_line():
    """Two changes that each add an ability meet in this file only where their two names stand side by side, never on one long line."""
    text = (REPO / "abilities.toml").read_text()
    for name, e in doc()["menu"].items():
        block = text.split(f"\n[menu.{name}]\n", 1)[1].split("\n[", 1)[0] + "\n"
        assert "\nabilities = [\n" + "".join(f'  "{a}",\n' for a in e["abilities"]) + "]\n" in block, name


def test_each_entry_s_keys_are_of_a_known_kind_its_requires_make_no_cycle_and_its_job_is_a_yerk_subcommand():
    d, tools = doc(), served()
    assert {"web_fetch", "web_search", "web_research", "web_research_result", "web_image", "web_browser"} <= tools
    subs = next(a for a in cli.parser()._actions if a.dest == "cmd").choices
    menu = d["menu"]
    assert [n for n in menu if n != "core"] == setup.entries(setup.menu())
    for name, e in menu.items():
        assert e["group"] in GROUPS, name
        assert e["default"] in ("on", "off"), name
        assert len(e["what"]) <= 100, name
        for n in e["needs"]:
            kind, _, arg = str(n).partition(":")
            assert kind in KINDS and bool(arg) == KINDS[kind] and all(arg.split("|") if arg else [kind]), (name, n)
        assert set(e.get("allow", [])) <= tools, name
        assert all(r in menu and r != "core" for r in e.get("requires", [])), name
        for a in e.get("ask", []):
            assert set(a) <= {"field", "what", "secret", "key", "file"} and re.fullmatch(r"\w+", a["field"]), (name, a)
            if a["secret"]:
                assert bool(a.get("key")) != bool(a.get("file")), (name, a)
                assert a.get("key") or (a["file"].startswith("secrets/") and ".." not in a["file"]), (name, a)
        if "job" in e:
            words = shlex.split(e["job"]["command"])
            assert words[0] == "yerk" and words[1] in subs, name
            assert set(e["job"]) <= {"kind", "schedule", "tz", "room", "cap", "deliver", "command"}, name
        assert setup.switched(e) == any(k in e for k in SWITCHES)
    for name in menu:                                     # no cycle: each chain of requires ends
        chain, at = [name], name
        while menu[at].get("requires"):
            at = menu[at]["requires"][0]
            assert at not in chain, chain
            chain.append(at)
    # the shown ones, and the ones a switch turns on, as the brief has them
    assert [n for n in setup.entries(setup.menu()) if not setup.switched(menu[n])] == ["live-page", "desktop-browser", "texting", "documents", "self-upgrades"]


@pytest.fixture
def layer(tmp_path):
    import shutil
    shutil.copytree(config.EXAMPLE_PRIVATE, priv := tmp_path / "private")
    return priv, tmp_path / "state"


def answers(priv: Path, state: Path, capsys) -> tuple[str, str]:
    abilities._KEPT.clear()
    tab = abilities.manifest(state)
    said = abilities.brief(abilities.SELF, tab[abilities.SELF], tab, memory.settings(priv, state))
    assert cli.main(["abilities", "--private", str(priv), "--state", str(state)]) == 0
    return said, capsys.readouterr().out


def test_the_what_can_you_do_answer_and_yerk_abilities_are_byte_equal_with_the_menu_and_without_it(layer, tmp_path, monkeypatch, capsys):
    priv, state = layer
    assert "menu" in doc() and setup.menu()
    with_menu = answers(priv, state, capsys)
    text = (REPO / "abilities.toml").read_text()
    cut = text[:text.index("\n# [menu.*]")] + "\n"
    assert "[menu." not in cut and tomllib.loads(cut)["abilities"] == doc()["abilities"]
    (copy := tmp_path / "abilities.toml").write_text(cut)
    monkeypatch.setattr(abilities, "table", lambda name: copy if name == "abilities.toml" else config.table(name))
    without = answers(priv, state, capsys)
    assert with_menu == without and with_menu[1].count("\n") > 150
    abilities._KEPT.clear()
