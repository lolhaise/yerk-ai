"""The `yerk-relay` command: the shared bot's relay put together and served. `yerk_ai/relay/__init__.py` says what it holds, passes and
keeps. It is for whoever runs the shared bot; a person with Yerk AI on their own computer never runs it."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import re
import signal
import sys
from collections import Counter, deque
from collections.abc import Coroutine, Iterator, Sequence
from pathlib import Path
from typing import Any

from aiohttp import web

from . import upstream
from .body import BODY
from .limits import MIB, Clock, Limits, Line, Load, Meter
from .pairing import Pairing
from .rest import Rest, key_of, said
from .table import Refused, Table, digest
from .upstream import Answer, Upstream
from .wire import Wires

log = logging.getLogger("yerk-relay")
quiet = logging.getLogger("yerk-relay.http")              # aiohttp's own lines name an address and quote what it could not read
quiet.disabled = True
PATIENCE = 5.0                                            # seconds Discord has to answer whether it has shut the relay's address out
ASKS = (15.0, 30.0, 60.0)                                 # and after which it is asked again, once it has said so
LINES = 10                                                # different lines a second that anyone can cause


class Relay:
    """The parts tied together. Everything here but `table` is memory, gone with the program."""

    def __init__(self, state: Path, token: str, public: str, api: str = upstream.API, gateway: str = upstream.GATEWAY, clock: Clock | None = None,
                 limits: Limits = Limits(), beat: float = 41.25, patience: float = 10.0, wait: float = 60.0, retry: float = 1.0) -> None:
        self.clock, self.limits, self.port = clock or Clock(), limits, 0
        self.meters: dict[str, Meter] = {}                # a server -> what its install may ask, and what of it is here
        self.line = Line(limits.wide, self.clock, self._full)
        self.held = self.rising = 0                       # everyone's bytes here, and those of the bodies Discord is taking
        self.refusals: deque[float] = deque(maxlen=limits.address + 1)
        self.paged: list[str] = []                        # a server for each page a call of its met that no question has answered for yet
        self.shut = False                                 # whether Discord has shut the relay's address out
        self.asker: asyncio.Task[None] | None = None      # the one that asks
        self.relief: asyncio.Task[None] | None = None     # and the one that lets go of who holds most
        self.many = Counter[str]()                        # a line said once a second at most -> how often it was due since
        self.table = Table(state, self.clock)
        self.wss = f"ws{public.rstrip('/').removeprefix('http')}/gateway"        # https is wss, http ws
        self.wires, self.rest, self.pairing = Wires(self, beat, patience), Rest(self), Pairing(self, wait)
        self.up = Upstream(token, api, gateway, f"DiscordBot ({public}, 10)", self.clock, self.wires.route, self._greeted, retry)
        self.tasks: set[asyncio.Task[Any]] = set()
        self.ended: asyncio.Future[str]
        self.runner: web.AppRunner

    @web.middleware
    async def guard(self, request: web.Request, handler: Any) -> web.StreamResponse:
        """A call that fails inside the relay is logged by the kind of its failure alone: the text of one could hold what was in the call."""
        try:
            return await handler(request)
        except web.HTTPException as e:
            return said({"message": e.reason, "code": 0}, e.status)
        except Exception as e:
            self.often(f"🔴 a call failed inside the relay: {type(e).__name__}")
            return said({"message": "The relay failed", "code": 0}, 500)

    def spawn(self, work: Coroutine[Any, Any, Any]) -> asyncio.Task[None]:
        """Work of the relay's own beside the one that asks for it; a failure is logged by its kind."""
        async def run() -> None:
            try:
                await work
            except Exception as e:
                log.error("🔴 a task failed inside the relay: %s", type(e).__name__)
        self.tasks.add(task := asyncio.create_task(run()))
        task.add_done_callback(self.tasks.discard)
        return task

    def often(self, line: str) -> None:
        """A line that anyone can cause as often as they like: said once a second at most, with the count it stands for, and the ones that came
        most if there are many."""
        if not self.many:
            self.spawn(self._often())
        self.many[line] += 1

    async def _often(self) -> None:
        await asyncio.sleep(1)
        lines, self.many = self.many, Counter()
        for line, n in (most := lines.most_common(LINES)):
            log.info("%s: %d in a second", line, n)
        if more := lines.total() - sum(n for _, n in most):
            log.info("🔴 and %d more of other kinds in that second", more)

    @contextlib.contextmanager
    def saving(self) -> Iterator[None]:
        """A write of the table. One that fails is logged and changes nothing, here or on disk."""
        try:
            yield
        except OSError as e:
            log.error("🔴 the table could not be written: %s", type(e).__name__)

    def install(self, request: web.Request, paired: bool = True) -> str:
        """The install a call is from. One with no key is refused, and one whose key has no server unless it is here to be `paired`."""
        install = digest(key := key_of(request))
        if not key or paired and self.table.server(install) is None:
            raise web.HTTPUnauthorized
        return install

    def meter(self, server: str) -> Meter:
        if server not in self.meters:
            self.meters[server] = Meter(self.limits, self._hold)
        return self.meters[server]

    def _full(self, server: str, size: int) -> bool:
        """Whether a server's next call, with a body of `size`, has to wait on: its answers are not being taken, or Discord is taking as many large
        bodies as it may at once."""
        return (server in self.meters and self.meters[server].untaken > self.limits.untaken
                or size > MIB and self.rising + size > max(self.limits.rising, size))

    def rise(self, up: asyncio.Task[Answer], size: int) -> None:
        """A call that Discord has now. It is heard to its end whoever is let go meanwhile, and its body is in memory until then."""
        def done(_: object) -> None:
            self.tasks.discard(up)
            self.rising -= size
        self.rising += size
        self.tasks.add(up)
        up.add_done_callback(done)

    def _hold(self, n: int) -> None:
        """`n` bytes more in the relay for someone, or fewer. Past the most for everyone, who holds most is let go."""
        self.held += n
        if self.held > self.limits.memory and (self.relief is None or self.relief.done()):
            self.relief = self.spawn(self._relieve())

    async def _relieve(self) -> None:
        """The server that holds most is let go, and the next, until there is room: its wires are closed so that a library comes back, and its calls'
        connections dropped. An install that reads what it is sent holds next to nothing."""
        for server, meter in sorted(self.meters.items(), key=lambda m: m[1].held, reverse=True):
            if self.held <= self.limits.memory:
                break
            log.warning("🟠 let go: install %s, with %d of the %d MiB the relay holds", (self.table.install(server) or "unpaired")[:8],
                        meter.held // MIB, self.held // MIB)
            for wire in [w for w in self.wires.open if w.load.meter is meter]:
                self.spawn(wire.close(upstream.AGAIN))
            for call in [c for c in meter.calls if c]:
                call.cancel()
            await asyncio.sleep(0.01)                     # they end

    async def call(self, server: str | None, method: str, path: str, query: str = "", body: Sequence[bytes | memoryview] = (), kind: str = "",
                   bot: bool = True) -> Answer:
        """Every call to Discord but the question of `_asked` is made here and its answer counted, for the server it was made for (None: the relay's
        own) and for everyone."""
        answer = await self.up.call(method, path, query, body, kind, bot)
        if server:
            self.meter(server).flow.spend(self.clock.now(), len(answer.body))
        if (answer.status in (401, 403) or answer.status == 429 and answer.header("x-ratelimit-scope") != "shared"
                or answer.status == 404 and not bot):     # an interaction Discord does not know: it holds that against who asks again
            self._refused(server, answer)
        return answer

    def _refused(self, server: str | None, answer: Answer) -> None:
        """One of the 10,000 refusals in ten minutes after which Discord shuts the relay's address out, and everyone with it. It is held against the
        server whose call met it, unless it speaks to everyone. A page that is no answer of Discord's API may be either: Discord is asked. A `shared`
        429 is no one's doing and is not counted."""
        self.refusals.append(now := self.clock.now())
        if answer.everyones():
            self._shut(now, wait := answer.wait(ASKS[-1]))
            if wait == ASKS[-1]:
                self._ask(wait)
        elif answer.status != 404 and answer.read() is None:
            self.paged += [server] if server else []
            self._ask()
        elif server:
            self._against(server)

    def _against(self, server: str) -> None:
        """A refusal held against a server: it is paused long before Discord shuts everyone out, and sooner once all of them add up to half of that."""
        now, limits = self.clock.now(), self.limits
        half = len(self.refusals) > limits.address and self.refusals[0] > now - limits.pause
        most = limits.tight if half else limits.refused
        if self.meter(server).refusal(now, most):
            log.warning("🟠 paused: install %s, after %d refusals of Discord's", (self.table.install(server) or "unpaired")[:8], most)

    def _shut(self, now: float, wait: float) -> None:
        if self.line.held <= now:
            log.warning("🟠 every call waits: Discord refused the whole bot, or the relay's address")
        self.line.hold(now + wait)

    def _ask(self, after: float = 0.0) -> None:
        if self.asker is None or self.asker.done():
            self.asker = self.spawn(self._asked(after))

    async def _asked(self, wait: float) -> None:
        """Whether Discord has shut the relay's address out. One odd call may bring a page on itself alone, so before anyone waits Discord is asked one
        plain question, without the token and outside the line, one at a time: each answers for every page that came before it was sent. While it is
        refused everyone waits, an interaction's answer too; silence says nothing of the address."""
        tries = 0
        while True:
            await asyncio.sleep(wait * self.up.retry)
            paged, self.paged = self.paged, []
            answer = await self.up.call("GET", "/gateway", bot=False, within=PATIENCE)
            now, said = self.clock.now(), answer.read()
            if answer.status == 200 and said and said.get("url"):
                if self.shut:
                    self.shut, self.line.held, tries = False, now, 0
                    log.info("🟢 calls go on: Discord answers the relay's address")
                for server in paged:                      # each page was its own call's
                    self._against(server)
                if not self.paged:
                    return
                wait = 0.0
            elif answer.status in (401, 403, 429) and (said is None or answer.everyones()):
                self.refusals.append(now)
                self.shut, wait, tries = True, answer.wait(ASKS[min(tries, 2)]), tries + 1
            else:
                self.paged, wait = paged + self.paged, PATIENCE
            if self.shut:
                self._shut(now, wait + PATIENCE)

    async def own(self, method: str, path: str, body: bytes = b"", server: str | None = None) -> Answer:
        """A call of the relay's own with the bot's token, in its turn. One for a server is not made when that was paused, or was no more the same
        install's, by then, nor when it had none as this began: whoever asked for it looked a step of the loop earlier, and an unpairing fits between."""
        install = self.table.install(server) if server else None
        await self.line.turn(server or "")
        if server and (install is None or self.meter(server).paused(self.clock.now()) or self.table.install(server) != install):
            return Answer(502, b"", {})
        return await self.call(server, method, path, body=[body] if body else (), kind="application/json" if body else "")

    async def read(self, server: str, path: str, load: Load | None = None) -> Answer:
        """One the relay makes for a server's install: a channel the map does not hold, or that server at a connect, with the `load` of the wire that
        waits for it, which takes a turn in the bucket as its own calls do, so that one connecting over and over slows itself alone."""
        if load:
            await asyncio.sleep(self.meter(server).bucket.take(self.clock.now()))
        answer = await self.own("GET", path, server=server)
        if load:
            load.add(len(answer.body))
        return answer

    async def forget(self, server: str) -> bool:
        """A server's row out and its install's connection closed for good; False when the table could not be written."""
        install, done = None, False
        with self.saving():
            install, done = self.table.forget(server), True
        if install:
            log.info("⚪ unpaired: install %s", install[:8])
            await self.wires.leave(install)
        return done

    def sweep(self) -> None:
        """Once at start and once a day: the rows of installs not seen for 90 days, and the meters of servers with no install, but for one that
        still counts."""
        with self.saving():
            for install in self.table.sweep(self.wires.live):
                log.info("⚪ forgotten: install %s, not seen for 90 days", install[:8])
        self.meters = {s: m for s, m in self.meters.items() if s in self.table.rows or m.counts(self.clock.now())}

    async def _days(self) -> None:
        while day := self.clock.today():
            self.sweep()
            while day == self.clock.today():
                await asyncio.sleep(600)

    def _greeted(self, again: bool) -> None:
        log.info("🟢 upstream ready: %d servers paired", len(self.table.rows))
        self.spawn(self.pairing.commands())
        for wire in self.wires.live.values() if again else ():    # what came meanwhile is lost: an install that connects again reads it back
            wire.say(upstream.RECONNECT, None)

    async def _upstream(self) -> None:
        while not self.ended.done():
            try:
                self.ended.set_result(await self.up.run())
            except Exception as e:                        # a fault of the relay's own: begun again, since everyone's Yerk is behind it
                log.error("🔴 the connection to Discord failed: %s", type(e).__name__)
                await asyncio.sleep(10 * self.up.retry)

    async def start(self, host: str, port: int) -> None:
        app = web.Application(client_max_size=BODY, middlewares=[self.guard])
        app.add_routes([
            web.get("/gateway", self.wires.accept), web.route("*", "/api/v10/{call:.*}", self.rest.handle), web.post("/relay/v1/pair", self.pairing.ask),
            web.get("/relay/v1/pair", self.pairing.wait_for), web.delete("/relay/v1/pair", self.pairing.undo), web.put("/relay/v1/rooms", self.rest.rooms),
            web.get("/relay/v1/mode", self.rest.mode), web.get("/relay/v1/health", self.rest.health)])
        self.ended = asyncio.get_running_loop().create_future()
        await self.up.open()
        # No access log: it would be a list of channel ids. The sender of a body refused unread has a quarter of a second to see why, and a body
        # that came packed stays so, which no one reads: unpacked it could be a thousand times its length.
        self.runner = web.AppRunner(app, access_log=None, logger=quiet, shutdown_timeout=1.0, lingering_time=0.25, auto_decompress=False)
        await self.runner.setup()
        await web.TCPSite(self.runner, host, port).start()
        self.port = self.runner.addresses[0][1]
        log.info("🟢 relay started")
        self.spawn(self._upstream())
        self.spawn(self._days())

    async def stop(self) -> None:
        """Every connection closed so that its install comes back by itself, and nothing left running."""
        await asyncio.gather(*(w.close(1001) for w in [*self.wires.open]))
        for task in [*self.tasks]:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.line.close()
        await self.runner.cleanup()
        await self.up.http.close()


def read_token(path: Path) -> str:
    """The bot's token, read once. A file any other user of the machine can read is refused: the token is the whole bot."""
    try:
        with open(path) as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                raise Refused("🔴 not started: other users can read the token file; give it to one user alone (chmod 600)")
            token = f.read().strip()
    except (OSError, UnicodeDecodeError) as e:
        raise Refused(f"🔴 not started: the token file could not be read ({type(e).__name__})") from None
    if not re.fullmatch(r"[!-~]+", token):
        raise Refused("🔴 not started: the token file holds no token")
    return token


def address(text: str) -> tuple[str, int]:
    """HOST:PORT, an IPv6 host in brackets."""
    host, _, port = text.rpartition(":")
    if not host or not port.isdigit() or int(port) > 65535:
        raise argparse.ArgumentTypeError("HOST:PORT, like 127.0.0.1:8080")
    return host.strip("[]"), int(port)


def web_url(text: str) -> str:
    if not text.startswith(("https://", "http://")) or any(c in text for c in " ?#"):
        raise argparse.ArgumentTypeError("a URL that starts with https://")
    return text.rstrip("/")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="yerk-relay", description="The shared Yerk bot's relay, for whoever runs that bot: it hands each server's "
                                 "messages to the one Yerk paired with it and keeps none of them. Nobody needs it to run Yerk AI with a bot of their own.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the relay until it is stopped; it exits with 2 when starting it again would not help")
    s.add_argument("--state", metavar="DIR", type=Path, required=True, help="the folder for servers.json, the one file it writes; made private to this user")
    s.add_argument("--token-file", metavar="FILE", type=Path, required=True, help="the file that holds the bot's token, which no other user may read")
    s.add_argument("--listen", metavar="HOST:PORT", type=address, required=True, help="where installs reach it, behind a web server that adds TLS")
    s.add_argument("--public-url", metavar="URL", type=web_url, required=True, help="the address installs are given for it, like https://relay.example")
    s.add_argument("--memory", metavar="MIB", type=int, default=Limits.memory // MIB, help="how much it may hold of what is on its way for everyone together, "
                   "past which the server that holds most is let go; the program itself comes on top (default: %(default)s)")
    s.add_argument("--discord-api", metavar="URL", default=upstream.API, help="another address for Discord's REST API, for a test")
    s.add_argument("--discord-gateway", metavar="URL", default=upstream.GATEWAY, help="another address for Discord's gateway, for a test")
    return ap


async def serve(relay: Relay, host: str, port: int) -> int:
    """Until a signal stops it (0) or Discord says the bot may not connect (2)."""
    loop, stop = asyncio.get_running_loop(), asyncio.Event()
    loop.set_exception_handler(lambda _, what: relay.often(f"🔴 a task failed inside the relay, {type(what.get('exception')).__name__}"))
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    try:
        await relay.start(host, port)
        relay.ended.add_done_callback(lambda _: stop.set())
        await stop.wait()
        if refused := relay.ended.done():
            log.error("🔴 relay stopped: %s", relay.ended.result())
    finally:
        await relay.stop()
    return 2 if refused else 0


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        limits = Limits(memory=a.memory * MIB)
        return asyncio.run(serve(Relay(a.state, read_token(a.token_file), a.public_url, a.discord_api, a.discord_gateway, limits=limits), *a.listen))
    except (OSError, Refused) as e:
        print(e if isinstance(e, Refused) else f"🔴 not started: the state folder or the address could not be used ({type(e).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
