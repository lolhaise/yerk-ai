"""`yerk room add NAME --from discord:ID`: a Discord chat moves in as a room. Its channel, its voice, its rooms.toml
block (a template in examples/rooms/, owner.toml or person.toml, over a room of the same kind it is made like), its
history through the one import below (its files in <layer>/NAME-attachments, added to the block's `also` when it has
one), its test webhook; then the deploy line, the check and the two backfills of those files. With no --from it is a new
room, a channel of its own and no history: the same road an owner room's new_room tool takes (daemon.tool_new_room). Discord through
discord.py's REST client and the bot token yerkd.toml names, never printed. --dry-run reads and prints, and writes
and sends nothing. It never restarts the daemon: a deploy runs detached from any room. `yerk import` files a chat's
history, or every chat's on the server, through the same import with no room made."""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sys
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import aiohttp
import discord

from . import context, memory, words
from .channels.discord import REPLY_MAX, file_type, safe_name
from .config import REPO, added, budgets, load_toml, people, private_dir, room_id, rooms, state_dir, toml_value, trusted, write_private

MAX_FILE = 25_000_000                               # bytes: a larger attachment is named in its line, not saved
HOOK = "yerk-test-sender"                           # the test webhook, named as `yerk setup-room` names it
SINCE = datetime(2015, 1, 1, tzinfo=timezone.utc)   # before Discord: the whole history
# the folders Yerk writes at the private folder's top, each a name no room takes, there yet or not: a room's layer is
# <private>/NAME, so a room named backups would hold the copy of rooms.toml made before its own block and every later backup
OWN_NAMES = frozenset({"attachments", "backups", "evals", "imports", "memory", "openclaw", "rooms", "secrets"})
CHATS = {0: "text", 2: "voice", 5: "news", 13: "stage", 15: "forum", 16: "media", 10: "thread", 11: "thread", 12: "private thread"}
HOLD = (0, 5, 15, 16)                               # the channels threads hang off
ARCHIVED = (("get_public_archived_threads", False), ("get_private_archived_threads", False),
            ("get_joined_private_archived_threads", True))     # each paged by the last one's archive time, or its id
# the bot's own member overwrite on the new_room tool's channel: what the daemon does in a room's channel (channels/discord.py),
# view it 1024, read its history 65536, send 2048 (and type), embed links 16384, attach files 32768, react 64. It makes no
# thread there and posts in none, and a voice note Discord refuses goes as its plain file. The person's allow (person.toml)
# gives the same bits, and Discord lets a bot allow on a channel only what it holds itself: no new bit is asked of it
BOT_ALLOW = 1024 | 65536 | 2048 | 16384 | 32768 | 64


def made_like(c: dict[str, Any], person: bool, who: frozenset[int] = frozenset()) -> bool:
    """A room a new one may copy: on Discord, with people for a person room (its wall is reused), rooms.toml's or `who`, the
    people it answers (answering: those the owner had it answer by asking too, given at each call site), else an owner room
    that is not the machine room."""
    if not str(c.get("channel", "")).startswith("discord:"):
        return False
    return bool(c.get("people") or who) if person else str(c.get("privacy", "owner")) == "owner" and not c.get("role")


def answers(state: Path, name: str, c: dict[str, Any]) -> frozenset[int]:
    """The people room `name` answers besides the owner: rooms.toml's and those the owner had it answer by asking (the people
    tool, kept in the daemon's override), whom the daemon joins to them at its start."""
    return people(name, c) | {int(p["id"]) for p in added(state, name)}


def answering(state: Path, name: str, c: dict[str, Any]) -> frozenset[int]:
    """answers for made_like's call sites: none for a block whose people do not read (its start refuses it in its own words)."""
    try:
        return answers(state, name, c)
    except SystemExit:
        return frozenset()


class Unread(Exception):
    """The new_room tool's: the channel of the room it is made like, which Yerk's bot cannot read (Discord's 403 or 404)."""


def carried(t: dict[str, Any], like: dict[str, Any], was: str, paths: list[str]) -> str:
    """The first key, dotted, of what a block made like room `was` keeps of it (its keys less the template's drop and [set],
    at any depth) with a value that names that room or holds one of `paths`, its own folders: "" for none. The new_room
    tool's road takes nothing of that room's own; renamed() has renamed each plug-in value that is its name already."""
    name = re.compile(rf"(?<![\w-]){re.escape(was)}(?![\w-])")

    def bad(v: Any, at: str) -> str:
        if isinstance(v, dict):
            return next((k for x, y in v.items() if (k := bad(y, f"{at}.{x}"))), "")
        if isinstance(v, list):
            return next((k for y in v if (k := bad(y, at))), "")
        return at if isinstance(v, str) and (bool(name.search(v)) or any(p in v for p in paths)) else ""
    return next((k for x, v in like.items() if x not in (*t["drop"], *t["set"], "people") and (k := bad(v, x))), "")


def down(e: BaseException) -> bool:
    """Discord not answering (a 5xx, a connection fault, a timeout), never a refusal: run it again in a while."""
    return isinstance(e, discord.HTTPException) and e.status >= 500 or isinstance(e, (aiohttp.ClientError, asyncio.TimeoutError, ConnectionError))


def let_in(ows: list[dict[str, Any]], guild: Any, owner: Any, bot: Any, roles: list[Any], person: Any, allow: int) -> list[dict[str, Any]]:
    """The new_room tool's channel: of the like channel's overwrites @everyone's (the guild's id), the bot's own managed
    role's and the owner's member overwrite alone, each as found; the bot's own member overwrite always, by its user id,
    BOT_ALLOW and any allow found for that id with deny 0, where that id's was or else after them (a like channel that lets
    the bot in by a plain role, or one with nothing for it, still gives a channel the bot sees); then the person's, `allow`
    with deny 0 in place of any found for that id, or for a test the owner plays joined to the owner's (its allow and
    `allow`, its deny less every bit `allow` gives). One overwrite an id; no other member or role of that channel is let in."""
    keep, me = {(str(guild), 0), (str(owner), 1), *((str(r), 0) for r in roles)}, (str(bot), 1)
    was = next((int(o["allow"]) for o in ows if (str(o["id"]), int(o["type"])) == me), 0)
    bots: dict[str, Any] = {"id": str(bot), "type": 1, "allow": str(BOT_ALLOW | was), "deny": "0"}
    got = [bots if (str(o["id"]), int(o["type"])) == me else o for o in ows if (str(o["id"]), int(o["type"])) in {*keep, me}]
    got += [] if any(o is bots for o in got) else [bots]
    if mine := next((o for o in got if str(o["id"]) == str(person) == str(owner)), None):
        return [o | {"allow": str(int(o["allow"]) | allow), "deny": str(int(o["deny"]) & ~allow)} if o is mine else o for o in got]
    return [o for o in got if str(o["id"]) != str(person)] + [{"id": str(person), "type": 1, "allow": str(allow), "deny": "0"}]


def as_like(t: dict[str, Any], like: dict[str, Any]) -> dict[str, Any]:
    """The template as a room made like `like` takes it: one whose shell is trusted (config.trusted) gives the template's
    `trusted` keys as well, those it has, neither dropped nor set over: its tools and its own sandbox table, the denies and
    the network allowlist written for its shell (config.unwalled let that table hold nothing else), so the new room runs
    the same tools inside the same ones from its first process, with no line written into rooms.toml after it and no
    restart to read one. Any other room's are dropped and set as the template says, and so are a template's with no such
    key (the owner's)."""
    keep = [k for k in t.get("trusted", []) if k in like] if trusted(like) else []
    return t | {"drop": [k for k in t["drop"] if k not in keep], "set": {k: v for k, v in t["set"].items() if k not in keep}}


def block_of(t: dict[str, Any], like: dict[str, Any], fill: dict[str, str]) -> dict[str, Any]:
    """The room it is made like, less the template's `drop`, with the template's [set] written over it, filled in."""
    put = {k: [x.format(**fill) for x in v] if isinstance(v, list) else v.format(**fill) if isinstance(v, str) else v
           for k, v in t["set"].items()}
    return {k: v for k, v in like.items() if k not in t["drop"]} | put


def own(t: dict[str, Any], key: str, text: str, was: str, fill: dict[str, str]) -> str:
    """A copy of the other person room's file less that room's own: every line naming its folder, and the persona's
    section under the template's `about` heading (its person), which `about` takes the place of at the end."""
    lines, head = [x for x in text.split("\n") if was not in x], t["about"].split("\n", 1)[0]
    if key != "persona":
        return "\n".join(lines)
    i = lines.index(head) if head in lines else len(lines)
    j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("# ")), len(lines))
    return "\n".join(lines[:i] + lines[j:]).rstrip("\n") + "\n\n" + t["about"].format(**fill)


def toml_lines(head: str, table: dict[str, Any]) -> list[str]:
    """A table the way rooms.toml writes one: its keys, then each sub-table under its own header; an empty one its header
    alone, so a block that holds one loads as it was built."""
    keys = [f"{k} = {toml_value(v)}" for k, v in table.items() if not isinstance(v, dict)]
    out = [f"[{head}]", *keys, ""] if keys or not table else []
    for k, v in table.items():
        if isinstance(v, dict):
            out += toml_lines(f"{head}.{k}", v)
    return out


async def history(http: Any, log: memory.DailyLog, room: str, channel: str, roles: dict[str, str], files: Path | None,
                  since: datetime = SINCE, dry: bool = False) -> dict[str, int]:
    """The one import: a channel's or thread's messages since `since`, oldest first, each filed by DailyLog.capture
    under the room's id and class, with the role `roles` gives its author (else other) and the author's handle as
    the daemon files a live line; attachments up to MAX_FILE saved into `files` (0700, each 0600) and named in the
    line, or with no `files` named with their size only. By message id and file name, so a second run only tops up.
    `first` and `last` are the ids of the first and last message read (a Discord id holds its time)."""
    msgs: list[dict[str, Any]] = []
    while page := await http.logs_from(channel, 100, before=msgs[-1]["id"] if msgs else None):
        keep = [m for m in page if datetime.fromisoformat(m["timestamp"]) >= since]
        msgs += keep
        if len(keep) < len(page):
            break
    got = {"messages": len(msgs), "new": 0, "files": 0, "saved": 0, "first": int(msgs[-1]["id"]) if msgs else 0,
           "last": int(msgs[0]["id"]) if msgs else 0}
    for m in reversed(msgs):                        # a page runs newest first
        ref, out = m.get("referenced_message"), []
        said = " ".join(str(ref.get("content") or "").split())[:REPLY_MAX] if ref else ""
        who = (ref["author"].get("global_name") or ref["author"]["username"]) if ref else ""
        text = (f'[a reply to {who}\'s message: "{said}"]\n' if ref else "") + str(m.get("content") or "")
        for i, f in enumerate(m.get("attachments", [])):    # a name the message already used is saved as ID-i-NAME
            again, size = any(x["filename"] == f["filename"] for x in m["attachments"][:i]), int(f.get("size") or 0)
            dest = files / f"{m['id']}-{f'{i}-' if again else ''}{safe_name(f['filename'])}" if files and size <= MAX_FILE else None
            got["files"] += size <= MAX_FILE
            if dest and not dest.exists():
                got["saved"] += 1
                if not dry:
                    dest.parent.mkdir(mode=0o700, exist_ok=True)
                    write_private(dest, await http.get_from_cdn(f["url"]))
            out.append((f"{f['filename']} (saved at {dest})" if dest else f["filename"], file_type(f["filename"], f.get("content_type")), size))
        got["new"] += log.capture(room, m["id"], roles.get(m["author"]["id"], "other"), text, out,
                                  when=datetime.fromisoformat(m["timestamp"]), who=m["author"]["username"], dry=dry)
    return got


async def login(priv: Path, d: dict[str, Any]) -> discord.Client:
    """discord.py's REST client, logged in with the bot token yerkd.toml names, read from its file and never printed."""
    client = discord.Client(intents=discord.Intents.none())
    await client.login((priv / d["token_file"]).read_text().strip())
    return client


async def add(a: argparse.Namespace, say: Callable[[str], None] = print) -> int:
    """Each step said as it is done, or as it would be with --dry-run; the block loads and passes the daemon's people
    guard before anything changes. A second run finds what the first made, keeps it, and tops the history up. No
    `source`: a new room, nothing read or filed; `hook` false: no test webhook; `who` and `owner`: the person template's
    sentence on who the person is and the owner's name, else its placeholders; `voice_text`: the voice itself. A room made
    like one whose shell is trusted takes that room's tools and its own sandbox table too (as_like). `fresh`, the
    new_room tool's road: no file of the room it is made like is read (the template's [new] persona and rulebook), its own
    name or folders in a value it gives stop it, the channel lets in @everyone's overwrite, the bot, the owner and the
    person alone (let_in), and a failure after the channel is made deletes it and puts what it wrote back (`a.undone`, and
    `a.cut` false when rooms.toml's block could not be). `a.step`: what a fault failed at, which the tool's line names."""
    priv, state, dry, hooking = private_dir(a.private), state_dir(a.state), a.dry_run, getattr(a, "hook", True)
    fresh, made, done, wrote, laid, a.step = bool(getattr(a, "fresh", False)), "", False, "", False, "discord"
    conf = load_toml(priv / "yerkd.toml")
    d, s = conf["discord"], memory.settings(priv, state, dict(conf.get("memory", {})))
    rs = rooms(priv, own=True)                      # each as written: a new owner room inherits [defaults] under its own name
    t = load_toml(REPO / "examples" / "rooms" / ("person.toml" if a.person else "owner.toml"))
    room = t["room"].format(name=a.room)
    kind, _, old = a.source.partition(":")
    like = a.like or next((n for n in reversed(rs) if n != room and made_like(rs[n], bool(a.person), answering(state, n, rs[n]))), "")
    if a.room in OWN_NAMES:
        print(f"{a.room}: Yerk writes a folder of that name in {priv} itself; a room takes another name", file=sys.stderr)
        return 2
    if a.source and (kind != "discord" or not old.isdigit()) or not made_like(rs.get(like, {}), bool(a.person),
                                                                                 answering(state, like, rs.get(like, {}))):
        print("--from takes discord:<channel or thread id>" if a.source and (kind != "discord" or not old.isdigit()) else
              f"--like: {like or 'none'} is no {'person' if a.person else 'owner'} room on Discord to make {room} like",
              file=sys.stderr)
        return 2
    t = as_like(t, rs[like])                        # a trusted room's tools and its own sandbox table come with its wall
    own_dirs = [str(context.layer_dir(priv, rs[like])), str(priv / str(rs[like].get("layer", "."))), str(state / "rooms" / like / "work"),
                str((state / "rooms" / like / "work").resolve())]                 # its layer and its work folder, as given and resolved
    if fresh and (key := carried(t, renamed(rs[like], like, room), like, own_dirs)):
        raise SystemExit(words.NEW_ROOM_LIKE_OWN.format(key=key, like=like))
    client = await login(priv, d)
    try:
        http: Any = client.http                     # the raw REST calls: payloads exactly as Discord takes them
        if old:
            await http.logs_from(old, 1)            # the old chat is read first: a 403 here stops it before anything is written
        have = rs.get(room)
        found = [c["id"] for c in await http.get_all_guild_channels(d["guild"]) if c["name"] == room and c["type"] == 0]
        cid = str(have["channel"]).partition(":")[2] if have else found[0] if found else ""
        if found and not have and getattr(a, "fresh", False):   # the new_room tool's: a channel kept as it is lets no one in
            raise SystemExit(words.NEW_ROOM_CHANNEL_THERE.format(room=room))
        try:
            ows = (await http.get_channel(rs[like]["channel"].partition(":")[2]))["permission_overwrites"]
        except (discord.Forbidden, discord.NotFound) as e:
            if fresh:
                raise Unread(e.text or str(e)) from e
            raise
        if fresh:                                   # built: no other member or role of that channel is let in
            bot = getattr(getattr(client, "user", None), "id", 0)
            mine = [r["id"] for r in await http.get_roles(d["guild"]) if str((r.get("tags") or {}).get("bot_id", "")) == str(bot)] if bot else []
            ows = let_in(ows, d["guild"], d["owner"], bot, mine, a.person, int(t["allow"]))
        else:
            out = answers(state, like, rs[like])    # its people, never let into the new room
            ows = [o for o in ows if int(o["id"]) not in out]
            ows += [{"id": str(a.person), "type": 1, "allow": str(t["allow"]), "deny": "0"}] if a.person and str(a.person) not in {
                str(o["id"]) for o in ows} else []       # one there already (the owner's, for a test the owner plays) is kept
        fill = {"name": a.room, "channel": cid or "NEW", "layer": str(priv.resolve() / a.room),
                "who": getattr(a, "who", "") or t.get("who", ""), "owner": getattr(a, "owner", "") or t.get("owner", "")}
        block = have or renamed(block_of(t, rs[like], fill), like, room) | ({"people": [a.person]} if a.person else {})
        saved = context.attachments_dir(priv, room, block)       # the history's files: in its also, its recall and backfills reach them
        if listing := bool(old) and not have and not a.person and isinstance(block.get("also"), list) and str(saved) not in block["also"]:
            block["also"] = [*block["also"], str(saved)]         # a block with no also reads every root: never cut to this one
        head = f"\n# {room}: {f'moved in from {a.source}' if a.source else 'made new'} by `yerk room add`\n"

        def loads(text: str) -> str:                # the file it would write, which loads with the room as built
            got = rooms(priv, whole := text + head + "\n".join(toml_lines(f"rooms.{room}", block)), own=True)
            if got.get(room) != block:
                raise SystemExit(f"rooms.toml: {room} would not load as it was built")
            context.walls(priv, state, s.scope.roots, got)
            return whole
        a.step = "rooms"                            # what a fault past here failed at, in the new_room tool's words
        if not have:                                # off the daemon's loop: the load and its walls, the writes, the measure
            await asyncio.to_thread(lambda: loads((priv / "rooms.toml").read_text()))
        lay, was, a.step = context.layer_dir(priv, block), context.layer_dir(priv, rs[like]), "folder"
        files = {str(block[k]): t["new"][k].format(**fill) + ("\n" + t["about"].format(**fill) if k == "persona" else "")
                 for k in t.get("copy", [])} if fresh else {
            str(block[k]): own(t, k, (was / str(rs[like][k])).read_text(), str(was), fill) for k in t.get("copy", [])}
        files |= {k.format(**fill): v.format(**fill) for k, v in t["files"].items()}
        if a.voice or getattr(a, "voice_text", ""):      # the new_room tool's, read once by the daemon
            files[str(block["voice"])] = getattr(a, "voice_text", "") or Path(a.voice).expanduser().read_text()
        if a.person and (leak := [k for k, v in files.items() if str(priv.resolve()) in v.replace(str(lay), "")]):
            raise SystemExit(f"{', '.join(leak)}: a path into {priv} outside the room's own layer; a person room holds none")
        say(f"channel: #{room} {cid} is there, kept as it is" if cid else f"channel: {'would make' if dry else 'making'} "
            f"#{room}: POST /guilds/{d['guild']}/channels {json.dumps({'name': room, 'type': 0, 'permission_overwrites': ows})}")
        if not cid and not dry:
            a.step = "discord"
            cid = str((await http.create_channel(d["guild"], 0, name=room, permission_overwrites=ows))["id"])
            block["channel"] = f"discord:{cid}"
            made, laid = cid if fresh else "", not lay.exists()

        def layer() -> None:
            for k, v in files.items():
                p = lay / k
                say(f"{k}: there, {'the same' if p.read_text() == v else 'kept as it is'}" if p.is_file() else
                    f"{k}: {'would write' if dry else 'written'}, {len(v):,} characters, in {lay}")
                if not p.exists() and not dry:
                    lay.mkdir(mode=0o700, exist_ok=True)
                    p.parent.mkdir(mode=0o700, exist_ok=True)
                    write_private(p, v)
        a.step = "folder"
        await asyncio.to_thread(layer)
        if a.person and not getattr(a, "who", ""):
            say(f"{block['persona']}: OWNER, PERSON and RELATION in its last section are yours to fill in before they are let in")
        body = "\n".join(toml_lines(f"rooms.{room}", block))
        say(f"rooms.toml: {room} is there, kept as it is" if have else
            f"rooms.toml: {'would append' if dry else 'appending'}, after a timestamped copy in backups/:{head}{body}")
        if listing:
            say(f"also: {'would list' if dry else 'listing'} {saved} in it, the folder the history's files go to")
        if not have and not dry:                    # read again after Discord's round trip: a block written meanwhile is kept
            def append() -> str:
                whole = loads(text := (priv / "rooms.toml").read_text())
                (priv / "backups").mkdir(mode=0o700, exist_ok=True)
                write_private(priv / "backups" / f"rooms.toml.pre-{a.room}-{datetime.now():%Y-%m-%d-%H%M%S}", text)
                write_private(priv / "rooms.toml", whole)
                return whole[len(text):]            # the text this call appended, which undo finds and cuts
            a.step = "rooms"
            wrote = await asyncio.to_thread(append)
        if old:                                     # a new room has no history to file
            log = memory.DailyLog(s.daily, s.tz, {room: (room_id(room, block), memory.room_class(block))},
                                  lambda n: context.filing(priv, state, rooms(priv), conf)(n))     # rooms.toml as it now stands
            since = datetime.fromisoformat(a.since).replace(tzinfo=s.tz) if a.since else SINCE
            roles = {str(d["owner"]): "owner", **({str(a.person): "person"} if a.person else {})}
            n = await history(http, log, room, old, roles, saved, since, dry)
            say(f"history: {n['messages']} messages from {a.source}, {n['new']} {'to file' if dry else 'filed'}, "
                f"{n['messages'] - n['new']} there already; {n['files']} files up to 25 MB, {n['saved']} {'to save' if dry else 'saved'}")
        hooks = [w for w in await http.channel_webhooks(cid) if w["name"] == HOOK] if cid and hooking else []
        hook = hooks[0] if hooks else None if dry or not hooking else await http.create_webhook(cid, name=HOOK)
        url = priv / "secrets" / f"discord-{a.room}-webhook.url"
        if hook and not dry and not url.exists():
            write_private(url, f"https://discord.com/api/webhooks/{hook['id']}/{hook['token']}\n")
        a.step = "measure"
        bad, done = (await asyncio.to_thread(measure, priv, block, room, conf, s))[1], True
    except BaseException as e:
        if made and not done:                       # the new_room tool's channel and no room behind it: never left so
            a.undone, a.cut = await undo(http, made, priv, state, lay if laid else None, wrote)
        if isinstance(e, discord.Forbidden) and not fresh:
            raise SystemExit(f"Discord said no (403): Yerk's bot {f'cannot read {a.source} or ' if a.source else ''}may not act here; "
                             "let it in and run this again") from None
        raise
    finally:
        await client.close()
    ids, wid = list(d.get("test_senders", [])), int(hook["id"]) if hook else "NEW"
    if hooking:
        say(f"yerkd.toml: test_senders has the test webhook {wid} already" if wid in ids else "yerkd.toml [discord], by "
            f"hand before the deploy:\n- test_senders = {toml_value(ids)}\n+ test_senders = {toml_value([*ids, wid])}")
    also = [(priv / Path(str(x)).expanduser()).resolve() for x in block.get("also") or []]
    if saved in also and saved not in s.scope.roots:            # a room's also outside them stops yerkd's start (memory.Settings.only)
        say(f"yerkd.toml [memory] also, by hand before the deploy, or yerkd does not start: add \"{saved}\"")
    say(f"map: {'; '.join(bad) if bad else 'under budget'} (`yerk map {room}` after the deploy shows each part)")
    say(f"deploy, detached, at any moment: setsid nohup yerk deploy > {state}/deploy-{a.room}.log 2>&1 < /dev/null &")
    if hooking:
        say(f"warm-up, after it: curl -s -H 'Content-Type: application/json' -d '{{\"content\": \"...\"}}' \"$(cat {url})\"")
    if saved in also:
        say("\n".join(f"{k}, after the deploy: {c.format(room=room, folder=saved)}" for k, c in zip(("pictures", "files"), words.BACKFILLS)))
    elif not a.person and old:
        say(f"backfill: {saved} is not in {room}'s also; add it there and to yerkd.toml [memory] also by hand" if "also" in block else
            f"backfill: none, {room} has no also (it recalls every [memory] also root) and a backfill takes only a folder it lists")
    return 1 if bad else 0


async def unmake(priv: Path, cid: str) -> str:
    """The channel the new_room tool made, deleted again when what it wrote is put back (setup.put_back), through the bot's own
    login, only while nobody has written in it: "deleted", "written" (a message is in it, so it stays) or "kept" (Discord would
    not delete it, or could not be asked)."""
    client = await login(priv, load_toml(priv / "yerkd.toml")["discord"])
    try:
        if (await client.http.get_channel(cid)).get("last_message_id"):
            return "written"
        await client.http.delete_channel(cid)
        return "deleted"
    except Exception:
        return "kept"
    finally:
        await client.close()


async def undo(http: Any, cid: str, priv: Path, state: Path, lay: Path | None, wrote: str) -> tuple[str, bool]:
    """What the new_room tool made before a failure, taken back: the channel it made, by its id ("deleted", else "kept"
    when Discord would not); `wrote`, the text this call appended to rooms.toml, cut by that text wherever it stands and
    every other line kept as it is (True, and True when it wrote none), or nothing cut when that text is not there exactly
    once (False: the file was rewritten since); and the layer it made moved to the trash as setup's put-back moves one."""
    from .setup import trash
    try:
        await http.delete_channel(cid)
        gone = "deleted"
    except Exception:
        gone = "kept"
    now = (priv / "rooms.toml").read_text() if wrote else ""
    cut = not wrote or now.count(wrote) == 1            # never by length or place: a line put anywhere since is kept
    if wrote and cut:
        write_private(priv / "rooms.toml", now.replace(wrote, "", 1))
    if lay and lay.exists():
        (to := trash(state) / lay.name).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(lay, to)
    return gone, cut


def measure(priv: Path, block: dict[str, Any], room: str, conf: dict[str, Any], s: memory.Settings) -> tuple[list[context.Part], list[str]]:
    """A new room's session start as `room add` measures it, with the install's budgets (an uncapped one's start carries its
    lessons whole) and the room's name (a lesson kept to it counts): its parts and each line past a budget."""
    b, now = budgets(conf), datetime.now(timezone.utc)
    start = context.session_start(priv, block, b, rules=s.root / memory.RULES, room_name=room)
    return start, context.violations(start, context.per_message(room, block, "owner", now, now - timedelta(minutes=27), b), b)


async def chats_of(http: Any, guild: str) -> list[dict[str, Any]]:
    """Every chat on the server in its order, each channel's threads under it, newest first: active and archived, public
    and the private ones the bot may list; a listing Discord refuses is left out."""
    chans, found = await http.get_all_guild_channels(guild), (await http.get_active_threads(guild))["threads"]
    for c, (call, by_id) in ((c, x) for c in chans if c["type"] in HOLD for x in ARCHIVED):
        before = None
        with suppress(discord.Forbidden):
            while (page := await getattr(http, call)(c["id"], before, 100))["threads"]:
                found += page["threads"]
                if not page.get("has_more"):
                    break
                last = page["threads"][-1]
                before = last["id"] if by_id else last["thread_metadata"]["archive_timestamp"]
    cat, threads = {c["id"]: c.get("position", 0) for c in chans if c["type"] == 4}, {t["id"]: t for t in found}.values()
    top = sorted((c for c in chans if c["type"] in CHATS), key=lambda c: (cat.get(c.get("parent_id"), -1), c.get("position", 0)))
    return [x for c in top for x in [c, *sorted((t for t in threads if t.get("parent_id") == c["id"]), key=lambda t: -int(t["id"]))]]


async def imports(a: argparse.Namespace) -> int:
    """`yerk import discord:<id>`: a chat's whole history into the day logs through the one import above, with no room
    made; `discord-guild:<id>`: every chat on the server but those a room covers (its channel or watch) and those in
    [import] skip. A line is filed under discord:<id>, labelled with the chat's name, class private, unless [import]
    classes in yerkd.toml gives the id "shared" or "room:<a room's id>" (that room's id and class, so behind its wall,
    its people `person`); a chat a room covers is filed as that room files it. Each chat is said as it is done, one
    that fails said and the rest carried on. --dry-run reads and counts and writes nothing: on a server, the inventory
    (a chat it cannot read counted by Discord's own thread count where there is one); on one chat, also every line.
    `imessage:<chat.db>` and `gmail`: a person's texts and mail, as files; `openclaw:<workspace dir>`: a box's notes (sources.py)."""
    if a.source.partition(":")[0] in ("imessage", "gmail", "openclaw"):
        from . import sources
        return sources.imports(a)
    priv, state, dry = private_dir(a.private), state_dir(a.state), a.dry_run
    conf = load_toml(priv / "yerkd.toml")
    d, rs, s, imp = conf["discord"], rooms(priv), memory.settings(priv, state, dict(conf.get("memory", {}))), conf.get("import", {})
    ids, covers = {room_id(n, c): n for n, c in rs.items()}, {str(c[k]): n for n, c in rs.items() for k in ("channel", "watch") if c.get(k)}
    classes, skip = {str(k): str(v) for k, v in imp.get("classes", {}).items()}, {str(x) for x in imp.get("skip", [])}
    wrong = [k for k, v in classes.items() if v not in ("private", "shared") and not (v.startswith("room:") and v[5:] in ids)]
    kind, _, cid = a.source.partition(":")
    if wrong or kind not in ("discord", "discord-guild") or not cid.isdigit():
        print(f"yerkd.toml [import] classes: {', '.join(wrong)}: each is private, shared or room:<the id of a room in rooms.toml>"
              if wrong else "yerk import takes discord:<channel or thread id>, discord-guild:<guild id>, imessage:<chat.db>, gmail "
              "or openclaw:<workspace dir>",
              file=sys.stderr)
        return 2
    since = datetime.fromisoformat(a.since).replace(tzinfo=s.tz) if a.since else SINCE
    day = lambda i: f"{discord.utils.snowflake_time(int(i)).astimezone(s.tz):%Y-%m-%d}"     # a Discord id's day, in the install's zone
    if a.files and not dry:
        (priv / "attachments").mkdir(mode=0o700, exist_ok=True)
    walled: set[str] = set()                        # channels the bot cannot read: their threads are not asked for
    client, read, msgs, new, failed = await login(priv, d), 0, 0, 0, 0
    try:
        http: Any = client.http
        chats = await chats_of(http, cid) if kind == "discord-guild" else [await http.get_channel(cid)]
        names = {str(c["id"]): c["name"] for c in chats}
        for c in chats:
            ch, room, pid, thread = str(c["id"]), covers.get(f"discord:{c['id']}"), str(c.get("parent_id") or ""), c["type"] in (10, 11, 12)
            v = classes.get(ch, "private")
            label, rid, cls = (room, room_id(room, rs[room]), memory.room_class(rs[room])) if room else (
                c["name"], *((v[5:], "room") if v.startswith("room:") else (f"discord:{ch}", v)))
            where = f"{'  ' if thread else ''}#{c['name']} {ch} ({CHATS.get(c['type'], 'chat')}{f' in #{names.get(pid, pid)}' if thread else ''})"
            about = (f"covered by {room}" if room else "in [import] skip" if ch in skip else "not covered") + f"; class {cls}" + (
                f" behind {ids[rid]}'s wall" if cls == "room" and rid in ids else "")
            if c["type"] in (15, 16) or kind == "discord-guild" and not dry and (room or ch in skip):
                print(f"{where}: {'a forum, its posts are the threads under it' if c['type'] in (15, 16) else 'left as it is'}; {about}", flush=True)
                continue
            mates = answers(state, ids[rid], rs[ids[rid]]) if cls == "room" and rid in ids else frozenset()
            log, n, why = memory.DailyLog(s.daily, s.tz, {label: (rid, cls)},       # who its room answers: each line's mark
                                          lambda _: context.filing(priv, state, rs, conf)(ids[rid]) if rid in ids else ""), None, \
                "its channel is not readable" if pid in walled else ""
            try:
                if not why:
                    n = await history(http, log, label, ch, {str(d["owner"]): "owner", **{str(p): "person" for p in mates}},
                                      priv / "attachments" / f"discord-{ch}" if a.files else None, since, dry)
            except Exception as e:                  # one chat's failure is said, and the rest go on
                status = e.status if isinstance(e, discord.HTTPException) else 0
                why = "Yerk's bot cannot read it (403)" if status == 403 else f"Discord said {status}" if status else f"{type(e).__name__}: {e}"
                walled |= {ch} if status == 403 else set()
            if n is None:
                failed += 1
                est = f"about {c['message_count']:,} messages by Discord's own thread count" if "message_count" in c else "how many unknown"
                last = f", last message {day(c['last_message_id'])}" if c.get("last_message_id") else ""
                print(f"{where}: not read, {why}; {est}; made {day(ch)}{last}; {about}", flush=True)
                continue
            read, msgs, new = read + 1, msgs + n["messages"], new + n["new"]
            span = f", {day(n['first'])} to {day(n['last'])}" if n["messages"] else ""
            saved = f"{n['saved']:,} {'to save' if dry else 'saved'}" if a.files else "named only"
            print(f"{where}: {n['messages']:,} messages{span}, {n['new']:,} {'to file' if dry else 'filed'}, "
                  f"{n['messages'] - n['new']:,} there already; {n['files']:,} files up to 25 MB, {saved}; {about}", flush=True)
            if dry and kind == "discord" and log.shown:
                print("\n".join(log.shown), flush=True)
    except discord.HTTPException as e:
        raise SystemExit(f"Discord said no (403): Yerk's bot cannot read {a.source}; let it in and run this again" if e.status == 403
                         else f"Discord said {e.status} to {a.source}: {e.text}") from None
    finally:
        await client.close()
    if kind == "discord-guild":
        cov, skipped = sum(f"discord:{c['id']}" in covers for c in chats), sum(str(c["id"]) in skip for c in chats)
        print(f"{len(chats)} chats: {read} read, {msgs:,} messages, {new:,} {'to file' if dry else 'filed'}; {failed} not read; "
              f"{cov} covered by a room; {skipped} in [import] skip")
    return 1 if failed else 0


def renamed(block: dict[str, Any], was: str, now: str) -> dict[str, Any]:
    """A block made like the room `was`, each mcp server's arg or env value that is exactly that room's name (a plug-in's
    --room, its YERK_ROOM) naming `now`, the new room, so its plug-ins serve it and not the room it was copied from; a
    path or any other value stays as copied."""
    def put(v: Any) -> Any:
        return now if v == was else v
    if not isinstance(mcp := block.get("mcp"), dict):
        return block
    out: dict[str, Any] = {}
    for name, s in mcp.items():
        if isinstance(s, dict):
            s = s | ({"args": [put(x) for x in s["args"]]} if isinstance(s.get("args"), list) else {})
            s = s | ({"env": {k: put(v) for k, v in s["env"].items()}} if isinstance(s.get("env"), dict) else {})
        out[name] = s
    return block | {"mcp": out}
