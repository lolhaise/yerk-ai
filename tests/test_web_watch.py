"""`yerk web-watch`: a watch's line that runs the web plug-in's watch.mjs under node (plugins/web/lib/watch.mjs holds every
rule and has its own tests, plugins/web/test/watch.test.mjs). Here: the command hands every argument on in order, with
its environment, its stdout and its exit code untouched; with no node it says so in one line and exits 6; its help is
docs/commands.md's. A stand-in node, a temp tree, no network and no model."""
from __future__ import annotations

import asyncio
import shutil

import pytest

from yerk_ai import abilities, cli, mcp_server, owndocs
from yerk_ai.config import EXAMPLE_PRIVATE, REPO
from yerk_ai.daemon import Yerkd

ARGS = ["--show", "Has the example company shipped its widget?", "--site", "news.example.com", "-h", "--line=0.8",
        "--query", "example widget  shipped", "--days", "30", "--help", "--"]


def stand_in(tmp_path, body: str):
    """A folder holding one `node`: a shell script with `body`."""
    (bin_ := tmp_path / "bin").mkdir()
    (bin_ / "node").write_text("#!/bin/sh\n" + body)
    (bin_ / "node").chmod(0o755)
    return bin_


def test_yerk_web_watch_hands_every_argument_on_in_order_with_its_environment_stdout_and_exit_code(tmp_path, monkeypatch, capfd):
    bin_ = stand_in(tmp_path, 'for a in "$@"; do printf "%s\\n" "$a"; done\nprintf "job %s\\n" "$YERK_JOB"\necho "to stderr" >&2\nexit 7\n')
    monkeypatch.setenv("PATH", f"{bin_}:/usr/bin:/bin")
    monkeypatch.setenv("YERK_JOB", "example-watch")
    assert cli.main(["web-watch", *ARGS]) == 7
    out, err = capfd.readouterr()
    assert out.splitlines() == [str(REPO / "plugins" / "web" / "watch.mjs"), *ARGS, "job example-watch"]
    assert err == "to stderr\n"
    assert cli.main(["web-watch"]) == 7 and capfd.readouterr().out.splitlines() == [str(REPO / "plugins" / "web" / "watch.mjs"),
                                                                                  "job example-watch"]


def test_yerk_web_watch_with_no_node_on_the_path_says_so_in_one_line_and_exits_6(tmp_path, monkeypatch, capfd):
    (empty := tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert cli.main(["web-watch", "Has the example company shipped its widget?"]) == 6
    assert capfd.readouterr() == ("", "web-watch: no node on the PATH, so nothing was searched\n")


def test_yerk_web_watch_with_no_watch_mjs_beside_the_package_says_which_file_in_one_line_and_exits_6(tmp_path, monkeypatch, capfd):
    bin_ = stand_in(tmp_path, "echo ran\nexit 0\n")
    monkeypatch.setenv("PATH", f"{bin_}:/usr/bin:/bin")
    monkeypatch.setattr(cli, "__file__", str(tmp_path / "yerk_ai" / "cli.py"))
    assert cli.main(["web-watch", "Has the example company shipped its widget?"]) == 6
    assert capfd.readouterr() == ("", f"web-watch: no {tmp_path / 'plugins' / 'web' / 'watch.mjs'}, so nothing was searched\n")


@pytest.mark.skipif(shutil.which("node") is None, reason="no node on this PATH")
def test_yerk_web_watch_runs_the_plug_ins_own_watch_which_with_no_key_exits_5_and_searches_nothing(tmp_path, monkeypatch, capfd):
    for k, v in {"YERK_PRIVATE": tmp_path / "private", "YERK_STATE": tmp_path / "state", "YERK_WATCH_STATE": tmp_path / "watch"}.items():
        v.mkdir()
        monkeypatch.setenv(k, str(v))
    monkeypatch.setenv("YERK_JOB", "example-watch")
    assert cli.main(["web-watch", "Has the example company shipped its widget?"]) == 5
    assert capfd.readouterr() == ("", "web-watch: no Exa key (secrets/exa.key is not in the private folder), so nothing was searched.\n")


def test_yerk_web_watchs_help_is_in_docs_commands_md_as_yerk_docs_own_writes_it():
    block = ("### yerk web-watch QUESTION\n\n"
             "a watch's line: one yes or no question asked of the web by the web plug-in's watch.mjs under node, one paid search a run "
             "and no model, nothing printed until the answer is yes at or above its line, one line then and no search after (exit 6 "
             "with no node on the PATH or no such file)\n\n"
             "- `QUESTION`: the question in quotes, then any of --query TEXT, --site HOST (repeat for each), --days N (a page with no "
             "publish date is left out), --line P (above 0.5 and below 1, default 0.9) and --show (the reading once, by "
             "hand, nothing kept), each handed on untouched; --help for more\n")
    assert block in owndocs.commands()
    assert block in (REPO / "docs" / "commands.md").read_text()


# D8: the one place a room learns to pick this over a worker
WATCH_CLAUSE = "this room is told its output when there is any, at most `wakes` turns an hour, default 6)."
WEB_WATCH = ('A thing the web will say plainly one day ("tell me when X is announced") is such a watch, its line `yerk web-watch "Has X '
             'been announced?"`: each run is one paid search and no model, this room is told once when the answer turns yes and it then '
             'stops searching, so that is never an agent job.')


def test_the_schedule_tool_says_a_thing_the_web_will_say_is_a_web_watch_right_after_its_words_on_a_watch(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    tools = asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())
    said = " ".join(str(next(t for t in tools if t.name == "schedule").description).split())
    assert f"{WATCH_CLAUSE} {WEB_WATCH} An email this room sent whose answer" in said and said.count(WEB_WATCH) == 1   # a mail watch's, next


# D9: the ability, found by its own phrases; a page's changes and a mailbox stay their own described abilities
def test_the_web_watch_ability_is_found_by_its_own_phrases_and_watch_this_page_and_watch_my_email_still_find_theirs(tmp_path, capsys):
    y, tab = Yerkd(EXAMPLE_PRIVATE, tmp_path), abilities.manifest()
    assert tab["web-watch"]["state"] == "built" and tab["web-watch"]["asked_as"] == [
        "tell me when it is announced", "let me know when it launches", "watch the web for"]
    for phrase in tab["web-watch"]["asked_as"]:
        found = [e["key"] for e in abilities.asked(f"hey, {phrase}?", y.memory, tab)]
        assert "web-watch" in found and not {"page-watch", "mail-watch"} & set(found), (phrase, found)
    for phrase, name, state in (("watch this page", "page-watch", "described"), ("watch my email", "mail-watch", "built")):
        found = [e["key"] for e in abilities.asked(f"hey, {phrase}?", y.memory, tab)]
        assert name in found and "web-watch" not in found and tab[name]["state"] == state, (phrase, found)   # mail-watch: built since
    assert cli.main(["explain", "web-watch", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines()[1] == tab["web-watch"]["what"]
