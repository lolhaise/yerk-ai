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
from collections.abc import Coroutine, Iterator
from pathlib import Path
from typing import Any

from aiohttp import web

from . import upstream
from .limits import Clock, Limits, Meter, Second
from .pairing import Pairing
from .rest import BODY, Rest, key_of, said
from .table import Refused, Table, digest
from .upstream import Answer, Upstream
from .wire import Wires

log = logging.getLogger("yerk-relay")
quiet = logging.getLogger("yerk-relay.http")              # aiohttp's own lines name an address and quote what it could not read
quiet.disabled = True


@web.middleware
async def guard(request: web.Request, handler: Any) -> web.StreamResponse:
    """A call that fails inside the relay is logged by the kind of its failure alone: the text of one could hold what was in the call."""
    try:
        return await handler(request)
    except web.HTTPException as e:
        return said({"message": e.reason, "code": 0}, e.status)
    except Exception as e:
        log.error("🔴 a call failed inside the relay: %s", type(e).__name__)
        return said({"message": "The relay failed", "code": 0}, 500)


class Relay:
    """The parts tied together. Everything here but `table` is memory, gone with the program."""

    def __init__(self, state: Path, token: str, public: str, api: str = upstream.API, gateway: str = upstream.GATEWAY, clock: Clock | None = None,
                 limits: Limits = Limits(), beat: float = 41.25, patience: float = 10.0, wait: float = 60.0, retry: float = 1.0) -> None:
        self.clock, self.limits, self.port = clock or Clock(), limits, 0
        self.second, self.meters = Second(limits.wide), dict[str, Meter]()
        self.table = Table(state, self.clock)
        self.wss = f"ws{public.rstrip('/').removeprefix('http')}/gateway"        # https is wss, http ws
        self.wires, self.rest, self.pairing = Wires(self, beat, patience), Rest(self), Pairing(self, wait)
        self.up = Upstream(token, api, gateway, f"DiscordBot ({public}, 10)", self.clock, self.wires.route, self._greeted, retry)
        self.tasks: set[asyncio.Task[None]] = set()
        self.ended: asyncio.Future[str]
        self.runner: web.AppRunner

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

    def meter(self, install: str) -> Meter:
        return self.meters.setdefault(install, Meter(self.limits))

    def count(self, install: str, answer: Answer) -> None:
        """Discord's answer to a call for this install: past so many refusals it is paused, before Discord shuts the relay's address out, and
        everyone with it. A `shared` 429 is no one's doing and Discord does not count it."""
        shared = any(k.lower() == "x-ratelimit-scope" and v == "shared" for k, v in answer.headers.items())
        if (answer.status in (401, 403) or answer.status == 429 and not shared) and self.meter(install).refusal(self.clock.now()):
            log.warning("🟠 paused: install %s, after %d refusals of Discord's", install[:8], self.limits.refused)

    async def own(self, method: str, path: str, body: bytes = b"") -> Answer:
        """A call of the relay's own with the bot's token, made when the bot's second has room for it."""
        await asyncio.sleep(self.second.take(self.clock.now()))
        return await self.up.call(method, path, body=body, kind="application/json" if body else "")

    async def read(self, install: str, path: str, counted: bool = False) -> Answer:
        """One the relay makes for an install: a channel the map does not hold, or its server at a connect, `counted` as its own calls are, so
        that one connecting over and over slows itself alone."""
        meter = self.meter(install)
        if meter.paused(self.clock.now()):
            return Answer(502, b"", {})
        if counted:
            await asyncio.sleep(meter.bucket.take(self.clock.now()))
        answer = await self.own("GET", path)
        self.count(install, answer)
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
        """Once at start and once a day: the rows of installs not seen for 90 days, and the meters of installs with no server."""
        with self.saving():
            for install in self.table.sweep(self.wires.live):
                log.info("⚪ forgotten: install %s, not seen for 90 days", install[:8])
        self.meters = {i: m for i, m in self.meters.items() if self.table.server(i)}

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
        app = web.Application(client_max_size=BODY, middlewares=[guard])
        app.add_routes([
            web.get("/gateway", self.wires.accept), web.route("*", "/api/v10/{call:.*}", self.rest.handle), web.post("/relay/v1/pair", self.pairing.ask),
            web.get("/relay/v1/pair", self.pairing.wait_for), web.delete("/relay/v1/pair", self.pairing.undo), web.put("/relay/v1/rooms", self.rest.rooms),
            web.get("/relay/v1/mode", self.rest.mode), web.get("/relay/v1/health", self.rest.health)])
        self.ended = asyncio.get_running_loop().create_future()
        await self.up.open()
        # no access log: it would be a list of channel ids; and the sender of a body refused unread has a second to see why
        self.runner = web.AppRunner(app, access_log=None, logger=quiet, shutdown_timeout=1.0, lingering_time=1.0)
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
    s.add_argument("--discord-api", metavar="URL", default=upstream.API, help="another address for Discord's REST API, for a test")
    s.add_argument("--discord-gateway", metavar="URL", default=upstream.GATEWAY, help="another address for Discord's gateway, for a test")
    return ap


async def serve(relay: Relay, host: str, port: int) -> int:
    """Until a signal stops it (0) or Discord says the bot may not connect (2)."""
    loop, stop = asyncio.get_running_loop(), asyncio.Event()
    loop.set_exception_handler(lambda _, what: log.error("🔴 a task failed inside the relay: %s", type(what.get("exception")).__name__))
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
        return asyncio.run(serve(Relay(a.state, read_token(a.token_file), a.public_url, a.discord_api, a.discord_gateway), *a.listen))
    except (OSError, Refused) as e:
        print(e if isinstance(e, Refused) else f"🔴 not started: the state folder or the address could not be used ({type(e).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
