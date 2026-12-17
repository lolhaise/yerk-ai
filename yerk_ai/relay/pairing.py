"""How a server becomes an install's: a code made for the install's key, shown on that person's computer and typed into the server by
someone who manages it. The code goes from the computer to the server and never back: one shown in a server could be typed into anyone's
Yerk, which would then read that server. Codes live in memory, for ten minutes and one use."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from aiohttp import web

from . import words
from .rest import said
from .table import OWN, digest

if TYPE_CHECKING:
    from .__main__ import Relay

log = logging.getLogger("yerk-relay")

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"              # no 0, O, 1 or I: a person reads it off one screen onto another
CODE_LIFE = 600
CODES = 10_000                                            # live at once; past it a new one waits
MANAGE, ADMIN = 1 << 5, 1 << 3                            # Manage Server and Administrator, as a member's permissions hold them
PERMISSIONS = 274878008384                                # what the invite asks: see, post and read back, react, attach files
EPHEMERAL = 1 << 6
SERVERS_ONLY = {"type": 1, "default_member_permissions": str(MANAGE), "contexts": [0], "integration_types": [0]}
COMMANDS = [                                              # the bot's only global commands; a server's own are its install's to write
    {**SERVERS_ONLY, "name": "pair", "description": words.PAIR_ABOUT,
     "options": [{"type": 3, "name": "code", "description": words.CODE_ABOUT, "required": True}]},
    {**SERVERS_ONLY, "name": "unpair", "description": words.UNPAIR_ABOUT}]


@dataclass
class Asked:
    """One install's code, and where it was typed once it has been."""
    install: str
    code: str
    until: float
    paired: dict[str, str] = field(default_factory=dict)


class Pairing:
    def __init__(self, relay: Relay, wait: float) -> None:
        self.relay, self.wait, self.put = relay, wait, False
        self.asked: dict[str, Asked] = {}                 # install -> its one code
        self.news = asyncio.Event()                       # set, and another put in its place, each time a server is paired

    async def commands(self) -> None:
        """/pair and /unpair, put once a start."""
        if not self.put:
            answer = await self.relay.own("PUT", f"/applications/{self.relay.up.app['id']}/commands", json.dumps(COMMANDS).encode())
            self.put = answer.status == 200
            if not self.put:
                log.error("🔴 /pair and /unpair could not be put: Discord answered %d", answer.status)

    def _live(self) -> dict[str, Asked]:
        now = self.relay.clock.now()
        self.asked = {i: a for i, a in self.asked.items() if a.until > now}
        return self.asked

    async def ask(self, request: web.Request) -> web.Response:
        """POST /relay/v1/pair: a new code for this key, in place of an older one, and the link that adds the bot to a server."""
        install = self.relay.install(request, paired=False)
        if not self.relay.up.ready.is_set() or len(self._live()) >= CODES:
            return said({"message": "Not now: try again in a minute", "code": 0}, 503)
        taken, code = {a.code for a in self.asked.values()}, ""
        while not code or code in taken:
            code = "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(2))
        self.asked[install] = Asked(install, code, self.relay.clock.now() + CODE_LIFE)
        invite = (f"https://discord.com/oauth2/authorize?client_id={self.relay.up.app['id']}&scope=bot+applications.commands"
                  f"&permissions={PERMISSIONS}&integration_type=0")
        return said({"code": code, "expires_in": CODE_LIFE, "invite": invite})

    async def wait_for(self, request: web.Request) -> web.Response:
        """GET /relay/v1/pair: held until this key's code is typed, a minute at most. Where it was typed and by whom stays in memory as long
        as the code would have, for an install whose answer was lost on the way; after that the server alone is known."""
        install, table = self.relay.install(request, paired=False), self.relay.table
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(self.wait):
                while table.server(install) is None:
                    await self.news.wait()
        if (server := table.server(install)) is None:
            return said({"paired": False})
        asked = self._live().get(install)
        return said({"paired": True, "guild": server, "channel": None, "user": None, **(asked.paired if asked else {})})

    async def undo(self, request: web.Request) -> web.Response:
        """DELETE /relay/v1/pair: the install gives its server up."""
        if not await self.relay.forget(self.relay.table.servers[self.relay.install(request)]):
            return said({"message": "Not saved: try again in a minute", "code": 0}, 503)
        return said({"paired": False})

    async def typed(self, d: dict[str, Any]) -> None:
        """/pair or /unpair, typed in a server: done or refused, and one answer only the person who typed it sees."""
        server, member, pair = str(d["guild_id"]), d.get("member") or {}, d["data"]["name"] == "pair"
        if not int(member.get("permissions") or 0) & (MANAGE | ADMIN):
            log.info("🔴 not %s: typed by someone who does not manage the server", "paired" if pair else "unpaired")
            line = words.NOT_MANAGER
        elif pair:
            code = next((str(o.get("value", "")) for o in d["data"].get("options", []) if o.get("name") == "code"), "")
            where = {"guild": server, "channel": str(d.get("channel_id")), "user": str((member.get("user") or {}).get("id"))}
            line = self._pair(where, "".join(c for c in code.upper() if c.isalnum()))
        elif self.relay.table.install(server) is None:
            line = words.NOT_PAIRED
        else:
            line = words.UNPAIRED if await self.relay.forget(server) else words.NOT_SAVED
        await self.tell(d, line)

    def _pair(self, where: dict[str, str], code: str) -> str:
        """Every check and the row with no wait in between, so two codes typed at once cannot both have one server."""
        table, server, person = self.relay.table, where["guild"], digest(where["user"])
        asked = next((a for a in self._live().values() if a.code and a.code.replace("-", "") == code), None)
        line = (words.SERVER_TAKEN if table.install(server) is not None else words.NO_CODE if asked is None
                else words.INSTALL_TAKEN if table.server(asked.install) is not None else words.THREE if table.has(person) >= OWN else words.NOT_SAVED)
        if asked and line == words.NOT_SAVED:
            with self.relay.saving():
                table.pair(server, asked.install, person)
                asked.code, asked.paired, line = "", where, words.PAIRED     # spent
                self.news.set()
                self.news = asyncio.Event()
        log.info("%s: %s", "🟢 paired" if line == words.PAIRED else "🔴 not paired", f"install {asked.install[:8]}" if asked else "no live code")
        return line

    async def offline(self, d: dict[str, Any]) -> None:
        """Anything else typed or tapped in a server whose install is not connected, answered inside the three seconds Discord gives."""
        await self.tell(d, words.OFFLINE)

    async def tell(self, d: dict[str, Any], line: str) -> None:
        """The one answer to an interaction the relay takes itself, seen by the person alone; a list of suggestions has no line, only none."""
        body = {"type": 4, "data": {"content": line, "flags": EPHEMERAL, "allowed_mentions": {"parse": []}}}
        body = {"type": 8, "data": {"choices": []}} if d["type"] == 4 else body
        path = f"/interactions/{quote(str(d['id']), safe='')}/{quote(str(d['token']), safe='')}/callback"
        if self.relay.shut:                               # its three seconds are over before Discord may be asked again
            return
        answer = await self.relay.call(None, "POST", path, body=[json.dumps(body).encode()], kind="application/json", bot=False)
        if answer.status >= 300:
            log.error("🔴 an answer to a person was not taken: Discord answered %d", answer.status)
