"""`yerk docs`: keeps local copies of the Claude documentation pages Yerk AI relies on, as files every room can search.
`refresh` fetches each page of [docs] pages in yerkd.toml (config.DOCS_PAGES when unset: the prompting guide, the prompting
pages of the models in models.toml, the Claude Code pages a room's harness leans on) into <state>/docs/claude/<slug>.md, headed
by its source, fetch time and content hash, class shared. memory.settings adds <state>/docs to every install's memory roots, so
a room's own recall finds a page in every room, below the owner's notes, and cites it as docs/claude/<slug>.md:line; what a room
is handed per message leaves the docs out (memory.ranked). The sites answer `Accept: text/markdown` with the page as Markdown
(checked 2026-10-21 with a plain GET); anything else is refused and the page's old file kept. `yerk doctor` fetches them once
[docs] refresh_days (1, daily since 2026-11-09, since shape.PINS reads its sentences from them) have passed since the last clean
refresh, unless [docs] fetch = false (`yerk docs refresh` still fetches when run), and a page whose hash moved is a line in the
next morning diff, since a changed guide means the rules may be stale against it. `own` copies Yerk AI's own docs, as the
checkout that runs has them, into <state>/docs/yerk/ at yerkd's start, so a room of any privacy reads Yerk itself there."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__, words
from .config import DOCS_PAGES, REPO, flag, load_toml, write_private

REFRESH_DAYS, MAX_BYTES, TIMEOUT, STAMP = 1, 4_000_000, 30, "refresh.json"     # daily since 2026-11-09: the shape's sentences are read from them
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
HEAD = re.compile(r"\A---\nclass: shared\nsource: (\S+)\nfetched: (\S+)\nsha256: ([0-9a-f]{64})\n---\n")
# Yerk AI's own docs, the pages README.md's "The docs" names, the newest changes' files and each folder's README, all public:
# their folder under the root
OWN, YERK = ("README.md", "SECURITY.md", "CONTRIBUTING.md", "STYLE.md", "CHANGELOG.md", "changes/*.md", "docs/*.md", "*/README.md", "*/*/README.md"), "yerk"


def root(state: Path) -> Path:
    """The memory root: <state>/docs, so a page cites as docs/claude/<slug>.md and a room's shape report as docs/shape/."""
    return state / "docs"


def own(state: Path, repo: Path = REPO, private: Path | None = None) -> dict[str, list[str]]:
    """Yerk AI's own docs for every room: each page OWN names in the checkout that runs, byte for byte at <state>/docs/yerk/<its
    path there>, so a cite's line is the checkout's line, beside a sidecar `<page>.class` reading shared (memory.file_class's way
    for a file nobody edits), so recall and read_memory reach it from a room of any privacy, below the owner's notes and never in
    what a message is handed, as the Claude docs are. Only a page git keeps there (`tracked`) is one, so a scratch file the checkout
    holds is none, and never one inside the state or the private folder, which a checkout holds when a clone runs on its example
    layer, git keeping a page there or not. A page reached through a link or a dot folder (a tool's cache) is none, and a tree
    with no pyproject.toml or one git does not keep is no checkout (a package installed into site-packages, whose neighbours are
    other projects; a release unpacked). A page whose bytes moved is written again, one the checkout no longer has goes with its
    sidecar. yerkd runs it at its start, which a deploy's restart is, so the copy is the docs of the code that runs. The pages
    written, the same and removed."""
    folder, base, walls = root(state) / YERK, repo.resolve(), [p.resolve() for p in (state, private) if p]
    git = tracked(base) if (base / "pyproject.toml").is_file() else set()
    found = [p for g in OWN for p in sorted(base.glob(g))] if git else []
    want = {r: p for p in found if p.is_file() and p.resolve() == base / (r := p.relative_to(base).as_posix()) and r in git
            and not any(x.startswith(".") for x in Path(r).parts) and not any((base / r).is_relative_to(w) for w in walls)}
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    out: dict[str, list[str]] = {"written": [], "same": [], "removed": []}
    for r, p in want.items():
        page, body = folder / r, p.read_bytes()
        side = page.with_name(page.name + ".class")
        if page.is_file() and page.read_bytes() == body and side.is_file() and side.read_text() == "shared\n":
            out["same"].append(r)
            continue
        page.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(side, "shared\n")             # the class first: a page is never there without it
        write_private(page, body)
        out["written"].append(r)
    for p in sorted(folder.rglob("*")):
        if (p.is_file() or p.is_symlink()) and (r := p.relative_to(folder).as_posix().removesuffix(".class")) not in want:
            p.unlink()
            out["removed"] += [r] * (not p.name.endswith(".class"))
    for d in sorted((d for d in folder.rglob("*") if d.is_dir() and not d.is_symlink()), reverse=True):
        if not any(d.iterdir()):         # a folder the removals emptied
            d.rmdir()
    return out


def tracked(base: Path) -> set[str]:
    """The files git keeps in `base`, each by its path there (git ls-files, read only); none in a tree git does not keep. No
    git to run, or one past its 60 s, raises (`start` says so and keeps the last copy)."""
    r = subprocess.run(["git", "-C", str(base), "ls-files", "-z"], capture_output=True, timeout=60)
    return {os.fsdecode(x) for x in r.stdout.split(b"\0") if x} if r.returncode == 0 else set()


def start(state: Path, private: Path) -> str:
    """yerkd's start: `own`, the private folder kept out, as one line for its log. A copy that cannot be made (a folder it
    cannot write, no git, a sidecar that is no text) is its own line and never stops the start; the rooms read the copy the
    last start made."""
    try:
        r = own(state, private=private)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return f"docs: Yerk's own docs not copied, {type(e).__name__}: {words.no_paths(str(e))[:120]}"
    return f"docs: Yerk's own docs, {len(r['written'])} written, {len(r['same'])} the same, {len(r['removed'])} removed"


def settings(private: Path) -> dict[str, Any]:
    f = private / "yerkd.toml"
    return dict(load_toml(f).get("docs", {})) if f.is_file() else {}


def pages(conf: dict[str, Any]) -> dict[str, str]:
    """slug -> URL: [docs] pages, which replaces DOCS_PAGES whole, as [models] replaces models.toml."""
    return {str(k): str(v) for k, v in (conf.get("pages") or DOCS_PAGES).items()}


def fetch(url: str) -> tuple[str, bytes]:
    req = urllib.request.Request(url, headers={"Accept": "text/markdown", "User-Agent": f"yerk-docs/{__version__}"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return str(r.headers.get("Content-Type") or ""), r.read(MAX_BYTES + 1)


def kept(path: Path) -> dict[str, str]:
    """A kept page's head (source, fetched, sha256); {} for no file or another shape."""
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            m = HEAD.match(f.read(600))
    except OSError:
        return {}
    return {"source": m[1], "fetched": m[2], "sha256": m[3]} if m else {}


def load(state: Path) -> dict[str, Any]:
    try:
        return dict(json.loads((root(state) / STAMP).read_text()))
    except (OSError, ValueError, TypeError):
        return {}


def due(state: Path, conf: dict[str, Any], now: float) -> bool:
    """The doctor's daily fetch: refresh_days since the last clean refresh, never with [docs] fetch = false."""
    days = conf.get("refresh_days", REFRESH_DAYS)
    days = days if isinstance(days, (int, float)) and not isinstance(days, bool) and days > 0 else REFRESH_DAYS
    return flag(conf.get("fetch"), True) and now - float(load(state).get("at", 0)) >= days * 86400


def refresh(state: Path, conf: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """Every page fetched: one whose bytes moved is rewritten, a failure keeps its old file and leaves the refresh due, so
    the next doctor run tries again. Returns the slugs new, changed and the same, and each failure's why."""
    now = time.time() if now is None else now
    (folder := root(state) / "claude").mkdir(mode=0o700, parents=True, exist_ok=True)
    last = load(state)
    seen: dict[str, Any] = dict(last.get("pages", {}))
    out: dict[str, Any] = {"new": [], "changed": [], "same": [], "failed": {}}
    for slug, url in pages(conf).items():
        try:
            if not SLUG.fullmatch(slug):
                raise ValueError("a slug is lowercase letters, digits and hyphens")
            ctype, body = fetch(url)
            if "markdown" not in ctype and not ctype.startswith("text/plain"):
                raise ValueError(f"not Markdown ({ctype.split(';')[0] or 'no type'})")
            if len(body) > MAX_BYTES:
                raise ValueError(f"over {MAX_BYTES:,} bytes")
            text = body.decode("utf-8")
        except (OSError, ValueError, http.client.HTTPException) as e:     # URLError, HTTPError, a timeout; a bad decode; a cut read
            out["failed"][slug] = f"{type(e).__name__}: {words.no_paths(str(e))[:120]}"
            continue
        sha, path = hashlib.sha256(body).hexdigest(), folder / f"{slug}.md"
        old = kept(path).get("sha256")
        if old != sha:
            when = datetime.fromtimestamp(now, timezone.utc).astimezone().isoformat(timespec="seconds")
            write_private(path, f"---\nclass: shared\nsource: {url}\nfetched: {when}\nsha256: {sha}\n---\n{text}")
        kind = "same" if old == sha else "changed" if old else "new"
        out[kind].append(slug)
        seen[slug] = {"url": url, "sha256": sha, "changed": now if kind == "changed" else seen.get(slug, {}).get("changed", 0)}
    at = last.get("at", 0) if out["failed"] else now
    write_private(root(state) / STAMP, json.dumps({"at": at, "tried": now, "pages": seen, "failed": out["failed"]}))
    return out


def failed(r: dict[str, Any]) -> list[str]:
    """A refresh's failures as one doctor line."""
    if not (f := r.get("failed")):
        return []
    slug, why = next(iter(f.items()))
    return [f"docs: {len(f)} page{'s' * (len(f) > 1)} not fetched, first {slug}: {why}"]


def changed(state: Path, since: float) -> list[tuple[str, str]]:
    """The morning diff's lines: each page whose hash moved after `since` (the last delivered diff), new once by its hash."""
    return [(f"docs {slug} {p.get('sha256', '')[:12]}", words.line(f"{words.WORKING} " + words.DOCS_CHANGED.format(slug=slug)))
            for slug, p in sorted(load(state).get("pages", {}).items()) if float(p.get("changed") or 0) > since]


def listing(state: Path, conf: dict[str, Any]) -> list[str]:
    """`yerk docs list`: a line per page, what is kept of it and how long ago it was fetched (STYLE.md 5: no raw timestamp)."""
    out, failures, now = [], load(state).get("failed", {}), time.time()
    for slug, url in pages(conf).items():
        path = root(state) / "claude" / f"{slug}.md"
        k = kept(path)
        said = f"fetched {words.ago(now - path.stat().st_mtime)}, {words.size(path.stat().st_size)}, sha256 {k['sha256'][:12]}" if k else "not fetched yet"
        out.append(f"{slug}: {said}" + (f"; last try failed, {failures[slug]}" if slug in failures else "") + f" ({url})")
    return out
