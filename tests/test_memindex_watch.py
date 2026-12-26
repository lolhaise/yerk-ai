"""Checks yerk-index, the program that keeps the memory's search index, between its passes: it sleeps on a folder watch
instead of walking the tree on a timer, and a pass costs one stat per file and no stat per path for the mention check."""
import base64
import ctypes
import errno
import json
import logging
import os
import shutil
import signal
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from yerk_ai import memindex, memory, mentions
from yerk_ai.config import EXAMPLE_PRIVATE, INDEX_HEADER, REPO


def tree(tmp_path: Path) -> memory.Settings:
    private = tmp_path / "private"
    (private / "memory" / "daily").mkdir(parents=True)
    (private / "memory" / "daily" / "2026-01-05.md").write_text("# 2026-01-05\n\n- 09:00 a person: tea at nine\n")
    (private / "memory" / "pinned.md").write_text("# Pinned\n\nA person prefers tea in the morning.\n")
    (private / "yerkd.toml").write_text('[memory]\ntimezone = "UTC"\n')
    return memory.settings(private, tmp_path / "state")


def synced(s: memory.Settings) -> str | None:
    try:
        conn = memindex.connect(s.index_db, readonly=True)
    except FileNotFoundError:
        return None
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'synced'").fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return str(row[0]) if row else None


def searchable(s: memory.Settings, word: str, limit: float = 10.0, found: bool = True) -> float:
    """Seconds until the index answers `word` (or, found=False, stops answering it); limit + 1 when it never does."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        conn = memindex.connect(s.index_db, readonly=True)
        try:
            if bool(memindex.search(conn, word)) == found:
                return time.monotonic() - t0
        finally:
            conn.close()
        time.sleep(0.02)
    return limit + 1


def embedded(s: memory.Settings, served: int) -> bool:
    """Whether every chunk and line the index holds has its vector, and the running store (`served`, its count, read first) holds
    every vector kept. Until then a search by meaning may find nothing: the nearest it has can all be of text no file holds now."""
    conn = memindex.connect(s.index_db, readonly=True)
    try:
        owed, kept = conn.execute("SELECT (SELECT count(*) FROM (SELECT sha FROM chunks UNION SELECT sha FROM units) WHERE sha NOT IN "
                                  "(SELECT sha FROM vectors)), (SELECT count(*) FROM vectors)").fetchone()
    finally:
        conn.close()
    return not owed and served == kept


def test_an_idle_index_makes_no_pass_and_a_change_is_searchable_inside_one_interval(tmp_path):
    s = tree(tmp_path)
    env = {k: v for k, v in os.environ.items() if k not in ("YERK_PRIVATE", "YERK_STATE")}
    p = subprocess.Popen([sys.executable, "-m", "yerk_ai.memindex", "--private", str(s.root.parent), "--state",
                          str(tmp_path / "state"), "--interval", "0.3"], cwd=REPO, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        # nothing to do: the time of the last pass holds still for more than twice --interval
        end = time.monotonic() + 30
        last, since = synced(s), time.monotonic()
        while time.monotonic() - since < 0.8:
            assert time.monotonic() < end, "yerk-index keeps walking the tree with nothing to do"
            time.sleep(0.05)
            now = synced(s)
            if now is None or now != last:
                last, since = now, time.monotonic()
        # a line appended to a day log wakes it: searchable at once, where with no watch it would wait a minute (BACKSTOP)
        with (s.root / "daily" / "2026-01-05.md").open("a") as f:
            f.write("- 09:02 a person: the zebrafinch nests by the window\n")
        assert searchable(s, "zebrafinch") < 0.8
        # a file in a folder made after the start: the folder's event, then one more walk of it
        (s.root / "topics").mkdir()
        (s.root / "topics" / "birds.md").write_text("# Birds\n\nThe quetzal is green.\n")
        assert searchable(s, "quetzal") < 3.0
        (s.root / "pinned.md").unlink()
        assert searchable(s, "morning", found=False) < 3.0      # a deleted file leaves the index too
    finally:
        p.send_signal(signal.SIGTERM)
        t0 = time.monotonic()
        rc = p.wait(timeout=15)
    assert rc == 0 and time.monotonic() - t0 < 3                # the watch never holds up a stop


def test_a_running_index_names_a_token_of_its_own_in_index_json_and_answers_no_search_without_it(tmp_path):
    # the real program: each run makes its token, names it beside its port (0600) and refuses whoever does not send it
    s, seen = tree(tmp_path), []
    env = {k: v for k, v in os.environ.items() if k not in ("YERK_PRIVATE", "YERK_STATE")}
    for _ in range(2):
        s.index_status.unlink(missing_ok=True)
        p = subprocess.Popen([sys.executable, "-m", "yerk_ai.memindex", "--private", str(s.root.parent), "--state", str(tmp_path / "state"),
                              "--interval", "1"], cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end, st = time.monotonic() + 30, {}
            while not st.get("port") and time.monotonic() < end:
                time.sleep(0.05)
                st = memory.index_status(s)
            assert len(st["token"]) >= 24 and oct(s.index_status.stat().st_mode & 0o777) == "0o600"

            def ask(headers: dict) -> int:
                req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/search", data=b'{"query": "tea", "pool": 5}', headers=headers)
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status
                except urllib.error.HTTPError as e:
                    return e.code
            assert ask({}) == 401 and ask({INDEX_HEADER: "x" * len(st["token"])}) == 401 and ask({INDEX_HEADER: st["token"]}) == 200
            seen.append(st["token"])
        finally:
            p.send_signal(signal.SIGTERM)
            p.wait(timeout=15)
    assert seen[0] != seen[1]                                   # a run's own


# yerk-index, its embeddings asked of a server of the test's own in the provider's place: the program as `-m yerk_ai.memindex` runs it
ELSEWHERE = """import sys
from yerk_ai import embeddings, memindex
init = embeddings.Embedder.__init__
init.__defaults__ = (*init.__defaults__[:-1], sys.argv.pop(1))
sys.exit(memindex.main(sys.argv[1:]))"""


class Provider(BaseHTTPRequestHandler):
    """The embeddings provider's answer: 256 made-up numbers a text."""
    def log_message(self, *a) -> None:
        pass

    def do_POST(self) -> None:
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["input"]
        rows = [{"index": i, "embedding": base64.b64encode(struct.pack("<256f", *(1.0 + (len(t) * n) % 7 for n in range(256)))).decode()}
                for i, t in enumerate(asked)]
        body = json.dumps({"data": rows, "usage": {"total_tokens": 1}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_the_running_index_loads_no_module_of_the_package_but_those_a_deploy_reads_to_leave_it_up(tmp_path):
    """A deploy leaves the index running when nothing it runs on moved (memindex.runs_on), so it outlives the checkout it began
    on: a module it loaded later would be a newer commit's, and one that runs_on does not read could move unseen. The real
    program over a start, passes with a card, a moved card, a dated line and the curated file in them, and searches by meaning,
    every import it makes said by the interpreter itself."""
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "yerkd.toml").write_text('[memory]\ntimezone = "UTC"\ncurated = ["pinned.md"]\n')
    (private / "secrets").mkdir()
    (private / "secrets" / "openai.key").write_text("made-up\n")
    s = memory.settings(private, state)
    (srv := HTTPServer(("127.0.0.1", 0), Provider)).timeout = 0.5
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    env = {k: v for k, v in os.environ.items() if k not in ("YERK_PRIVATE", "YERK_STATE")}
    with open(tmp_path / "imports", "w") as said:
        p = subprocess.Popen([sys.executable, "-X", "importtime", "-c", ELSEWHERE, f"http://127.0.0.1:{srv.server_port}/", "--private", str(private),
                              "--state", str(state), "--interval", "0.2"], cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=said)

    def until(what):
        end = time.monotonic() + 30
        while time.monotonic() < end:
            if got := what(memory.index_status(s)):
                return got
            time.sleep(0.02)
        raise AssertionError((tmp_path / "imports").read_text()[-2000:])

    def ask(st: dict, path: str, body: bytes | None = None) -> dict:
        req = urllib.request.Request(f"http://127.0.0.1:{st['port']}{path}", data=body, headers={INDEX_HEADER: st["token"]})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    try:
        st = until(lambda st: st if st.get("port") else None)
        until(lambda _: ask(st, "/status")["vectors"])                # the backfill, asked of the provider
        facts = private / "memory" / "facts"
        facts.mkdir()
        (facts / "ada-example.md").write_text("---\nclass: shared\naka: Ada\n---\n# Ada Example\n\n- Ada: keeps the spare key\n"
                                              "- Her lease ends (example-room, 2026-01-07 09:00:00+00:00) [due 2099-02-01] [m:m-8]\n")
        (facts / "old-name.md").write_text("# moved to: Ada Example\n")
        with (private / "memory" / "daily" / "2026-01-07.md").open("a") as f:
            f.write(memory.format_line(datetime(2026, 1, 7, 9, tzinfo=timezone.utc), "example-room", "example-room", memory.NOTE, "",
                                       "The quetzal goes back [due 2099-01-05]", "private", "m-9.d0123abcd") + "\n")
        (private / "memory" / "pinned.md").write_text("# Pinned\n\nTea in the morning.\n")
        (private / "memory" / "birds.md").write_text("# Birds\n\nThe zebrafinch nests by the window.\n")
        assert searchable(s, "quetzal") < 10 and searchable(s, "zebrafinch") < 10
        until(lambda _: "old name" in json.loads(s.mentions.read_text())["keys"] and len(json.loads(s.due.read_text())["items"]) == 2)
        # the backfill's first request can hold one file's lines alone, pinned.md's when the first pass met that file first, and
        # pinned.md is rewritten above: asked before the rest have their vectors, the search finds only the old text's, ok with no hit
        until(lambda _: embedded(s, ask(st, "/status")["vectors"]))
        got = ask(st, "/search", b'{"query": "who keeps the key", "pool": 5, "near": true}')
        assert got["ok"] and got["hits"] and ask(st, "/status")["queries"] == 1
        (private / "memory" / "birds.md").unlink()                  # and a pass with a file gone
        assert searchable(s, "zebrafinch", found=False) < 10
    finally:
        p.send_signal(signal.SIGTERM)
        rc = p.wait(timeout=15)
        srv.shutdown()
        srv.server_close()
    loaded = {x.rpartition("|")[2].strip() for x in (tmp_path / "imports").read_text().splitlines() if x.startswith("import time:")}
    ours = {x.removeprefix("yerk_ai.") for x in loaded if x.startswith("yerk_ai.")}
    assert rc == 0 and "numpy" in loaded and ours == {*memindex.WHOLE, *memindex.PARTS}


def test_the_watch_wakes_for_markdown_folders_and_a_root_file_by_name_only(tmp_path):
    w = memindex.Wake(("notes.txt",))

    def drain() -> None:
        while w.wait(0.1):
            pass
    try:
        assert w.watch(str(tmp_path)) and not w.watch(str(tmp_path))      # new once, then already watched
        assert not w.watch(str(tmp_path / "gone"))                         # gone since the walk: skipped
        assert not w.wait(0.05)
        (tmp_path / "log.jsonl").write_text("{}\n")
        assert not w.wait(0.3)                                             # not Markdown: no pass
        (tmp_path / "a.md").write_text("x\n")
        assert w.wait(1.0)
        drain()
        (tmp_path / "notes.txt").write_text("x\n")
        assert w.wait(1.0)
        drain()
        (tmp_path / "sub").mkdir()
        assert w.wait(1.0)
    finally:
        os.close(w.fd)


def test_a_root_folder_renamed_away_and_made_again_wakes_the_watch_before_the_backstop(tmp_path):
    root = tmp_path / "also"
    root.mkdir()
    w = memindex.Wake()
    try:
        assert w.watch(str(root))
        root.rename(tmp_path / "also.old")          # the watch goes with the old folder: only its MOVE_SELF tells
        root.mkdir()
        (root / "n.md").write_text("x\n")           # the new folder has no watch until the next pass
        assert w.wait(1.0)                          # that pass now, not after BACKSTOP
    finally:
        os.close(w.fd)


def test_no_inotify_says_so_once_and_the_wait_is_a_plain_sleep(tmp_path, monkeypatch, caplog):
    class NoInotify:                                # inotify_init1 fails, as at the per-user instance limit
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def inotify_init1(self, flags: int) -> int:
            ctypes.set_errno(errno.EMFILE)
            return -1
    monkeypatch.setattr(ctypes, "CDLL", NoInotify)
    with caplog.at_level(logging.WARNING, logger="yerk.index"):
        w = memindex.Wake()
    assert w.fd < 0 and caplog.text.count("no inotify (Too many open files): a pass every interval") == 1
    assert not w.watch(str(tmp_path))
    t0 = time.monotonic()
    assert not w.wait(0.1) and time.monotonic() - t0 >= 0.09     # slept, then the loop walks every interval


def test_the_mention_check_cites_only_its_sources(tmp_path, monkeypatch):
    cited: list[Path] = []
    real = mentions.short_cite
    monkeypatch.setattr(mentions, "short_cite", lambda path, roots: cited.append(path) or real(path, roots))
    b = mentions.Builder(tmp_path / "mentions.json", (tmp_path,), ("MEMORY.md",), ("facts/old-*",))
    disk = [tmp_path / "daily" / f"2026-01-{i:02d}.md" for i in range(1, 29)]
    disk += [tmp_path / "facts" / "kettle.md", tmp_path / "facts" / "old-kettle.md", tmp_path / "MEMORY.md"]
    assert [p.name for p in disk if b.is_source(p)] == ["kettle.md", "MEMORY.md"]
    assert len(cited) == 3                                    # the 28 day logs are never cited (a stat each)


def test_the_walk_names_the_folders_it_read_which_are_the_ones_the_watch_covers(tmp_path):
    root = tmp_path / "mem"
    (root / "a" / ".hidden").mkdir(parents=True)
    (root / "a" / "n.md").write_text("x\n")
    (root / "a" / ".hidden" / "h.md").write_text("hidden\n")
    (tmp_path / "MEMORY.md").write_text("# Pinned\n")
    folders: list[str] = []
    files = memindex.Scope((root, tmp_path / "MEMORY.md")).files(folders=folders)
    assert sorted(files) == sorted([str(root / "a" / "n.md"), str(tmp_path / "MEMORY.md")])
    assert sorted(folders) == sorted([str(root), str(root / "a"), str(tmp_path)])   # hidden folders are not read
