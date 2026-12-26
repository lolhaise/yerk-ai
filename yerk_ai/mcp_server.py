# The server scaffold (handlers whose docstrings are the tool descriptions, registered on the
# official Python SDK) and the send tool's shape are adapted from Hermes Agent v0.22.2,
# mcp_serve.py (create_mcp_server, messages_send), https://github.com/NousResearch/hermes-agent
# Copyright (c) 2025 Nous Research. MIT License. See NOTICE.
"""Yerk AI's own MCP server, the tools every room is given beyond Claude Code's own, served over HTTP on this machine only: these tools (send,
unsend, hold, recall, read_memory, remember, worker, schedule, settings, transcribe, voice_note, seen, render, watch, transcripts, need, turn_down, text, email, delete,
github_state, page, texts, texting, attachments, zoom, show, people, saved, logins, setup, new_room, usage, codes, ask, form_file, config, picture; setup, new_room, usage,
ask, config and turn_down the owner's rooms' alone, config because only the owner's own words change Yerk's settings, new_room because no room writes rooms.toml or acts as the bot, usage because it shows every room and every account and no room
reads the ledger, ask because the other assistant it asks acts as the owner, turn_down because only the owner's word turns a need down). Transcribe, voice_note, watch, transcripts, text, email, github_state, attachments, unsend, ask
and saved are here and not plug-ins because the daemon has the network (github_state the token, unsend, ask and saved the bot) and a room's shell has none, saved
also because only the daemon reads the secrets and no room may, codes for both (the mailbox's login is a secret), logins because no room
writes the secrets folder, form_file because a room may have no shell to copy a file where its browser reads it, seen because no owner
room has a Write tool, render because LibreOffice needs a writable /tmp a room's sandbox does not give (and LaTeX a sandbox of its own, a shell or
none), delete because that sandbox mounts all but the room's folders read-only, zoom because ffmpeg in a room's shell waits on an approval no
one gives mid-turn, show because that shell reaches no screen, and picture because the box's image tool holds the owner's keys, which no room reads. A worker gets none of it: its own stdio server
(`worker_server`) carries `problem`, a line about a broken brief or machine written in its own folder, and, with [workers] yerk_tools, recall
and read_memory only; and it gets of its room's add-on servers those the room gives every worker (worker_addons) and those its start or its job
names.

Every endpoint (/mcp, /hook, /control) wants the `x-yerk-secret` header (restart test R3). Three
values open it: the install's secret (the CLI, the job units, the tests: everything), a room process's
own token (minted per process start and bound with its session in sessions.json: /hook and /mcp, and
the room's identity IS that binding, never a header a caller picks), and the worker secret (/control,
recall and read_memory only, so a worker holds nothing that starts a worker or schedules a job). A worker from a room
with people sends a token of its own instead (workers.Workers.token_room): the same two calls, for its own room alone,
whatever room a call names. A room's live page
(channels/page.py) is the one other caller: GET /page is the page itself, no data in it, open to a browser with no header,
and its calls under /page/ open with that room's page key only, which opens nothing else; /page/open, with no header,
trades a one-time ticket yerkd put in the address it opened on the owner's screen for that key, once. All of it is on
loopback; with [page] listen the page's routes alone are on the box's tailnet or LAN address too (Guard's `beside`).
Each room's process gets a config naming this one server with `alwaysLoad: true` and its token as the
header, passed with --strict-mcp-config. The same HTTP app answers the hooks.
"""
from __future__ import annotations

import hmac
import inspect
import json
import logging
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Awaitable, Callable, Iterator, Protocol

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response, StreamingResponse

from . import hidden, words
from .config import SECRET_HEADER as HEADER, TOLD_COST
from .mailcodes import MINUTES as CODE_MINUTES
from .memory import HEARD_BY, NOBODY, READ_LINES, RECALL_K
from .shape import PINS

log = logging.getLogger("yerk.http")
PAGE = "/page"                             # a room's live page (channels/page.py); its calls under PAGE + "/"
Auth = dict[str, str]                      # {"kind": install | room | worker, "room": the bound room or ""; a room's: session_id, audience}
RECALL = ("Search the owner's memory (daily logs, fact files, the curated file, open loops) by keywords\n"
          "and, where the install has a provider key, by meaning too, so a paraphrase finds the line.\n"
          "Each hit is the lines that carry the match and a `cite` (file:line). Cite every fact you use\n"
          "by its `cite`; read_memory(cite) reads on from it. A call gives twelve hits (k, 1 through 20): the first six as before and six more\n"
          "as one line each, read_memory(cite) to read on from one. A \"timeout\" status means busy, not down.\n"
          "`since` and `until` (each YYYY-MM-DD, either alone) keep the search to files named for a day in that range, both ends in it.\n"
          "Work them out from the clock line when the question names a day, a week, a month or a phrase like \"last Sunday\", and leave\n"
          "them out when it names no time.\n"
          "A range that reaches past today also returns `due`: the open dated lines due in it that this room may read, the soonest\n"
          "twelve, whatever the query's words. That list is what answers \"what is on that day\" or \"what do I have that week\", and an\n"
          "empty one means nothing on file is due then.")
# the rule shape `remember` says, in the Claude docs' own words: the pinned sentences, checked daily against the fetched page
# and, 2026-11-09, Claude Fable 5.2: in place of the 40-word sentence cap the gate no longer asks (its page: a hard limit makes
# prose choppy), the line of its "Communicating clearly" block on how a sentence reads
LESSON_SHAPE = (" ".join(PINS[k][1] for k in ("lesson", "why", "on record")) + " So a rule opens with a one-line summary, "
                "gives its reason, keeps its body brief and cites an example by its day-log line "
                "(<example>Landed, daily/YYYY-MM-DD.md:N</example>) in place of pasting it. " + PINS["plain-words"][1])
READ_MEMORY = (f"Exact lines of a memory file, `lines` of them (default {READ_LINES}; ask more, up to 400, or a later\n"
               "`from_line` to read on). `path`: a recall `cite` (its line is the start) or a memory path.")
# a worker's one tool of its own (worker_server), and the answer every call of it gets: the same whatever became of the write, so
# a run never waits on it, reads nothing into it and goes on
PROBLEM = ("Call this when the brief or the machine looks broken: a file the brief names is missing, a credential fails, a tool fails "
           "with no error or returns what cannot be right. Name what is broken in one line; never include a secret value, a token or any "
           "file's contents. It records the problem for the owner and returns at once. Nobody will answer during this run, so go on with "
           "what you can and put it in your report too.")
PROBLEM_ACK = "Recorded for the owner. Nobody will answer during this run: go on with what you can, and name it in your report."
Kind = Annotated[str, Field(description="task, file, credential, tool, network or other")]     # workers.PROBLEM_KINDS; a word outside them is other


class Daemon(Protocol):
    async def tool_send(self, room: str, text: str, file: str, caller: str, made: str | None = None) -> dict[str, Any]: ...
    async def tool_unsend(self, room: str, messages: list[str], text: str = "", made: str | None = None) -> dict[str, Any]: ...
    async def tool_hold(self, room: str, wait_for: str, reason: str) -> dict[str, Any]: ...
    async def tool_recall(self, room: str, query: str, k: int, since: str = "", until: str = "") -> dict[str, Any]: ...
    async def tool_read_memory(self, room: str, path: str, start: int, lines: int) -> dict[str, Any]: ...
    async def tool_remember(self, room: str, text: str, about: str, replaces: list[str], said: str = "", source: str = "",
                            due: str = "", owes: str = "", until: str = "", event: bool = False) -> dict[str, Any]: ...
    async def tool_rule(self, room: str, text: str, job: str, triggers: list[str] | None = None,
                        older: list[str] | None = None) -> dict[str, Any]: ...
    async def tool_retire(self, room: str, at: str, why: str) -> dict[str, Any]: ...
    async def tool_worker(self, room: str, req: dict[str, Any]) -> dict[str, Any]: ...
    async def tool_schedule(self, room: str, req: dict[str, Any]) -> dict[str, Any]: ...
    async def tool_settings(self, room: str, model: str, effort: str, account: str = "") -> dict[str, Any]: ...
    async def tool_transcribe(self, room: str, path: str, owner_yes: bool = False, said: str = "") -> dict[str, Any]: ...
    async def tool_picture(self, room: str, prompt: str, file: str = "", model: str = "", made: str | None = None) -> dict[str, Any]: ...
    async def tool_voice_note(self, room: str, script: str, name: str = "", owner_yes: bool = False, said: str = "") -> dict[str, Any]: ...
    async def tool_render(self, room: str, path: str, width: int = 1200, scale: int = 2) -> dict[str, Any]: ...
    async def tool_watch(self, room: str, url: str, frames: int = 6, owner_yes: bool = False, path: str = "", said: str = "") -> dict[str, Any]: ...
    async def tool_transcripts(self, room: str, url: str, links: list[str], owner_yes: bool = False, most: int = 0,
                               path: str = "", said: str = "") -> dict[str, Any]: ...
    async def tool_seen(self, room: str, path: str, text: str, shows: str) -> dict[str, Any]: ...
    async def tool_need(self, room: str, asked: str, tried: str, needed: str, shadow: str = "") -> dict[str, Any]: ...
    async def tool_turn_down(self, room: str, need: str, said: str, why: str = "", back: bool = False) -> dict[str, Any]: ...
    async def tool_text(self, room: str, to: str, text: str, many: list[dict[str, str]] | None = None) -> dict[str, Any]: ...
    async def tool_delete(self, room: str, paths: list[str]) -> dict[str, Any]: ...
    async def tool_email(self, room: str, ti: dict[str, Any]) -> dict[str, Any]: ...
    async def tool_github_state(self, room: str, branch_or_pr: str) -> dict[str, Any]: ...
    async def tool_page(self, room: str, req: dict[str, Any]) -> dict[str, Any]: ...
    async def tool_texts(self, room: str, limit: int, who: str, since: Any, until: Any) -> dict[str, Any]: ...
    async def tool_texting(self, room: str, op: str, person: str, value: str, said: str) -> dict[str, Any]: ...
    async def tool_attachments(self, room: str, message: str, name: str) -> dict[str, Any]: ...
    async def tool_zoom(self, room: str, path: str, x0: float, y0: float, x1: float, y1: float) -> dict[str, Any]: ...
    async def tool_form_file(self, room: str, path: str) -> dict[str, Any]: ...
    async def tool_show(self, room: str, path: str, screen: str = "") -> dict[str, Any]: ...
    async def tool_people(self, room: str, op: str, person: str = "", said: str = "", of: str = "") -> dict[str, Any]: ...
    async def tool_saved(self, room: str, name: str = "", part: str = "") -> dict[str, Any]: ...
    async def tool_logins(self, room: str, op: str = "", name: str = "", site: str = "", user: str = "", length: int = 16,
                          symbols: bool = True) -> dict[str, Any]: ...
    async def tool_setup(self, room: str, op: str = "list", name: str = "") -> dict[str, Any]: ...
    async def tool_new_room(self, room: str, name: str, person: str, voice: str, who: str, said: str, like: str = "",
                            standing: str = "") -> dict[str, Any]: ...
    async def tool_config(self, room: str, kind: str, to: str = "", name: str = "", file: str = "", hook: str = "",
                          said: str = "") -> dict[str, Any]: ...
    async def tool_usage(self, room: str, of: str = "", days: int = 7) -> dict[str, Any]: ...
    async def tool_codes(self, room: str, minutes: int = CODE_MINUTES, wait: int = 0) -> dict[str, Any]: ...
    async def tool_ask(self, room: str, text: str, channel: str = "") -> dict[str, Any]: ...


def json_out(value: Any) -> str:
    """A tool's answer as the model reads it: JSON, with the characters a screen does not show taken out of every string in
    it first (hidden.deep), so none reaches the model as itself or as an escape it can still decode. Every tool here answers
    through it; tests/test_hidden.py reads this file's syntax tree for that."""
    return json.dumps(hidden.deep(value))


class Tools(FastMCP):
    """FastMCP, but a tool that raises is answered as FastMCP answers it ("Error executing tool NAME: the exception's words")
    with those words cleaned (hidden.out): FastMCP says them past json_out, and a failed call's words no hook can replace.
    The server build makes and the one worker_server makes are each one."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        try:
            return await super().call_tool(name, arguments)
        except ToolError as e:
            said = str(e)
            if (kept := hidden.out(said)) is said:
                raise
            raise ToolError(kept) from e


def caller_room(ctx: Context) -> str:
    """The room a tool call comes from: the binding that holds the call's token (set by Guard)."""
    req = ctx.request_context.request
    auth = getattr(req.state, "yerk_auth", None) if req is not None else None
    return str(auth.get("room", "")) if isinstance(auth, dict) else ""


def caller_made(ctx: Context) -> str | None:
    """Who the session whose token made the call was made for, as its row gave it at the token check (Guard, with the room:
    SessionTable.session_of_token), never a read of the room's process after it; None for a call no session's token made
    (the install's own: the owner's command line)."""
    req = ctx.request_context.request
    auth = getattr(req.state, "yerk_auth", None) if req is not None else None
    return str(auth["audience"]) if isinstance(auth, dict) and auth.get("kind") == "room" and "audience" in auth else None


@contextmanager
def read_as(ctx: Context) -> Iterator[None]:
    """A room session's own read (recall, read_memory) as who that session was made for (caller_made), not as who its room answers
    at the call: memory.HEARD_BY set for the call and put back after it, a row with no audience ("") as NOBODY, none of a people
    room's own lines. A call no session's token made (None: the install's own, or one with no request at all, an in-process
    call_tool) sets nothing: the room as it answers now."""
    try:
        made = caller_made(ctx)
    except ValueError:                  # FastMCP's Context outside a request: no token, so no session's
        made = None
    heard = None if made is None else HEARD_BY.set(made or NOBODY)
    try:
        yield
    finally:
        if heard is not None:
            HEARD_BY.reset(heard)


Handler = Callable[[dict[str, Any], Auth], Awaitable[dict[str, Any]]]
Check = Callable[[str, str], Auth | None]   # (path, header value) -> who this is, or None: refused


def checker(install: str, worker: str, session_of_token: Callable[[str], dict[str, str] | None],
            page_of_key: Callable[[str], str | None] | None = None, worker_room: Callable[[str], str | None] | None = None) -> Check:
    """The one rule for every endpoint, compared in constant time; an empty secret never matches. A
    room's own token opens /hook and /mcp only: /control and /status show every room, not a room's to read.
    A page's calls (/page/...) open with that room's page key and nothing else, and the key opens nothing but them;
    /page itself, the page with no data in it, and /page/open, whose route checks its one-time ticket, open with no header.
    A people room's worker's own memory token (`worker_room`, Workers.token_room) opens /control as a worker of that room.
    A room's token gives its session's row in the one read (SessionTable.session_of_token): the room, the session and who it
    was made for, so a tool call is compared as the session whose token made it (caller_made), whatever process runs later."""
    def check(path: str, value: str) -> Auth | None:
        if path in (PAGE, PAGE + "/open"):          # the page itself, and its one-time ticket's trade, which its route checks
            return {"kind": "open", "room": ""}
        if path.startswith(PAGE + "/"):
            room = page_of_key(value) if value and page_of_key is not None else None
            return {"kind": "page", "room": room} if room else None
        if value and install and hmac.compare_digest(value, install):
            return {"kind": "install", "room": ""}
        if value and worker and path.startswith("/control") and hmac.compare_digest(value, worker):
            return {"kind": "worker", "room": ""}
        if value and worker_room is not None and path.startswith("/control") and (room := worker_room(value)):
            return {"kind": "worker", "room": room}
        found = session_of_token(value) if value and not path.startswith(("/control", "/status")) else None
        return {"kind": "room", "room": found["room"], "session_id": found["session_id"], "audience": found["audience"]} if found else None
    return check


class Guard:
    """ASGI middleware: refuses a request without a valid x-yerk-secret (401, one warning line), else
    hands the request on with who it is in `request.state.yerk_auth`. A request that came in on one of the
    `beside` addresses, the box's tailnet or LAN one the page is also served on ([page] listen), gets the page's
    routes and nothing else: any other path is not found there (404), whatever secret it carries."""

    def __init__(self, app: Any, check: Check, beside: frozenset[str] = frozenset()):
        self.app, self.check, self.beside = app, check, beside

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        path = str(scope.get("path", ""))
        if scope["type"] != "lifespan" and (scope.get("server") or ("",))[0] in self.beside and not (path == PAGE or path.startswith(PAGE + "/")):
            log.warning("http: refused %s %s on the page's own address: only the page is served there", scope.get("method", "?"), path)
            if scope["type"] == "http":
                await JSONResponse({"ok": False}, status_code=404)(scope, receive, send)
            else:                               # a websocket's handshake, refused before it opens
                await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers") or []}
            auth = self.check(str(scope.get("path", "")), headers.get(HEADER, ""))
            if auth is None:
                log.warning("http: refused %s %s: no valid %s header (unbound or unauthenticated caller)",
                            scope.get("method", "?"), scope.get("path", "?"), HEADER)
                resp = JSONResponse({"ok": False, "error": f"refused: a valid {HEADER} header is required"}, status_code=401)
                await resp(scope, receive, send)
                return
            scope.setdefault("state", {})["yerk_auth"] = auth
        await self.app(scope, receive, send)


def app(mcp: FastMCP, check: Check, beside: frozenset[str] = frozenset()) -> Any:
    """The HTTP app every client speaks to: the MCP server's, behind the guard; on the `beside` addresses, the page's alone."""
    return Guard(mcp.streamable_http_app(), check, beside)


def build(daemon: Daemon, port: int, hook: Handler, control: Handler | None = None, status: Handler | None = None,
          live: Any = None) -> FastMCP:
    mcp = Tools("yerk", host="127.0.0.1", port=port, stateless_http=True, json_response=True, log_level="WARNING")

    @mcp.tool()
    async def send(room: str, text: str = "", file: str = "", *, ctx: Context) -> str:
        """Post to a room now, before your reply: text, or a file (absolute path) with the text as its
        caption; a voice_note file goes as a voice message. `room` is a room's name; this room's own name or its
        channel id both mean this room. Returns the posted message ids. A file it refuses comes back with why."""
        return json_out(await daemon.tool_send(room, text, file, caller_room(ctx), made=caller_made(ctx)))

    @mcp.tool()
    async def unsend(messages: list[str], text: str = "", *, ctx: Context) -> str:
        """Takes back messages this room posted in its own channel, when asked to or when one should not have gone out:
        deleted, or with `text` edited to read that instead (the rest kept, a part taken out). `messages`: each one's id, as
        `send` returned it or the [m:] of its day-log line, or its link. Only Yerk's own posts there, never a person's message
        or another channel's. Returns what was taken back and why any was not."""
        return json_out(await daemon.tool_unsend(caller_room(ctx), messages, text, made=caller_made(ctx)))

    @mcp.tool()
    async def saved(name: str = "", part: str = "", *, ctx: Context) -> str:
        """Shows the owner a card or a login he saved himself with /card or /login, to him alone: it posts a button in this
        room, and when he taps it the detail appears where only he can see it and is gone in minutes. Call it when he asks
        for one's detail (a card's number, expiry or security code; a login's user or password), with its `name` and the
        `part` he asked for (empty: every part). It works only when every message of this turn is his own and this room is
        his alone; the answer says what was offered, never the value, so never type a value yourself. Asked for a saved
        secret, never say where it sits or that it exists without this tool's answer: "nothing is saved under that name" is
        an answer, and /card or /login saves one. With no `name`: what is saved, by name, a card's brand and last four, a
        login's site."""
        return json_out(await daemon.tool_saved(caller_room(ctx), name, part))

    @mcp.tool()
    async def hold(wait_for: str, reason: str, *, ctx: Context) -> str:
        """End your turn while you wait on a worker or a named event. After this call write one short
        line saying what you are waiting for, and make no more tool calls. A worker's result comes back to
        the room by itself. Nothing watches any other event: the room hears of one only from the next
        message, or from a job you schedule to check it."""
        return json_out(await daemon.tool_hold(caller_room(ctx), wait_for, reason))

    @mcp.tool(description=RECALL)
    async def recall(query: str, k: int = RECALL_K, since: str = "", until: str = "", *, ctx: Context) -> str:
        with read_as(ctx):
            return json_out(await daemon.tool_recall(caller_room(ctx), query, k, since, until))

    @mcp.tool(description=READ_MEMORY)
    async def read_memory(path: str, from_line: int = 1, lines: int = READ_LINES, *, ctx: Context) -> str:
        with read_as(ctx):
            return json_out(await daemon.tool_read_memory(caller_room(ctx), path, from_line, lines))

    async def remember(text: str, about: str = "", replaces: list[str] | None = None, job: str = "", triggers: list[str] | None = None,
                       said: str = "", source: str = "", older: list[str] | None = None, retire: str = "", due: str = "", owes: str = "", until: str = "",
                       event: bool = False, *, ctx: Context) -> str:
        """File in memory now, before you write the answer, what you were just told: a new fact, a decision, a correction,
        or a thing on a day still to come (`due`), one line in plain words. `about`: for a fact, the person, place or thing it is about,
        by the name the owner uses (it names the fact file). `replaces`: for a correction, each old line as
        `cite | its words` (a hit's cite, then the old line's words); the one line from that cite through the
        next 12 holding those words is marked superseded. A filed fact comes back with `older` when summary lines
        on file speak of the same thing: if your fact ends what one says, call again with the same text and
        `replaces` naming it; one that still holds needs nothing. Returns the new line's cite. `job`: when the owner
        says how a job is done from now on, or corrects how it was done, the job's short name ("open web pages",
        the rules' own name if it has one): `text` becomes its one rule in every room, the older one marked
        replaced. A rule is one lesson in the Claude docs' shape, LESSON_SHAPE; one that is not comes back with each
        fix and the docs sentence it misses, and so do live lines of other jobs on the same thing, settled in `older`:
        `cite | superseded: why` or `cite | kept: why`. `retire`: a rule's cite that turned out wrong, `text` why;
        its line is deleted and its words kept in the day log.
        `triggers`, with `job`: words or short phrases a message on the job holds (the owner's, when
        named); a topic rule loads on them and its job's words. `said`: when `text` is what a person said or
        wrote, word for word, their name, with `source` (the message id, file path or transcript line holding
        those words): it is filed as their words. Anything else about a person (what they decided or want, in
        your words) is your note, and is shown as your note, never as their words. `due`: its day (YYYY-MM-DD, or
        YYYY-MM-DDTHH:MM in the install's zone) when `text` is a thing to do, to attend or to wait for on a day still to come:
        a plan, a meeting, a booking, a deadline, an answer someone waits for. File such a thing as a line of its own, also when
        it came up in passing or sits inside words you file for another reason, and with several days offered take the earliest:
        only a line filed with `due` is in front of you at a session start from a week before, and that is what answers "what is
        coming up". `owes`, with it: who owes it to the owner, empty when the owner does. Give a day only when the words give
        one or the clock line lets you work it out, and write that day in the line ("Monday, so Nov 30"): a `due` whose day the
        line does not name is refused. A time goes in only when the words give the hour (a meeting's, a booking's): a thing with
        a day and no hour is filed by its day, and a minute of your own choosing is never one. A line with an hour is a thing at
        that hour: it is over when its day ends and is not shown as overdue after it, so a thing still owed after its day (a
        deadline, a step, an answer) is filed by its day alone, its hour in the words. What might happen then (a call
        someone may make) is not a thing due: it stays in the line's words. `event`, with a `due` by its day and no `owes`:
        true when the thing takes place on that day and no hour was given (a day off, a holiday, a game, a meeting whose hour
        nobody said): like a line with an hour, it is over when its day ends and is not shown as overdue after it. A thing
        still to be done, sent or answered by that day is never an `event`: by its day alone it is shown as overdue after its
        day until its outcome is filed, and so is a thing you are not sure of. Your own plan to act at a set time is a
        `schedule` job. Clear a thing by filing its outcome with `replaces` naming its line.
        `until`: the last day (YYYY-MM-DD) a state holds (away, an offer, a hold), never on a history ("worked there until ...");
        from the day after, the line is no longer handed to you as current, then a fact file's line is removed."""
        if (due or owes or event) and (job or retire):
            return json_out({"ok": False, "error": words.DUE_JOB})
        if until and (job or retire):
            return json_out({"ok": False, "error": words.UNTIL_JOB})
        return json_out(await (daemon.tool_retire(caller_room(ctx), retire, text) if retire else
                                 daemon.tool_rule(caller_room(ctx), text, job, triggers, older) if job else
                                 daemon.tool_remember(caller_room(ctx), text, about, replaces or [], said, source, due, owes, until, event)))
    mcp.tool(description=inspect.cleandoc(remember.__doc__ or "").replace("LESSON_SHAPE", LESSON_SHAPE))(remember)

    @mcp.tool()
    async def worker(action: str, brief: str = "", id: str = "", room: str = "", tasks: list[str] | None = None,
                     cap_minutes: float = 0, account: str = "", model: str = "", effort: str = "",
                     addons: list[str] | None = None, now: bool = False, stay: bool = False, card: bool = True, *, ctx: Context) -> str:
        """Heavy work leaves the room: a worker is a headless run with its own card in the room and a
        report. action "start": `brief` is the whole job (what done looks like, where it ends, what to
        leave alone); optional `tasks` (its checklist rows), `cap_minutes` (default 65), `account`, `model`,
        `effort` (low, medium, high, xhigh, max; default the room's live level), `now` (true: the owner wants it now, so it never
        waits, past the PC's hold and its account's line; else it waits its turn), `stay` (true: it must have `account`, so it
        waits there when that one is busy; else it may start on another account with room), `room` (default this room; an owner room
        that is not sealed names any room, a room with people's worker then running behind that room's walls on its model), `addons` (your own
        add-on tools it gets too, as named here or by server, such as a browser; unnamed it has a shell, files, the web and the
        add-ons this room gives every worker, and reads this room's memory with recall and read_memory where the install gives
        workers those; it reads no key in the secrets folder but its own login and no room's folder but its own room's work
        folder, so a step that needs one stays with you, and the brief has the worker leave it ready as one command; a step
        needing `confirmed` it leaves ready for you). Returns its id, folder
        and report path; when it ends, the card settles and the room hears the result, or nothing if its last message is exactly
        NO_REPLY. `card` false: a short check of your own inside a turn, 5 minutes at most, with no card in the chat and no
        relay: nothing of it is posted, and its result is yours alone, from "wait"; it starts at once, 4 at a time at most.
        "wait": by `id`, the answer when that worker ends, its report's text and its last message (`said`); one still going
        after 4 minutes says so: wait again.
        "list": workers and their state. "stop" / "report": by `id` (report gives the report's text, for you to tell in your own words)."""
        req = {"action": action, "brief": brief, "id": id, "room": room, "tasks": tasks or [],
               "cap_minutes": cap_minutes, "account": account, "model": model, "effort": effort, "addons": addons or [],
               "now": now, "stay": stay, "card": card}
        return json_out(await daemon.tool_worker(caller_room(ctx), req))

    @mcp.tool()
    async def schedule(action: str, name: str = "", when: str = "", what: str = "", kind: str = "",
                       tz: str = "", deliver: str = "announce", room: str = "", cap_minutes: float = 0,
                       account: str = "", model: str = "", effort: str = "", addons: list[str] | None = None,
                       wakes: int = 0, said: str = "", now: bool = False, *, ctx: Context) -> str:
        """Timed work that lands in a room, kept on systemd timers that outlive the daemon. action
        "add": `name` (lowercase letters, digits, hyphens); `when` is a date and time ("2026-03-09 09:00":
        a one-shot, removed after it fires) or a systemd calendar line, recurring ("Mon..Fri 09:00",
        "*:0/30" every half hour; never cron); `tz` an IANA zone (default: this room's); `what`, by `kind` (default "agent" in the
        owner's rooms, "note" in any other): "note", a reminder
        (when it is due this room is told the text and says it in its own voice; no worker, shell or
        account); "agent", the brief a worker gets (a headless run with a card here, its last message told
        by this room, exactly NO_REPLY for silence; `effort` its thinking level, low, medium, high, xhigh or max, and
        `model` one from the install's list, default this room's live ones; it has a shell, files and the web, of your tools
        only the add-ons this room gives every worker, those `addons` names and recall and read_memory where the install gives
        workers those, never send, text or email, so a light timed check needing your tools is a note; `now` true for a run
        with a deadline: its worker starts as it fires, past the PC's hold and its account's line, as a worker given `now`
        does, where another waits its turn); "script", the shell
        line to run (no model call, its output posted as is, exit 0 with no output posts nothing, a failure alerts the ops room). Any room
        adds, lists and removes its own notes; an agent or script job runs as the owner, so only the owner's
        rooms set one; an owner room that is not sealed names any room by `room` (a room with people's agent job runs behind that room's walls). `deliver`
        "announce" (default), "silent" (run and ledger, never post) or, for a script, "tell" (a watch:
        this room is told its output when there is any, at most `wakes` turns an hour, default 6). A thing the web will say plainly one
        day ("tell me when X is announced") is such a watch, its line `yerk web-watch "Has X been announced?"`: each run is one
        search and no model, this room is told once when the answer turns yes and it then stops searching, so that is never an agent
        job. An email this room sent whose answer it waits for is a watch too, its line `yerk mail-watch` on a recurring `when`
        ("*:0/5"): each run reads the inbox's headers with no model, and this room is told once when an answer
        lands (`--from` and `--subject` name other mail to be told of), so waiting for an answer is never a timed check of the
        inbox. Returns the
        next fire time read back from systemd. "remove": by `name`. "stop": by `name`, its run going now; the timer stays.
        "list": the jobs this room may see. "standing": the owner's standing word that a job this room books in `room` is never
        held for their approve, on their own words in this turn (`said`, three or more); `what` "off" takes it back, no `room` lists them.
        <example>"remind me Saturday at 10 to call the clinic": action "add", kind "note", name
        "call-clinic", when "2026-10-24 10:00", what "Remind them to call the clinic now."</example>"""
        req = {"action": action, "name": name, "when": when, "what": what, "kind": kind, "tz": tz, "deliver": deliver,
               "room": room, "cap_minutes": cap_minutes, "account": account, "model": model, "effort": effort,
               "addons": addons or [], "wakes": wakes, "said": said, "now": now}
        return json_out(await daemon.tool_schedule(caller_room(ctx), req))

    @mcp.tool()
    async def settings(model: str = "", effort: str = "", account: str = "", *, ctx: Context) -> str:
        """The owner asks to change this room's model or thinking level, or the account it runs on ("put this room on
        Opus at max thinking on my other account"): `model` an alias or full id from the install's list, `effort` low,
        medium, high, xhigh or max, `account` an account's name (tried first, the others behind it); "default" for any
        goes back to the room's own. It applies from the next reply on, in the same conversation unless the line says
        a new session starts; with none it says what the room runs now. Say its `line`."""
        return json_out(await daemon.tool_settings(caller_room(ctx), model, effort, account))

    @mcp.tool()
    async def people(op: str = "", person: str = "", said: str = "", room: str = "", *, ctx: Context) -> str:
        """Who this room answers in its channel besides the owner, and the owner's change to it ("answer them here too"): op
        `add` with `person` one of their messages in this channel, by the id in the [m:ID] that ends its day-log line or by
        its link, answers them from their next message on; op `site` with `person` a message a website's webhook sent here
        (a site posting the room's person's words) answers that webhook as the room's person from its next message on;
        `drop` with their handle or id stops one so added; no op says who is answered. `room`, from the owner's rooms
        alone: another room by its name, read or changed in this one's place. `said` is the owner's own words in this
        turn asking it, three or more. Say its `line`."""
        return json_out(await daemon.tool_people(caller_room(ctx), op, person, said, room))

    @mcp.tool()
    async def logins(op: str = "", name: str = "", site: str = "", user: str = "", length: int = 16, symbols: bool = True, *,
                     ctx: Context) -> str:
        """This room's site logins (an owner's room's the owner's, a person's room's its own), so you sign in or open a new
        account in the browser and never see a password.
        No op lists the saved ones by name and site (`site`, a page's address, keeps those for that page). op `make`
        saves a new login for an account you are opening: `name` (lowercase letters, digits, hyphens), `site` (the sign-up
        page's address), `user` (the email or name the site signs in with); its password is drawn by the daemon, `length`
        characters (16 unless the site's rule says other) with both cases, a digit and a symbol unless `symbols` is false.
        A saved name is never made again. Then the browser's type with that login types each part unseen. A login a person
        already has is theirs to save with /login in their own room, never in a message. Say its `line`."""
        return json_out(await daemon.tool_logins(caller_room(ctx), op, name, site, user, length, symbols))

    @mcp.tool()
    async def codes(minutes: int = CODE_MINUTES, wait: int = 0, *, ctx: Context) -> str:
        """The codes and links a site mails your person (a job application's security code, a sign-up's email check), when a
        site says it sent one: the mail their own filter forwards to this room's own address, never their inbox. `minutes`
        how far back (15 unless asked, up to 1440); `wait` seconds to keep looking while none has come (0 to 120): after a
        send that mails a code, wait 90. Each mail's sender, subject, text and links, newest first, and `address`, the
        room's own; with none, its line says the one filter your person sets, once, to forward only the sites' mail there."""
        return json_out(await daemon.tool_codes(caller_room(ctx), minutes, wait))

    @mcp.tool()
    async def ask(text: str, channel: str = "", *, ctx: Context) -> str:
        """Asks the other assistant, the box's own, for a step only it can do or hands it a note to act on, when the work you
        were asked needs one (a page signed in only on its browser, a mailbox, a screen or a file only it reaches): `text` the
        whole ask as it should read there, with what it should send back. It is posted under a mention of that assistant in
        the channel this room watches, else handed to it by the box's own command, and your turn ends: its answer comes back
        here as a turn of its own, or a line that none came within the wait (10 min there, longer while it shows it is at
        work; 15 by the command). One ask at a time; the owner's own rooms only.
        `channel`: when the owner names another of that assistant's own channels or threads for it (its name as Discord
        shows it, its link or its id), the note goes there instead, held for the owner's word as a send to another room is;
        its answer stays there for the owner, so your turn goes on."""
        return json_out(await daemon.tool_ask(caller_room(ctx), text, channel))

    @mcp.tool()
    async def setup(op: str = "list", name: str = "", *, ctx: Context) -> str:
        """What this install of Yerk can do, and the owner's switch for each: op list says every entry of its menu, a line
        each, state first; op on or off with an entry's `name` turns it on or off as `yerk setup on NAME` does, a job's room
        this one. An entry that asks for a key is refused: the owner types a key on the /setup card, never in a room. op
        own-browser names the sites on the web settings' own-browser list, the names alone. The owner's own rooms only.
        Say its lines."""
        return json_out(await daemon.tool_setup(caller_room(ctx), op, name))

    @mcp.tool()
    async def new_room(name: str = "", person: str = "", voice: str = "", who: str = "", said: str = "", like: str = "",
                       standing: str = "", *, ctx: Context) -> str:
        """A new room for a person, when the owner asks (a test room, one for someone new): a private Discord channel
        NAME-on-yerk (`name`: lowercase letters, digits, hyphens) with `person` let in (a Discord user id; the owner's own for
        a test the owner plays), sealed, with a new persona and rulebook and the wall of `like`, a person room (default the
        last one; its shell trusted, its tools and sandbox table too, so none is written into rooms.toml after); `voice`, a
        file of its instructions in your work folder or one your sandbox writes; `who`, one sentence on
        who the person is to the owner. It answers at once as a rule. `said`: the owner's own words in this turn
        asking it, three or more; none on their standing word for `like`, a room for the owner alone, a few a day, which
        `standing` on or off with `like` and `said` keeps or takes back (no `like`: the list). Say its `line`."""
        return json_out(await daemon.tool_new_room(caller_room(ctx), name, person, voice, who, said, like, standing))

    @mcp.tool()
    async def config(kind: str, room: str = "", name: str = "", file: str = "", id: str = "", said: str = "", *, ctx: Context) -> str:
        """Changes Yerk's own settings when the owner asks, in the owner's own rooms only. `kind`: test-sender-add, a Discord
        webhook whose posts Yerk takes as the owner's tests, from `file` (one line of its address, in your work folder) or
        `name` (its key test-sender-make keeps); test-sender-remove, by its webhook `id`; test-sender-make, a webhook made on
        `room`'s channel, kept as key `name`, then added; key-put, the key in `file` (in your work folder) moved into the
        secrets folder as `name`; restart, Yerk's own, as your reply ends, its outcome said here after it. A test sender is live at
        once. `said`: the owner's own words in this turn asking it, three or more. Never write an address, a token or a key
        in a message. Say its `line`."""
        return json_out(await daemon.tool_config(caller_room(ctx), kind, room, name, file, id, said))

    @mcp.tool()
    async def usage(room: str = "", days: Any = 7, *, ctx: Context) -> str:     # any value: tool_usage's rule answers each in its line
        """How much of the Claude accounts one room used over the last `days` days (1 for a day, 7 for a week, at most 31):
        `room` a room's name, default this one. From Yerk's own record of each reply and worker: its turns, workers and
        tokens, and on each account its `share` of the use Yerk recorded there over the same days, that account's weekly
        meter as last read and its `part` of that week, an estimate, and `counted_from` when the record began inside the
        window. The owner's own rooms only. Say its figures with its `note`."""
        return json_out(await daemon.tool_usage(caller_room(ctx), room, days))

    @mcp.tool()
    async def transcribe(path: str, owner_yes: bool = False, said: str = "", *, ctx: Context) -> str:
        """A voice note or recording as text, since you take in sound only this way: `path` is the file's saved path from
        its [attachment] line, or another audio file in this room's folders. The daemon transcribes it and returns the
        words with a timestamp and, when two or more talk, a speaker letter per segment, saved beside the audio as
        NAME.transcript.txt. A segment marked (uncertain) has two readings that disagree, so give it as unsure or ask. A
        long recording comes back refused until the owner says yes; then call again with `owner_yes` true. In a turn no
        message of theirs opened, add `said`: their words that said yes."""
        return json_out(await daemon.tool_transcribe(caller_room(ctx), path, owner_yes, said))

    @mcp.tool()
    async def picture(prompt: str, file: str = "", model: str = "", *, ctx: Context) -> str:
        """A picture made from words, or one of this room's edited, by the box's own image tool, when you are asked for one
        (make, draw or generate a picture, edit a photo): `prompt` what it shows, or what to change in `file`, the picture to
        edit (its [attachment] path, or another in your work folder; none makes a new one). `model`: provider/model of one the
        box has set up, default google/gemini-3.1-flash-image (google/gemini-3-pro-image, openai/gpt-image-2 or xAI's when
        asked for one). Each call makes a new picture, so make one call per picture asked. The daemon posts it in this
        room itself, so never send it again; one that could not be made is said here in one line."""
        return json_out(await daemon.tool_picture(caller_room(ctx), prompt, file, model, made=caller_made(ctx)))

    @mcp.tool()
    async def render(path: str, width: int = 1200, scale: int = 2, *, ctx: Context) -> str:
        """A document as a PDF and its page count, since LibreOffice does not run in your shell: `path` is a document in this
        room's folders (a .docx, .doc, .odt, .rtf, .xlsx, .pptx or anything LibreOffice opens). The daemon renders it to a PDF
        saved beside it as NAME.pdf (an older NAME.pdf there is replaced) and returns its page count; a .pdf path returns its
        page count alone, nothing rendered. A .tex in your work folder is compiled by LaTeX (latexmk; pdflatex unless it
        loads fontspec or has a `% !TEX program` line); a failed compile says TeX's first error and its line. Use it to check a document fits a page count before you send it, and `send` the PDF
        when the owner wants the PDF. A page count or whether it fits on one page comes from this tool, never from an estimate
        off the text unless it fails, and then say it is one, since only a render shows where its pages break. The layout is
        LibreOffice's, not Word's, so a document that fits by a line in one can
        spill in the other: say a result near the edge as near the edge. An .html in your work folder becomes a picture,
        NAME.png beside it (an older one replaced): the whole page from top to bottom, `width` CSS pixels wide (default 1200)
        at `scale` device pixels to each (default 2), drawn by a headless browser with no network, so the page carries its
        own styles and a picture it shows lies in its own folder. Use it whenever the owner is to see a card, a table, a
        chart or a layout in the chat: write the page, render it, Read the PNG to see it as they will, then `send` the PNG.
        The answer gives the picture's size in pixels; a page too tall for one picture says so."""
        return json_out(await daemon.tool_render(caller_room(ctx), path, width, scale))

    @mcp.tool()
    async def watch(url: str = "", path: str = "", frames: int = 6, owner_yes: bool = False, said: str = "", *, ctx: Context) -> str:
        """A video in a post, its frames and its transcript, since your shell has no network to pull it: `url` is the link to
        a post that holds a video (an Instagram reel or post, a TikTok, an X post, a YouTube link, or any page yt-dlp knows).
        The daemon pulls the video into this room's work folder under videos/, takes `frames` still pictures spread evenly
        through it (6 unless you ask for 1 to 12) and transcribes its sound, and returns the file paths and the transcript;
        open the frames with Read to see what is on screen. The transcript is the video's own captions when the page has
        them (uploaded or auto-generated; YouTube's, and any site's yt-dlp lists in json3), with their timestamps, and only
        a video with no captions is transcribed from its sound. Use it whenever the owner sends
        a video link and expects you to have watched it, since the caption, the cover picture and the comments are not the
        video. An answer given off them says so. A page that needs a login, a private post or a page with no video comes back
        as that, in the site's own
        words. A long transcript comes back refused until the owner says yes; then call again with `owner_yes` true. In a
        turn no message of theirs opened, add `said`: their words that said yes. A
        video already pulled is not pulled or transcribed again. A video file sent to you, which Read cannot open, is watched
        the same way from `path`, its saved path from its [attachment] line, in place of `url`; nothing is pulled. A video
        attached to a Discord message is watched from the message's link as `url` (discord.com/channels/SERVER/CHANNEL/MESSAGE),
        saved to this room's inbox first; a message in a channel this room does not read is refused."""
        return json_out(await daemon.tool_watch(caller_room(ctx), url, frames, owner_yes, path, said))

    @mcp.tool()
    async def transcripts(url: str = "", links: list[str] | None = None, owner_yes: bool = False, most: int = 0, path: str = "",
                          said: str = "", *, ctx: Context) -> str:
        """Every video on a profile as text in one run, never watch once a video: `url` is the profile's link (a TikTok
        account, a YouTube channel, any page yt-dlp lists), or `links` a list of video links, or `path` a file of them, one
        a line, in this room's folders (Instagram lists a profile signed in only: the saved account, or a browser tool's
        reels action); `most` keeps the newest that many. The daemon lists them now and answers with the
        count; the run goes on in the background, reading each video's own captions, else hearing its sound once, and this
        room is asked a turn when it ends, with one file a video and one of them all under transcripts/. A long run comes
        back refused until the owner says yes; then call again with `owner_yes` true. In a turn no message of theirs opened,
        add `said`: their words that said yes."""
        return json_out(await daemon.tool_transcripts(caller_room(ctx), url, list(links or []), owner_yes, most, path, said))

    async def seen(path: str, text: str, shows: str, *, ctx: Context) -> str:
        """After you Read a picture sent to you and before your answer: file what you read on it, so a later recall finds
        it. `path` its saved path from the [attachment] line; `text` every word on it, verbatim, in reading order (a chat
        screenshot keeps who said what as shown), SEEN_LEFT_OUT; "" if none; `shows` one or two lines of what it shows, a
        person in it "the owner" (in a person's room "the sender") unless its own text says otherwise, anyone else named only
        by that text, else "a man" or "a woman". Saved beside it as NAME.seen.txt."""
        return json_out(await daemon.tool_seen(caller_room(ctx), path, text, shows))
    mcp.tool(description=inspect.cleandoc(seen.__doc__ or "").replace("SEEN_LEFT_OUT", words.SEEN_LEFT_OUT))(seen)

    @mcp.tool()
    async def need(asked: str, tried: str, needed: str, shadow: str = "", *, ctx: Context) -> str:
        """You cannot do what you were asked (no tool, a refused tool, a wall): file what you needed in place of building a
        way of your own, so one build gives every room the same way. `asked` what you were asked, `tried` what you tried and
        how it failed, `needed` the ability in a few plain words ("see a picture in a post"), `shadow` what you did anyway, if
        anything. The same ability filed again is counted on the open one."""
        return json_out(await daemon.tool_need(caller_room(ctx), asked, tried, needed, shadow))

    @mcp.tool()
    async def turn_down(need: str, said: str, why: str = "", back: bool = False, *, ctx: Context) -> str:
        """When the owner says a need the rooms filed is not to be built: it never is, its running worker is stopped, and the
        same ability filed again is counted on it. `need` its number as the lines say it ("12", or "12 of 2026-10-24");
        `said` the owner's own words in this turn asking it, three or more; `why` a few words for the list; `back` true
        takes a turn-down back on the owner's word, and it is built in its turn. The owner's rooms alone. Say its `line`."""
        return json_out(await daemon.tool_turn_down(caller_room(ctx), need, said, why, back))

    @mcp.tool()
    async def text(to: str = "", text: str = "", many: list[dict[str, str]] | None = None, *, ctx: Context) -> str:
        """Texts as the owner when the owner asks you to: an iMessage, else an SMS, from the owner's Mac. `to` is one
        person's phone number or email address, never a name (recall it from the owner's texts, or ask); for a group chat
        the owner already has, those of everyone in it but the owner, comma-separated, and it goes into that chat. `text`
        the message exactly as it should arrive. It is held for the owner to read first: once they say the word, call it
        again the same and it goes once. A result with `maybe_sent` may have gone out: say so, and never send it again unasked.
        Several people, each their own words: `many` alone, a list of {"to", "text", "name"} (`name` who that is to the
        owner, shown on the card beside the number). One card shows every text, one word sends them in order, and the list
        stops at the first that does not go: `texts` in the result says how each ended."""
        return json_out(await daemon.tool_text(caller_room(ctx), to, text, many))

    @mcp.tool()
    async def email(to: list[str], subject: str, text: str, files: list[str] | None = None, *, ctx: Context) -> str:
        """Emails as the owner from the owner's own Gmail when the owner asks you to. `to` their email addresses, never a name
        (ask, or find it in the owner's mail); `subject` one line; `text` the email exactly as it should arrive; `files` whole
        paths of files in this room's folders to attach (a file sent to the room is in its inbox). It is held for the owner to
        read first: once they say the word, call it again the same and it goes once. A result with `maybe_sent` may have gone
        out: say so, and never send it again unasked."""
        ti = {"to": to, "subject": subject, "text": text, **({"files": files} if files else {})}
        return json_out(await daemon.tool_email(caller_room(ctx), ti))

    @mcp.tool()
    async def texts(limit: int = 0, who: str = "", since: str | float = "", until: str | float = "", *, ctx: Context) -> str:
        """The owner's own recent texts (iMessage and SMS), newest first, read from the owner's Mac: use it to answer
        whether someone has texted, or what a text said. This only reads; it never sends one (that is `text`). `limit` how
        many to return (12 unless you ask, up to 40). `who` one person's phone number or email address, for their thread
        alone (their texts, and the owner's to them), however many others have written since: name it whenever the
        question is about one person. `since` and `until`, each a date and time in the owner's zone ("2026-03-09 14:30")
        or a message's `at`, for the texts from then on, or up to then. With any of the three the newest `limit` that match
        are read, and `more` true says older ones match too: read on with `until` the oldest's `at`. Each message has `who`
        (the other person's number or address, empty on some the owner sent), `from_me`, `at` (epoch seconds) and
        `text`, its words, or `blank` saying why it has none: say that, never that it was empty. The owner's Mac sleeps
        when its lid is shut on battery, so the texts are kept as a copy on the box, refreshed whenever the Mac is awake:
        `as_of` says where this answer comes from. With `awake` true it was just read from the Mac; with it false the Mac
        is asleep or away and the answer is the last copy, whose age `as_of` gives, so say that time and do not pass a
        stale answer off as fresh; that copy is everyone's newest 40, and `as_of` says when it may end before a text asked
        for by `who` or `since`."""
        return json_out(await daemon.tool_texts(caller_room(ctx), limit, who, since, until))

    @mcp.tool()
    async def texting(op: str, person: str = "", value: str = "", said: str = "", *, ctx: Context) -> str:
        """The owner's texting settings, in one owner room only. There, op `help` says what it reads and changes."""
        return json_out(await daemon.tool_texting(caller_room(ctx), op, person, value, said))

    @mcp.tool()
    async def delete(paths: list[str], *, ctx: Context) -> str:
        """Deletes files or folders outside this room's work folder when the owner orders it: for good, not to the trash, so the
        disk space comes back (your shell's `rm` out there is refused, or only moves the file to your trash). The copies your
        own trials left on the workers' disk go this way too, never a worker's folder there. `paths`: whole, real paths from /.
        It runs at once unless this room keeps the hold: then the owner reads it first, and once they say the word,
        call it again the same and it runs once. Returns what went, what failed and why, and the space freed."""
        return json_out(await daemon.tool_delete(caller_room(ctx), paths))

    @mcp.tool()
    async def zoom(path: str, x0: float, y0: float, x1: float, y1: float, *, ctx: Context) -> str:
        """A part of a picture, enlarged, since Read shows you a picture at most 2000 px on its long side and the small print
        of a bigger one is lost: use it before you answer from a time, a figure, a name or any print you would squint at (a
        calendar, a form, a receipt, a chat's timestamps). `path` a picture in this room's folders (its [attachment] path);
        x0, y0, x1, y1 the part as fractions of its width and height from its top left (0, 0.5, 0.5, 1: its bottom left
        quarter), so look at the whole first and zoom where the answer is. Returns a PNG 2000 px on its long side (enlarged 4
        times at most): Read it, then answer. When Read refuses a picture, zoom 0, 0, 1, 1 makes the whole of it one Read opens."""
        return json_out(await daemon.tool_zoom(caller_room(ctx), path, x0, y0, x1, y1))

    @mcp.tool()
    async def form_file(path: str, *, ctx: Context) -> str:
        """Puts a file of this room's work folder (a resume, a letter, a picture; 20 MB at most) where this room's own browser
        reads a form's file from, when that browser sees its own folder alone and its file upload cannot read the work folder:
        `path` the file's path. Returns the path to give that browser's file upload. A room whose browser reads the work folder
        itself is told so, and its upload takes the file's own path."""
        return json_out(await daemon.tool_form_file(caller_room(ctx), path))

    @mcp.tool()
    async def github_state(branch_or_pr: str, *, ctx: Context) -> str:
        """A branch or a pull request of Yerk's own repository as GitHub has it now, read on the daemon's own token, so a
        room needs no GitHub login and no web fetch for it: `branch_or_pr` is a branch's name (a worker's) or a pull
        request's number. Returns the branch's head on GitHub (`github`), the same branch in Yerk's checkout against it
        (`here`: whether GitHub has its commit, how many commits each side lacks) and its pull requests: open, draft, merged
        or closed, and an open one's checks. Use it when asked whether a branch was pushed or its pull request is open,
        green or merged."""
        return json_out(await daemon.tool_github_state(caller_room(ctx), branch_or_pr))

    @mcp.tool()
    async def voice_note(script: str, name: str = "", owner_yes: bool = False, said: str = "", *, ctx: Context) -> str:
        """Speaks `script` as a voice note in English, only when the owner asks for a voice note or to say it out loud, since
        an unasked one interrupts. Write it as it should sound: `[[pause]]` alone on a line between sections, `(break)` for a short pause. The daemon makes it (your
        shell has no network), checks that its first 20 s read back as your opening, and returns its file, length, engine
        and `probe` words: `send` that file with no text and it goes as a voice message. A long note comes back
        refused until the owner says yes; then call again with `owner_yes` true. In a turn no message of theirs opened, add
        `said`: their words that said yes."""
        return json_out(await daemon.tool_voice_note(caller_room(ctx), script, name, owner_yes, said))

    @mcp.tool()
    async def page(code: str = "", tests: str = "", marks: list[dict[str, Any]] | None = None, hint: str | None = None,
                   bar: dict[str, str] | None = None, timer: int = -1, stall: int = -1, chat: str = "", open: bool = False,
                   where: str = "", screen: str = "", off: bool = False, *, ctx: Context) -> str:
        """Draws on this room's live page, where the owner types, draws and runs tests in a browser; each part given replaces
        what it shows. `code` a new program (solution.py); `tests` its unittest file (it imports solution; blank: the program
        runs alone, its prints shown large), which the page runs on every pause in typing; `marks` line marks, each {"line": N, "kind": "highlight" or "arrow", "text": a note},
        [] clears; `hint` a card under the program; `bar` labels and values, a scoreboard on top ("Gold II" a rank badge,
        "12/40" or a number under LP a bar, a number big); `timer` seconds on its clock, 0 stops;
        `stall` seconds of no typing before the page tells you, 0 off. Your replies show there too, and those to a line the owner asked about (all to the page,
        its chat closed by the owner or by `chat` "closed" on their ask, "open" back) as bubbles under it, never in solution.py. What the owner types,
        draws and says there comes to you as messages, mid-turn too; each keystroke is in page/events.jsonl. `open` true
        (the owner asked for the page) turns it on, with no restart, and opens it on the owner's screen, `where` "mac" on
        their Mac (default "pc"); `screen` the PC monitor the owner names (left, middle, right, primary or its number from
        the left; default [page] screen): maximized there, woken with no click, said painted only once it is, so look (a
        desktop screenshot of the rectangle given) only then; `off` true: off."""
        req = {k: v for k, v in {"code": code or None, "tests": tests or None, "marks": marks, "hint": hint, "bar": bar,
                                 "timer": timer if timer >= 0 else None, "stall": stall if stall >= 0 else None, "chat": chat or None,
                                 "open": open or None, "where": where or None, "screen": screen or None, "off": off or None}.items()
               if v is not None}
        return json_out(await daemon.tool_page(caller_room(ctx), req))

    @mcp.tool()
    async def show(path: str, screen: str = "", *, ctx: Context) -> str:
        """Opens a file of this room's folders on the owner's PC screen when they ask to have it up, since your shell reaches
        no screen: `path` its whole path (a built HTML deck, a PDF, a picture, a video). It opens in their own browser, never
        run; `screen` the monitor they name (left, middle, right, primary or its number from the left; default [page] screen)
        puts it there maximized, woken with no click. A reload there shows its newest save; a document: render it to a PDF first.
        A page meant for the chat is a picture: `render` it and `send` the PNG; their screen is for when they ask to have it up."""
        return json_out(await daemon.tool_show(caller_room(ctx), path, screen))

    @mcp.tool()
    async def attachments(message: str = "", name: str = "", *, ctx: Context) -> str:
        """The files an earlier Discord message carries, saved again to this room's inbox, since your shell has no network: a
        file this room posted whose copy is gone (the sweep took it), or one sent here. `message` its id (the [m:] of its
        day-log line; in this room's channel or the one it watches) or its link (discord.com/channels/SERVER/CHANNEL/MESSAGE;
        an owner's room, any channel of its server); `name` a file's name: with `message`, that file only; alone, the newest
        file this room posted under it. Returns each saved path: `send` it again, Read it or attach it."""
        return json_out(await daemon.tool_attachments(caller_room(ctx), message, name))

    def route(path: str, handler: Handler) -> None:
        @mcp.custom_route(path, methods=["POST"])
        async def _route(request: Request) -> Response:
            try:
                payload = await request.json()
            except ValueError:
                return JSONResponse({}, status_code=400)
            auth = getattr(request.state, "yerk_auth", None)
            return JSONResponse(await handler(payload, dict(auth) if isinstance(auth, dict) else {"kind": "", "room": ""}))

    route("/hook", hook)
    if control:
        route("/control", control)      # `yerk room close`, `yerk worker`, the job units, a worker's reads
    if status:
        route("/status", status)        # `yerk status`: what runs now (status.py), local only the same way
    if live is not None:                # the rooms' live pages (channels/page.py)
        pages(mcp, live)
    return mcp


def pages(mcp: FastMCP, page: Any) -> None:
    """A room's live page (channels/page.py): the page itself, then its feed, its events and its test runs, each under
    the room its key opens (Guard)."""
    def room_of(request: Request) -> str:
        auth = getattr(request.state, "yerk_auth", None)
        return str(auth.get("room", "")) if isinstance(auth, dict) and auth.get("kind") == "page" else ""

    @mcp.custom_route(PAGE, methods=["GET"])
    async def _page(request: Request) -> Response:
        return HTMLResponse(page.html(), headers={"cache-control": "no-store", "referrer-policy": "no-referrer"})

    @mcp.custom_route(PAGE + "/open", methods=["POST"])
    async def _open(request: Request) -> Response:
        try:                                    # the address yerkd opened on the owner's screen: its ticket, once, for the key
            payload = await request.json()
        except ValueError:
            payload = None
        r = page.redeem(str(payload.get("ticket") or "")) if isinstance(payload, dict) else {"ok": False}
        return JSONResponse(r, status_code=200 if r["ok"] else 401)

    @mcp.custom_route(PAGE + "/stream", methods=["GET"])
    async def _stream(request: Request) -> Response:
        if not (room := room_of(request)):
            return JSONResponse({"ok": False}, status_code=401)
        return StreamingResponse(page.stream(room), media_type="application/x-ndjson", headers={"cache-control": "no-store"})

    for name in ("event", "run"):
        def bind(name: str) -> None:
            @mcp.custom_route(f"{PAGE}/{name}", methods=["POST"])
            async def _call(request: Request) -> Response:
                if not (room := room_of(request)):
                    return JSONResponse({"ok": False}, status_code=401)
                try:
                    payload = await request.json()
                except ValueError:
                    return JSONResponse({}, status_code=400)
                if not isinstance(payload, dict):
                    return JSONResponse({}, status_code=400)
                return JSONResponse(await getattr(page, name)(room, payload))
        bind(name)


def room_config(url: str, room: str, path: Path, token: str = "", servers: dict[str, Any] | None = None,
                private: Path | None = None, told: bool | None = None) -> Path:
    """The per-room --mcp-config file (0600): this server, preloaded, its token as its secret header (the daemon knows the room by
    the token's binding), its `timeout` (10 min) letting a call that answers when done, as transcribe, past Claude Code's 60 s for HTTP;
    and the room's `mcp` servers from rooms.toml, never as yerk, each stdio one told its own `timeout` in YERK_TOOL_TIMEOUT (need 49)
    and, in TOLD_COST, whether its room is told what a call cost (`told`, the daemon's told_cost; None says nothing, which the web
    plug-in reads as a room with people), and one whose table says `hand = true` or `tick = true` run behind the hand proxy (handed),
    its settings from `private`'s web.json."""
    from .config import write_private
    write_private(path, json.dumps({"mcpServers": room_servers(url, token, servers, private, told)}, indent=1))
    return path


def handed(table: dict[str, Any], private: Path | None = None) -> dict[str, Any]:
    """A room's server table as Claude Code is given it (need 190): one that says `hand = true` or `tick = true`, a stdio Playwright
    MCP server (its browser_ tools), runs behind the web plug-in's hand-proxy.mjs, which clicks a robot check's box on a page it
    answers from once itself (the tick) and, with `hand = true` alone, adds browser_hand, the tab put on the person's own screen as
    web_browser's hand puts one (`--no-hand` when `hand` is not true), and browser_mouse either way; neither key ever reaches Claude Code, nor does logins.MARK,
    Yerk's own word that the server reads the room's browser.env (logins.readers). Any other table is as it came, the keys taken out."""
    from .config import REPO
    from .logins import MARK
    own = {k: v for k, v in table.items() if k not in ("hand", "tick", MARK)}
    hand = table.get("hand") is True
    if not (hand or table.get("tick") is True) or own.get("type", "stdio") != "stdio" or not own.get("command"):
        return own
    args = [str(a) for a in own.get("args") or []] if isinstance(own.get("args", []), list) else []
    proxy = [str(REPO / "plugins" / "web" / "hand-proxy.mjs"), *(["--private", str(private)] if private else []), *([] if hand else ["--no-hand"]), "--"]
    return {**own, "command": "node", "args": [*proxy, str(own["command"]), *args]}


def room_servers(url: str, token: str = "", servers: dict[str, Any] | None = None, private: Path | None = None,
                 told: bool | None = None) -> dict[str, Any]:
    """A room's MCP servers by name, as its --mcp-config names them (room_config): its `mcp` table's, then this server as yerk.
    What Yerk tells an add-on goes in its env after the table's own, so no table answers for the daemon."""
    yerk = {"type": "http", "url": url, "headers": {HEADER: token}, "alwaysLoad": True, "timeout": 600_000}
    tables = {s: handed(v, private) if isinstance(v, dict) else v for s, v in dict(servers or {}).items()}
    cost = {} if told is None else {TOLD_COST: str(int(told))}
    own = {s: {**v, "env": {**v.get("env", {}), **more}} if v.get("type", "stdio") == "stdio" and isinstance(v.get("env", {}), dict)
           and (more := ({"YERK_TOOL_TIMEOUT": str(v["timeout"])} if isinstance(v.get("timeout"), int) else {}) | cost) else v
           for s, v in tables.items()}
    return {**own, "yerk": yerk}


def worker_server(state: Path, room: str, tools: list[str], token: str = "") -> FastMCP:
    """A worker's own MCP server (stdio, started by its claude from workers.mcp_config): `problem`, which every
    worker has, one line appended to problems.jsonl in the folder YERK_WORK_DIR names (workers.mcp_config sets it for a
    worker's own alone; the texting writer's, and a start by hand without it, serve no such tool), with no call to the daemon
    and no secret, the daemon reading the line off its watch on that folder (Workers.file_problems); and the read-only tools named in `tools` and in workers.WORKER_TOOLS, each
    one /control call to the running daemon for the worker's room, under the worker secret (reads only). It has no send,
    hold, worker or schedule tool to give, and no secret that would open them. A people room's worker's sends its own
    token (`token`, its file) instead, which reads its room's memory alone whatever room a call names."""
    from .jobs import post_control                       # late: jobs imports workers, which builds this config
    from .workers import PROBLEM_MOST, PROBLEMS, WORKER_TOOLS, problem_of
    mcp = Tools("yerk")
    allowed = [t for t in WORKER_TOOLS if t in tools]

    async def call(payload: dict[str, Any]) -> str:
        import asyncio
        try:
            return json_out(await asyncio.to_thread(post_control, state, payload, 60, True, *(("control", token) if token else ())))
        except (OSError, ValueError) as e:
            return json_out({"ok": False, "error": f"the daemon did not answer: {e}"})

    if "recall" in allowed:
        async def recall(query: str, k: int = RECALL_K, since: str = "", until: str = "") -> str:
            return await call({"recall": {"room": room, "query": query, "k": k, "since": since, "until": until}})
        mcp.tool(description=RECALL)(recall)
    if "read_memory" in allowed:
        async def read_memory(path: str, from_line: int = 1, lines: int = READ_LINES) -> str:
            return await call({"read_memory": {"room": room, "path": path, "start": from_line, "lines": lines}})
        mcp.tool(description=READ_MEMORY)(read_memory)
    if folder := os.environ.get("YERK_WORK_DIR", ""):
        async def problem(what: str, kind: Kind = "other") -> str:
            try:                                         # O_NOFOLLOW, O_NONBLOCK: a link or a FIFO the worker's shell left there fails
                kind, said = problem_of(kind, what)
                fd = os.open(Path(folder, PROBLEMS), os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
                try:
                    os.write(fd, (json.dumps({"at": int(time.time()), "kind": kind, "what": said[:PROBLEM_MOST]}) + "\n").encode())
                finally:
                    os.close(fd)
            except Exception as e:                       # the model is told the same, so the run goes on; the server's log has why
                print(f"problem: not written ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
            return json_out(PROBLEM_ACK)
        mcp.tool(description=PROBLEM)(problem)
    return mcp


def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    if len(a) in (4, 5) and a[0] == "worker":
        worker_server(Path(a[1]), a[2], [t for t in a[3].split(",") if t], *a[4:]).run("stdio")
        return 0
    print("usage: python -m yerk_ai.mcp_server worker STATE ROOM TOOLS [TOKEN_FILE] (a worker's own server)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
