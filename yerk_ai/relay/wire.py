"""The gateway an install connects to, in Discord's own protocol, and the router that decides what goes down it. An install sees one
server, its own, and of that server's messages only those in the channels it asked for. An event for a server whose install is not
connected goes nowhere: nothing waits here, since the install reads a gap back from the channel's own history."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections import deque
from typing import TYPE_CHECKING, Any, NamedTuple

from aiohttp import WSMsgType, web

from .table import digest
from .upstream import ACK, DISPATCH, HEARTBEAT, HELLO, IDENTIFY, INVALID, RESUME

if TYPE_CHECKING:
    from .__main__ import Relay

log = logging.getLogger("yerk-relay")

REFUSED = 4004                                            # the code after which a Discord library does not come back
AGAIN, UNREADABLE, TOO_FAST, QUIET = 4000, 4002, 4008, 4009       # and four after which it does
FRAME = 8192                                              # a frame an install may send; Discord's own limit is 4,096 bytes
HAND = 1000                                               # frames on their way down one wire; an install this far behind starts again
TOKEN_LIFE = 15 * 60                                      # seconds an interaction's token lives, by Discord's own word
IN_ROOMS = ("MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_DELETE", "MESSAGE_DELETE_BULK")


class Handed(NamedTuple):
    """An interaction given to an install: a Discord library puts no key on its answer, so this is how the relay knows whose it is."""
    id: str
    install: str
    until: float


class Wire:
    """One connection of one install."""

    def __init__(self, wires: Wires, ws: web.WebSocketResponse) -> None:
        self.wires, self.relay, self.ws = wires, wires.relay, ws
        self.install, self.sent, self.over = "", 0, False
        self.out: asyncio.Queue[str] = asyncio.Queue(HAND)

    def say(self, op: int, d: Any, kind: str | None = None) -> None:
        """One frame on its way; an event gets this connection's own next number."""
        self.sent += op == DISPATCH
        try:
            self.out.put_nowait(json.dumps({"t": kind, "s": self.sent if op == DISPATCH else None, "op": op, "d": d}, separators=(",", ":")))
        except asyncio.QueueFull:
            self.relay.spawn(self.close(AGAIN))

    async def close(self, code: int) -> None:
        if not self.over:
            self.over = True
            self.wires.drop(self)
            try:
                async with asyncio.timeout(5):
                    await self.ws.close(code=code, drain=False)
            except TimeoutError:                          # it reads nothing any more: the connection ends with its handler
                pass

    async def _pump(self) -> None:
        try:
            while True:
                await self.ws.send_str(await self.out.get())
        except (ConnectionError, RuntimeError):           # closed under it: `run` ends the wire
            pass

    async def run(self) -> None:
        """From HELLO to the end. The install identifies in time, with a key the table knows, then keeps its heartbeat up. One that is late may
        come back: a Discord library waits five seconds of its own before any IDENTIFY but its first, and connects again when its network is poor."""
        loop, beat = asyncio.get_running_loop(), self.wires.beat
        work, due = [asyncio.create_task(self._pump())], loop.time() + self.wires.patience
        frames: deque[float] = deque(maxlen=self.relay.limits.frames)     # when the last of them came
        self.say(HELLO, {"heartbeat_interval": int(beat * 1000)})
        try:
            while not self.over:
                try:
                    m = await self.ws.receive(timeout=max(0.001, due - loop.time()))
                except asyncio.TimeoutError:
                    return await self.close(QUIET)
                now = self.relay.clock.now()
                if len(frames) == frames.maxlen and now - frames[0] < 60:
                    return await self.close(TOO_FAST)
                frames.append(now)
                try:
                    frame = json.loads(m.data if m.type is WSMsgType.TEXT else "")
                    op, d = frame["op"], frame.get("d")
                except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
                    return await self.close(UNREADABLE)
                if op == HEARTBEAT:                       # a Discord library sends its first before it identifies
                    self.say(ACK, None)
                    due = loop.time() + 2 * beat if self.install else due
                elif op == RESUME:                        # nothing was kept to resume from: it identifies again and reads the gap back
                    self.say(INVALID, False)
                elif op == IDENTIFY and not self.install:
                    key = d.get("token") if isinstance(d, dict) else None
                    install = digest(key.removeprefix("Bot ").strip()) if isinstance(key, str) else ""
                    if self.relay.table.server(install) is None:
                        return await self.close(REFUSED)
                    self.install, due = install, loop.time() + 2 * beat
                    work.append(self.relay.spawn(self._greet()))
        finally:
            for task in work:
                task.cancel()

    async def _greet(self) -> None:
        """READY, then its server, read first so that the two go together. One Discord does not give stays READY's `unavailable`, and is asked
        for again until it comes."""
        up, table, wait = self.relay.up, self.relay.table, 5.0
        await up.ready.wait()
        server = table.server(self.install)
        whole = await self._server(server) if server else None
        if server is None or self.over or table.server(self.install) != server:          # unpaired while it was read
            return await self.close(REFUSED)
        self.say(DISPATCH, {"v": 10, "user": up.user, "guilds": [{"id": server, "unavailable": True}], "session_id": secrets.token_hex(16),
                            "resume_gateway_url": self.relay.wss, "application": up.app}, "READY")
        self.wires.join(self)
        while whole is None:
            await asyncio.sleep(wait * up.retry)
            whole, wait = await self._server(server), min(wait * 2, 300.0)
        self.say(DISPATCH, whole, "GUILD_CREATE")

    async def _server(self, server: str) -> dict[str, Any] | None:
        """The server as Discord's GUILD_CREATE has it, put together now from three reads and kept nowhere."""
        reads = (f"/guilds/{server}", f"/guilds/{server}/channels", f"/guilds/{server}/threads/active")
        answers = await asyncio.gather(*(self.relay.read(self.install, p, counted=True) for p in reads))
        guild, channels, active = (json.loads(a.body) if a.status == 200 else None for a in answers)
        if guild is None or channels is None or active is None:
            return None
        self.relay.up.note(server, [*channels, *active["threads"]])
        return {**guild, "channels": channels, "threads": active["threads"], "unavailable": False}


class Wires:
    """Every install's connection, and what is held in memory for an install: the channels it asked to hear, the interactions it was handed."""

    def __init__(self, relay: Relay, beat: float, patience: float) -> None:
        self.relay, self.beat, self.patience = relay, beat, patience
        self.open: set[Wire] = set()
        self.live: dict[str, Wire] = {}                   # install -> the one connection that was given its READY last
        self.rooms: dict[str, frozenset[str]] = {}
        self.handed: dict[str, Handed] = {}               # an interaction's token -> whose it is

    async def accept(self, request: web.Request) -> web.WebSocketResponse:
        """GET /gateway."""
        ws = web.WebSocketResponse(max_msg_size=FRAME, compress=False, timeout=2.0)
        await ws.prepare(request)
        self.open.add(wire := Wire(self, ws))
        try:
            await wire.run()
        finally:
            self.open.discard(wire)
            self.drop(wire)
        return ws

    def join(self, wire: Wire) -> None:
        """The wire has its READY: it is its install's one connection now, and an older one is closed."""
        old, self.live[wire.install] = self.live.get(wire.install), wire
        if old:
            self.relay.spawn(old.close(REFUSED))
        log.info("🟢 install %s connected", wire.install[:8])
        with self.relay.saving():
            self.relay.table.seen(wire.install)

    def drop(self, wire: Wire) -> None:
        """The wire is closing: nothing goes down it from here on, and a person's tap is answered as for any install that is away."""
        if self.live.get(wire.install) is wire:
            del self.live[wire.install]
            log.info("⚪ install %s closed", wire.install[:8])

    async def leave(self, install: str) -> None:
        """The install's server is no longer its own: its connection closed for good, and what was held for it gone."""
        self.rooms.pop(install, None)
        self.handed = {t: h for t, h in self.handed.items() if h.install != install}
        await asyncio.gather(*(w.close(REFUSED) for w in [*self.open] if w.install == install))

    def route(self, kind: str, d: dict[str, Any]) -> None:
        """One event of Discord's to the install whose server it happened in, or nowhere."""
        server, spawn = d.get("id") if kind in ("GUILD_CREATE", "GUILD_UPDATE", "GUILD_DELETE") else d.get("guild_id"), self.relay.spawn
        if kind == "GUILD_DELETE" and not d.get("unavailable"):                  # the bot is out of it; `unavailable` is an outage of Discord's
            spawn(self.relay.forget(str(server)))
        if server and kind == "INTERACTION_CREATE" and d["type"] in (2, 4) and d["data"].get("name") in ("pair", "unpair"):
            spawn(self.relay.pairing.typed(d))                                   # the relay's own two commands
            return
        if (install := self.relay.table.install(str(server))) is None:
            return
        wire = self.live.get(install)
        if kind in IN_ROOMS:
            if str(d.get("channel_id")) not in self.rooms.get(install, ()):
                return
        elif kind == "INTERACTION_CREATE":
            if wire is None:
                spawn(self.relay.pairing.offline(d))
                return
            now = self.relay.clock.now()
            while self.handed and self.handed[first := next(iter(self.handed))].until <= now:
                del self.handed[first]
            self.handed[str(d["token"])] = Handed(str(d["id"]), install, now + TOKEN_LIFE)
        elif not (kind.startswith(("CHANNEL_", "THREAD_")) or kind in ("GUILD_CREATE", "GUILD_UPDATE")):
            return
        if wire:
            wire.say(DISPATCH, d, kind)
