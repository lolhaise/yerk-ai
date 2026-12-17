"""The gateway an install connects to, in Discord's own protocol, and the router that decides what goes down it. An install sees one
server, its own, and of that server's messages only those in the channels it asked for. An event for a server whose install is not
connected goes nowhere: nothing waits here, since the install reads a gap back from the channel's own history. What happens to its channels
themselves is in no history: that waits the moment an install needs to be given its server."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aiohttp import WSMsgType, web

from .limits import Load, Meter
from .table import digest
from .upstream import ACK, DISPATCH, HEARTBEAT, HELLO, IDENTIFY, INVALID, RESUME

if TYPE_CHECKING:
    from .__main__ import Relay

log = logging.getLogger("yerk-relay")

REFUSED = 4004                                            # the code after which a Discord library does not come back
AGAIN, UNREADABLE, TOO_FAST, QUIET = 4000, 4002, 4008, 4009       # and four after which it does
FRAME = 8192                                              # a frame an install may send; Discord's own limit is 4,096 bytes
PART, PARTS = 128 * 1024, 40                              # a connect costs a turn for each so many bytes of its server, so many turns at most
FLUSH = 5.0                                               # seconds a wire that is closed has to read what it was sent
TOKEN_LIFE = 15 * 60                                      # seconds an interaction's token lives, by Discord's own word
IN_ROOMS = ("MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_DELETE", "MESSAGE_DELETE_BULK")
OF_SERVER = ("CHANNEL_", "THREAD_", "GUILD_UPDATE")       # how the events begin that change what a GUILD_CREATE holds


def dumped(d: Any) -> bytes:
    return json.dumps(d, separators=(",", ":")).encode()


@dataclass
class Handed:
    """An interaction given to an install: a Discord library puts no key on its answer, so this is how the relay knows whose it is."""
    id: str
    install: str
    until: float
    first: bool = True                                    # no answer to it has come yet, which Discord gives three seconds


class Wire:
    """One connection of one install."""

    def __init__(self, wires: Wires, ws: web.WebSocketResponse) -> None:
        self.wires, self.relay, self.ws = wires, wires.relay, ws
        self.install, self.sent, self.over = "", 0, False
        self.load = Load(Meter(wires.relay.limits))       # no one's until it identifies
        self.behind = 0                                   # bytes of events on their way to it, or that wait for its server
        self.out: asyncio.Queue[tuple[bytes, str | None]] = asyncio.Queue()
        self.meanwhile: list[tuple[str, bytes]] | None = []      # what its server's channels did before it was given them; None once it was

    def say(self, op: int, d: Any, kind: str | None = None) -> None:
        self._send(op, dumped(d), kind)

    def _send(self, op: int, d: bytes, kind: str | None = None) -> None:
        """One frame on its way; an event gets this connection's own next number."""
        self.sent += op == DISPATCH
        frame = b'{"t":%s,"s":%s,"op":%d,"d":%s}' % (dumped(kind), dumped(self.sent if op == DISPATCH else None), op, d)
        self.out.put_nowait((frame, kind))
        self._count(kind, len(frame))

    def _count(self, kind: str | None, n: int) -> None:
        """`n` bytes of events more in the relay for this wire, or fewer; past its most it is closed. Its own server is as large as it is, and does not
        count against it."""
        if kind:
            self.load.add(n)
            self.behind += 0 if kind == "GUILD_CREATE" else n
            if self.behind > self.relay.limits.unread:
                self.relay.spawn(self.close(AGAIN))

    def tell(self, kind: str, d: Any) -> None:
        """An event of its server's. One that changes what its GUILD_CREATE holds waits for that, as text: it may have been read before this happened."""
        if self.meanwhile is None or not kind.startswith(OF_SERVER):
            self.say(DISPATCH, d, kind)
        else:
            self.meanwhile.append((kind, text := dumped(d)))
            self._count(kind, len(text))

    async def close(self, code: int) -> None:
        if not self.over:
            self.over = True
            self.wires.drop(self)
            self.load.drop()
            self.out, self.meanwhile = asyncio.Queue(), []       # what it has not taken is let go
            try:
                async with asyncio.timeout(FLUSH):
                    await self.ws.close(code=code, drain=False)
            except TimeoutError:                          # it reads nothing any more: `accept` ends the connection
                pass

    async def _pump(self) -> None:
        with contextlib.suppress(ConnectionError, RuntimeError):         # closed under it: `run` ends the wire
            while True:
                frame, kind = await self.out.get()
                await self.ws.send_frame(frame, WSMsgType.TEXT)
                self._count(kind, -len(frame))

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
                    if (server := self.relay.table.server(install)) is None:
                        return await self.close(REFUSED)
                    if (meter := self.relay.meter(server)).bucket.wait(now) > self.relay.limits.behind:        # over and over: no hours of it are owed
                        return await self.close(TOO_FAST)
                    self.install, self.load, due = install, Load(meter), loop.time() + 2 * beat
                    self.wires.wait(self)
                    work.append(self.relay.spawn(self._greet()))
        finally:
            for task in work:
                task.cancel()

    async def _greet(self) -> None:
        """READY, then its server, read first so that the two go together. One Discord does not give stays READY's `unavailable`, and is asked
        for again until it comes."""
        up, table, wait, ready = self.relay.up, self.relay.table, 5.0, False
        await up.ready.wait()
        server = table.server(self.install)
        while True:
            whole = await self._server(server) if server else None
            if server is None or self.over or table.server(self.install) != server:      # unpaired while it was read
                return await self.close(REFUSED)
            if not ready:
                self.say(DISPATCH, {"v": 10, "user": up.user, "guilds": [{"id": server, "unavailable": True}], "session_id": secrets.token_hex(16),
                                    "resume_gateway_url": self.relay.wss, "application": up.app}, "READY")
                self.wires.join(self)
                ready = True
            if whole is not None:
                break
            await asyncio.sleep(wait * up.retry)
            wait = min(wait * 2, 300.0)
        self._send(DISPATCH, whole, "GUILD_CREATE")
        missed, self.meanwhile = self.meanwhile or [], None
        for kind, d in missed:
            self._count(kind, -len(d))
            self._send(DISPATCH, d, kind)

    async def _server(self, server: str) -> bytes | None:
        """The server as Discord's GUILD_CREATE has it, put together now from three reads and kept nowhere. That is everyone's time: it costs the
        install turns by the length, and is done for one server at a time, with as long again between two for everyone else."""
        reads, loop = (f"/guilds/{server}", f"/guilds/{server}/channels", f"/guilds/{server}/threads/active"), asyncio.get_running_loop()
        answers = await asyncio.gather(*(self.relay.read(server, p, self.load) for p in reads))
        size = sum(len(a.body) for a in answers)
        async with self.wires.one:
            begun = loop.time()
            self.relay.meter(server).bucket.spend(self.relay.clock.now(), min(size // PART, PARTS))
            guild, channels, active = (json.loads(a.body) if a.status == 200 else None for a in answers)
            whole = None
            if guild is not None and channels is not None and active is not None:
                self.relay.up.note(server, [*channels, *active["threads"]])
                whole = dumped({**guild, "channels": channels, "threads": active["threads"], "unavailable": False})
            await asyncio.sleep(loop.time() - begun)
        self.load.add(-size)
        return whole


class Wires:
    """Every install's connection, and what is held in memory for an install: the channels it asked to hear, the interactions it was handed."""

    def __init__(self, relay: Relay, beat: float, patience: float) -> None:
        self.relay, self.beat, self.patience = relay, beat, patience
        self.open: set[Wire] = set()
        self.live: dict[str, Wire] = {}                   # install -> the one connection that was given its READY last
        self.waiting: dict[str, Wire] = {}                # install -> the one that waits for its READY
        self.rooms: dict[str, frozenset[str]] = {}
        self.handed: dict[str, Handed] = {}               # an interaction's token -> whose it is
        self.one = asyncio.Lock()                         # a server being put together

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
            wire.load.drop()
            loop = asyncio.get_running_loop()
            end = loop.time() + FLUSH
            while request.transport and request.transport.get_write_buffer_size():       # what it does not read would stay here for as long as it likes
                if loop.time() > end:
                    request.transport.abort()
                await asyncio.sleep(0.05)
        return ws

    def wait(self, wire: Wire) -> None:
        """The wire has identified. One of its install's that waits already is closed: held open, they would use up the relay's open files."""
        old, self.waiting[wire.install] = self.waiting.get(wire.install), wire
        if old:
            self.relay.spawn(old.close(AGAIN))

    def join(self, wire: Wire) -> None:
        """The wire has its READY: it is its install's one connection now, and an older one is closed."""
        self._waited(wire)
        old, self.live[wire.install] = self.live.get(wire.install), wire
        if old:
            self.relay.spawn(old.close(REFUSED))
        log.info("🟢 install %s connected", wire.install[:8])
        with self.relay.saving():
            self.relay.table.seen(wire.install)

    def drop(self, wire: Wire) -> None:
        """The wire is closing: nothing goes down it from here on, and a person's tap is answered as for any install that is away."""
        self._waited(wire)
        if self.live.get(wire.install) is wire:
            del self.live[wire.install]
            log.info("⚪ install %s closed", wire.install[:8])

    def _waited(self, wire: Wire) -> None:
        if self.waiting.get(wire.install) is wire:
            del self.waiting[wire.install]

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
        # the relay's own two commands, typed and sent: the bot's only global ones, where a server's own say whose they are
        if server and kind == "INTERACTION_CREATE" and d["type"] == 2 and d["data"].get("name") in ("pair", "unpair") and not d["data"].get("guild_id"):
            spawn(self.relay.pairing.typed(d))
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
        elif kind.startswith(OF_SERVER):
            if new := self.waiting.get(install):
                new.tell(kind, d)
        elif kind != "GUILD_CREATE":
            return
        if wire:
            wire.tell(kind, d)
