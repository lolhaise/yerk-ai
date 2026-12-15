"""Reads abilities.toml, the list of every ability Yerk AI has and every one it knows how to build but does not ship, with
what each needs and costs, and says each one's state on this install. `yerk abilities`, `yerk explain` and a room message
that asks about one ("can you do
voice?") all read it here through the same explain lines, so the answer is the same everywhere
and comes from the file, never from a guess (decision 16; the list itself, decisions 23 and 26). The need tool reads it
too, with the private folder's lend list (lends.toml: what the box lends the rooms), before it files (`met`): an ask a
built ability or a lend already meets is answered with its use and never filed (need 202's lesson).
"""
from __future__ import annotations

import functools
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import addons, emails, github, words
from .config import load_toml, table

log = logging.getLogger("yerk.abilities")
SELF = "abilities"                  # "what can you do": its answer is every ability's name by state
FROM = "email-name"                 # its answer says whether [gmail] name is set here (emails.here), never the name
HOW = {"built": "How it works:", "described": "How it would be built:"}     # its `how` lines
PROC = Path("/proc")                # where the running yerkd's own PATH is read; a test points it at its own
DAEMON = (b"yerk_ai.daemon", b"yerkd")      # its program, as deploy.unit_of knows it from its command line
LENDS = "lends.toml"                # the private folder's lend list (lends): read by the need tool before it files
USE = 300                           # a built ability's `what`, held to one line of this many columns: its use in that answer
_SAID: set[str] = set()             # a lend list's failure already said in the log, by its path and why


_KEPT: dict[tuple[tuple[str, int, int] | None, ...], dict[str, dict[str, Any]]] = {}     # the last read, by its files' stamps


def _stamp(f: Path) -> tuple[str, int, int] | None:
    """A file's path, size and modification time; None when it cannot be looked at (the read then says why)."""
    try:
        st = f.stat()
    except OSError:
        return None
    return str(f), st.st_size, st.st_mtime_ns


def manifest(state: Path | None = None) -> dict[str, dict[str, Any]]:
    """The core's abilities.toml, with each add-on installed under `state` by its own entry (addons.py). The last one read
    is kept by each of those files' path, size and modification time, the add-ons installed among them, so a change, or
    an add-on that comes or goes, is seen at the next message and an unchanged manifest is parsed once (cleanup F8-09:
    every message parsed the 161 KB file). The entries are shared: read them, never write them."""
    core = table("abilities.toml")
    stamp = tuple(map(_stamp, [core, *(sorted((state / addons.DIR).glob(f"*/{addons.MANIFEST}")) if state else [])]))
    if (kept := _KEPT.get(stamp)) is None:        # the stamps first: a write during the read changes them for the next call
        kept = dict(load_toml(core)["abilities"]) | (addons.installed(state) if state else {})
        _KEPT.clear()
        _KEPT[stamp] = kept
    return dict(kept)


def has(key: Path | None) -> bool:
    """A key file is there and not empty: looked at, never read."""
    return key is not None and key.is_file() and key.stat().st_size > 0


def key(name: str, s: Any) -> Path | None:
    """A key an entry's `keys` names: openai is the install's one OpenAI key file ([memory] embeddings_key), github the
    pipeline's token (github.TOKEN), openclaw OpenClaw's own config (OPENCLAW_CONFIG_PATH, else ~/.openclaw/openclaw.json),
    where its providers and their keys are set up and never Yerk's; any other secrets/NAME.key in the private folder."""
    if name == "openclaw":
        return Path(os.environ.get("OPENCLAW_CONFIG_PATH") or "~/.openclaw/openclaw.json").expanduser()
    private = getattr(s, "private", None)
    if name == "openai" or not private:
        return getattr(s, "embeddings_key", None) if name == "openai" else None
    return private / (github.TOKEN if name == "github" else Path("secrets") / f"{name}.key")


_PATH: dict[tuple[tuple[str, int, int] | None, str], str | None] = {}     # the daemon's PATH, by yerkd.json's stamp


def unit_env(state: Path) -> list[str]:
    """The running yerkd's unit's Environment= from systemd's bus (deploy.unit_of finds the unit from its pid); [] with none."""
    from . import deploy
    try:
        return deploy.Systemd(unit).env() if (unit := deploy.unit_of(state, PROC)) else []
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return []


def daemon_path(state: Path | None) -> str | None:
    """The PATH the running yerkd's children find their programs on: its own (/proc/<pid>/environ, the pid from yerkd.json),
    else its unit's Environment= when that is refused (a sandboxed shell); None, this process's own, inside the daemon, with
    no yerkd on `state`, or with neither readable. Kept by yerkd.json's stamp: a daemon keeps the PATH it started with."""
    if state is None or (stamp := _stamp(f := state / "yerkd.json")) is None:
        return None
    if (stamp, str(PROC)) not in _PATH:
        _PATH.clear()
        _PATH[stamp, str(PROC)] = _path_of(f)
    return _PATH[stamp, str(PROC)]


def _path_of(f: Path) -> str | None:
    try:
        pid = int(json.loads(f.read_text())["pid"])
        argv = (PROC / str(pid) / "cmdline").read_bytes().split(b"\0")
    except (OSError, ValueError, KeyError, TypeError):
        return None                                     # no yerkd runs on this state folder
    if pid == os.getpid() or not any(a.rpartition(b"/")[2] in DAEMON for a in argv):
        return None                                     # this is the daemon, or its pid is another program's by now
    try:
        env = (PROC / str(pid) / "environ").read_bytes().decode(errors="replace").split("\0")
    except OSError:
        env = unit_env(f.parent)
        return next((e[5:] for e in reversed(env) if e.startswith("PATH=")), None)
    return next((e[5:] for e in reversed(env) if e.startswith("PATH=")), os.defpath)    # no PATH: its children's default


def absent(ab: dict[str, Any], s: Any) -> str:
    """The programs an entry's `programs` names that the daemon's children would not find (a|b: either is enough), as its
    state line names them, "" when none is missing; each looked up on the daemon's PATH (shutil.which), never run."""
    if not ab.get("programs"):
        return ""
    path = daemon_path(getattr(s, "state", None))
    gone = [" or ".join(alt) for alt in (str(x).split("|") for x in ab["programs"]) if not any(shutil.which(p, path=path) for p in alt)]
    return ", ".join(gone[:-1]) + " and " + gone[-1] if len(gone) > 1 else "".join(gone)


def state(name: str, ab: dict[str, Any], tab: dict[str, dict[str, Any]], s: Any, named: bool = True,
          told_cost: bool = True) -> tuple[str, str]:
    """(mark, words): on; needs <provider>; runs on the free path (the ability that lifts it is off); known, not built
    (described only, decision 26); an add-on (a `repo` or an `install`) installed, missing a part, or not installed, as the
    install itself says (addons.missing). A key-tier one is on when every key its `keys` names is there (a|b: either),
    each looked at, never read. A built one, no add-on, whose `programs` names one the daemon would not find says which
    is not on this machine, after the key it lacks if it lacks one (absent). `named` false is the census's form, short
    enough to group by: a program is not on this machine, unnamed, and one lacking its key too stays under its key. One on
    its free path is on to a room not told what a call cost (`told_cost` false)."""
    if "repo" in ab or "install" in ab:                 # an add-on: the install says; "described" is for one with no repo
        if (st := getattr(s, "state", None)) is None or not (st / addons.DIR / name / addons.MANIFEST).is_file():
            return words.ability("available", name=name)
        miss = addons.missing(name, ab, s.private, st)
        return words.ability("broken", what=", ".join(miss)) if miss else words.ability("installed", version=ab.get("version", "?"))
    if ab.get("state", "built") == "described":
        return words.ability("described")
    gone = absent(ab, s)
    if ab["tier"] in ("key", "paid"):
        ready = bool(ab.get("keys")) and all(any(has(key(k, s)) for k in str(x).split("|")) for x in ab["keys"])
        if not ready:
            return words.ability("needs_program" if gone and named else "needs", provider=ab.get("provider", "a provider key"), programs=gone)
        return words.ability("program" if named else "program_any", programs=gone) if gone else words.ability("on")
    if gone:
        return words.ability("program" if named else "program_any", programs=gone)
    if (up := str(ab.get("upgrade", ""))) and up in tab and state(up, tab[up], tab, s)[0] != words.DONE:
        return words.ability("free" if told_cost else "on")
    return words.ability("on")


def line(name: str, ab: dict[str, Any], tab: dict[str, dict[str, Any]], s: Any) -> str:
    """`yerk abilities`: one line, state first."""
    mark, said = state(name, ab, tab, s)
    return words.line(f"{mark} {name}: {said}")


def census(tab: dict[str, dict[str, Any]], s: Any, told_cost: bool = True) -> list[str]:
    """Every other ability's name grouped by its state here, built ones first, a line per state: the
    answer to "what can you do", short enough to ride whole under the per-message recall cap: the abilities missing a
    program are one line whatever the program (state's `named` false), since each one's own paragraph names it."""
    groups: dict[str, list[str]] = {}
    for name, ab in sorted(((n, a) for n, a in tab.items() if n != SELF), key=lambda kv: kv[1].get("state", "built") == "described"):
        groups.setdefault(state(name, ab, tab, s, named=False, told_cost=told_cost)[1], []).append(name)
    return [f"{said} ({len(names)}): {', '.join(names)}." for said, names in groups.items()]


def built_part(ab: dict[str, Any], tab: dict[str, dict[str, Any]]) -> str:
    """A described ability's `upgrade`: the built ability that already ships part of it."""
    up = str(ab.get("upgrade", ""))
    return up if ab.get("state") == "described" and up in tab and tab[up].get("state", "built") == "built" else ""


def explain(name: str, ab: dict[str, Any], tab: dict[str, dict[str, Any]], s: Any) -> list[str]:
    """`yerk explain NAME`: the state, what it is, how it would be built (a described one), what it
    needs and costs, how to add its key, its free path, and why it is not built."""
    mark, said = state(name, ab, tab, s)
    out = [f"{mark} {name}: {said}", str(ab["what"])]
    if name == SELF:
        out += ["", *census(tab, s)]
    if ab.get("how"):
        out += ["", HOW[ab.get("state", "built")], *[f"- {x}" for x in ab["how"]]]
    out += ["", f"Needs: {ab['needs']}"]
    out += [f"{label}: {ab[field]}" for field, label in (("provider", "Provider"), ("model", "Model")) if ab.get(field)]
    out.append(f"Cost: {ab.get('price') or 'nothing, it runs on the box'}")
    if name == "embeddings" and getattr(s, "embeddings_model", None):
        out.append(f"Here: {s.embeddings_model} at {s.embeddings_dim} dimensions, {s.embeddings_width} kept in memory, "
                   f"units {s.embeddings_units} ([memory] in yerkd.toml; yerk config get memory says what each "
                   "setting buys and costs)")
    if name == FROM and (here := emails.here(getattr(s, "private", None))):
        out.append(f"Here: {here}")
    if ab.get("key"):
        out.append(f"How to add the key: {ab['key']}")
    out.append(f"Free path: {ab['free_path']}")
    if built_part(ab, tab):
        out.append(f"Built part: {built_part(ab, tab)} (yerk explain {built_part(ab, tab)})")
    if ab.get("why_not"):
        out.append(f"Why it is not built: {ab['why_not']}")
    return out


def brief(name: str, ab: dict[str, Any], tab: dict[str, dict[str, Any]], s: Any, told_cost: bool = True) -> str:
    """The explain lines as one paragraph for a room, under the per-message recall cap: each `how`
    step by its lead words (what comes before its colon); `yerk explain NAME` has the rest. Its cost, its free path and why
    it is not built are the owner's to read: left out in a room not told what a call cost (`told_cost`, Yerkd.told_cost)."""
    _, said = state(name, ab, tab, s, told_cost=told_cost)
    if name == SELF:
        return " ".join([f"{name}, a Yerk AI ability ({said}): {ab['what']}", *census(tab, s, told_cost)])
    how = "; ".join(str(x).split(":", 1)[0] for x in ab.get("how", []))
    up, here = built_part(ab, tab), emails.here(getattr(s, "private", None)) if name == FROM else ""
    parts = [f"{name}, a Yerk AI ability ({said}): {ab['what']}", f"{HOW[ab.get('state', 'built')]} {how}." if how else "",
             f"Needs: {ab['needs']}.", f"Cost: {ab.get('price') or 'nothing, it runs on the box'}." if told_cost else "",
             f"Free path: {ab['free_path']}." if told_cost else "", f"Here: {here}." if here else "", f"Built part: {up}." if up else "",
             f"Why it is not built: {ab['why_not']}" if told_cost and ab.get("why_not") else ""]
    return " ".join(x for x in parts if x)


@functools.cache
def phrase(text: str) -> re.Pattern[str]:
    """One `asked_as` phrase as a whole-word pattern, compiled once: the manifest's phrases outnumber re's own cache (512)."""
    return re.compile(rf"\b{re.escape(text)}\b")


def asked(prompt: str, s: Any, tab: dict[str, dict[str, Any]] | None = None, told_cost: bool = True) -> list[dict[str, Any]]:
    """The abilities a room message names by one of its `asked_as` phrases, as entries for the
    per-message recall part (`brief`, with the room's `told_cost`), so the room answers from the manifest in its own words,
    never "I can't" and never a guess."""
    try:
        tab = manifest(getattr(s, "state", None)) if tab is None else tab
    except (OSError, ValueError, KeyError) as e:
        log.warning("abilities: the manifest could not be read: %s", e)
        return []
    low = prompt.lower()
    return [{"key": name, "text": brief(name, ab, tab, s, told_cost), "cite": f"yerk explain {name}"} for name, ab in tab.items()
            if any(phrase(str(p).lower()).search(low) for p in ab.get("asked_as", []))]


def lends(private: Path | None) -> list[dict[str, Any]]:
    """The private folder's lend list (LENDS), read at each call: each [[lend]] entry with a `name` and a `use` (the line a
    room is told), its `what`, its `asked_as` phrases and the room `tool` it points to ("" for none). A list that is missing
    or cannot be read is an empty one, said once in the log and never raised, so the need tool files as it did without it."""
    if private is None:
        return []
    f = Path(private) / LENDS
    try:
        rows = load_toml(f).get("lend", [])
    except FileNotFoundError:
        why = "is not there"
    except (OSError, ValueError) as e:
        why = f"cannot be read ({e})"
    else:
        out = []
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and str(row.get("name") or "").strip() and str(row.get("use") or "").strip():
                ps = row.get("asked_as") or []
                out.append({"name": str(row["name"]), "what": str(row.get("what") or ""), "asked_as": [str(p) for p in (
                    [ps] if isinstance(ps, str) else ps) if str(p).strip()], "use": " ".join(str(row["use"]).split()),
                    "tool": str(row.get("tool") or "")})
        return out
    if f"{f} {why}" not in _SAID:
        _SAID.add(f"{f} {why}")
        (log.info if why == "is not there" else log.warning)("lends: %s %s, so nothing is lent", f, why)
    return []


def _named(phrases: Any, low: str) -> bool:
    """`low` names one of `phrases` as `asked` reads a message: a whole phrase, any case; an empty phrase names nothing."""
    return any(str(p).strip() and phrase(str(p).lower()).search(low) for p in phrases or [])


def met(texts: list[str], s: Any) -> dict[str, str] | None:
    """What already meets a need a room is about to file (the need tool, before needs.file; need 202's lesson: a room filed a
    build of what the box already did): the first built ability whose `asked_as` phrase the need's own words name (`texts`:
    what was asked, what was needed), else the first lend that they name, as its kind, name and use (a built ability's
    `what` on one line, its `yerk` command after it; a lend's `use`, its tool after it); None when none does. A described
    ability is what the pipeline builds, so it meets nothing."""
    low = "\n".join(texts).lower()
    try:
        tab = manifest(getattr(s, "state", None))
    except (OSError, ValueError, KeyError) as e:
        log.warning("abilities: the manifest could not be read: %s", e)
        tab = {}
    for name, ab in tab.items():
        if ab.get("state", "built") == "built" and _named(ab.get("asked_as"), low):
            use = words.line(str(ab.get("what") or ""), USE)
            return {"kind": "ability", "name": name,
                    "use": words.NEED_MET_BY.format(use=use, by=f"`yerk {ab['command']}`") if ab.get("command") else use}
    for lend in lends(getattr(s, "private", None)):
        if _named(lend["asked_as"], low):
            return {"kind": "lend", "name": lend["name"], "use": words.NEED_MET_BY.format(use=lend["use"], by=lend["tool"])
                    if lend["tool"] and lend["tool"] not in lend["use"] else lend["use"]}
    return None
