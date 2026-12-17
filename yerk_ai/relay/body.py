"""An install's body, read whole and written anew. Two readers of one body are never proven to agree on it, and a message may name another
server's, which Discord would then copy into it, so Discord gets nothing the relay did not read and write itself: JSON is parsed and dumped
again, a form taken apart and put together under a boundary of the relay's own. A file's bytes alone go as they came. What is not read whole
is refused, and so is JSON long enough to keep everyone waiting while it is parsed."""
from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable
from typing import Any, NamedTuple

from .table import digest

BODY = 25 * 1024 * 1024                                   # a form, at most
JSON = 128 * 1024                                         # and JSON, wherever it stands: a message has room in it, and the widest is read and written in 18 ms
FILES = 10                                                # as many as Discord takes in a message
HEAD = 4096                                               # the head of a form's part, at most
KIND = re.compile(r"application/json|multipart/form-data; boundary=([A-Za-z0-9'_-]{1,70})")
# The two lines a form's part is headed with, as the Discord library writes them. A file's name may hold a quote or a backslash behind a
# backslash and no end of a line; its type is never one that a reader would take apart again.
NAMED = re.compile(rb'(?i:Content-Disposition): form-data; name="(payload_json|files\[(?:\d|[1-9]\d)\])"'
                   rb'(?:; filename="((?:[^"\\\x00-\x1f\x7f]|\\["\\])*)")?')
TYPED = re.compile(rb"(?i:Content-Type): ((?!(?i:multipart|message)/)[\w.+-]{1,64}/[\w.+-]{1,64})(?:; charset=utf-8)?")
NAMES = re.compile(r"\W*name[\W\d]*=", re.I)              # in a file's name behind a `;`, what a reader that knows no `\"` takes for the part's name
# A key in an install's JSON: none that a reader who minds no case would take for one of the two the relay looks for. And JSON in which no `\u`
# stands for half of a character, which some readers drop.
KEY = re.compile(r"message_reference|nonce|(?!(?i:message_reference|nonce)\Z)[A-Za-z0-9_-]{1,100}")
WHOLE = re.compile(rb"(?:[^\\]++|\\(?:[^u]|u(?:[dD][89abAB]..\\u[dD][c-fC-F]..|(?![dD][89a-fA-F])....)))*+", re.S)


class TooLong(ValueError):
    """More than may be read."""


class Body(NamedTuple):
    """A body as it was read: its JSON, that JSON written anew, each `message_reference` in it, and a form's files, each its head and its bytes."""
    data: Any = None
    text: bytes = b""
    refs: tuple[Any, ...] = ()
    files: list[tuple[bytes, memoryview]] | None = None

    def sent(self) -> tuple[str, list[bytes | memoryview]]:
        """Its type and its pieces as they go to Discord, a form's under a boundary no one could know when its files were written."""
        if self.files is None:
            return "application/json" if self.text else "", [self.text] if self.text else []
        mark, pieces = secrets.token_hex(16), list[bytes | memoryview]()
        parts: list[tuple[bytes, bytes | memoryview]] = [(head_of(b"application/json", b"payload_json"), self.text), *self.files]
        for head, content in parts:
            pieces += [f"--{mark}\r\n".encode() + head, content, b"\r\n"]
        return f"multipart/form-data; boundary={mark}", [*pieces, f"--{mark}--\r\n".encode()]


def head_of(kind: bytes, name: bytes, file: bytes | None = None) -> bytes:
    named = b'Content-Disposition: form-data; name="' + name + b'"' + (b"" if file is None else b'; filename="' + file + b'"')
    return b"Content-Type: " + kind + b"\r\n" + named + b"\r\n\r\n"


def longest(kind: str) -> int:
    """The most bytes a body of this type may have, 0 for a type that is not read."""
    m = KIND.fullmatch(kind)
    return 0 if m is None else BODY if m[1] else JSON


def parsed(text: bytes | bytearray | memoryview, hook: Any = None) -> Any:
    """JSON that is short enough to be parsed."""
    if len(text) > JSON:
        raise TooLong
    return json.loads(bytes(text).decode(), object_pairs_hook=hook)


def read(kind: str, body: bytes | bytearray, install: str, weigh: Callable[[int], object] = lambda n: None) -> Body:
    """The body of one call of this install's. ValueError or RecursionError for one that is not read whole. `weigh` hears how many bytes of JSON it
    brings before they are parsed. A nonce in it becomes the install's own: to Discord every install is one author, the bot, and it answers a nonce
    it knows from that author with the message it came with."""
    refs: list[Any] = []

    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        """An object whose keys each stand once: of two, Discord might read the one this did not."""
        if len(d := dict(pairs)) != len(pairs) or not all(map(KEY.fullmatch, d)):
            raise ValueError
        if d.get("nonce") is not None:
            if type(d["nonce"]) not in (int, float, str):
                raise ValueError
            d["nonce"] = digest(f"{install} {d['nonce']}")[:25]          # the same for its own second try, and no other install can make it
        if d.get("message_reference") is not None:
            refs.append(d["message_reference"])
        return d
    m = KIND.fullmatch(kind)
    if m is None:
        raise ValueError
    text, files = form(b"--" + m[1].encode(), body) if m[1] else (body, None)
    if len(text) > JSON:
        raise TooLong
    weigh(len(text))
    if not WHOLE.fullmatch(text):
        raise ValueError
    data = parsed(text, once)
    return Body(data, json.dumps(data, allow_nan=False).encode(), tuple(refs), files)


def form(mark: bytes, body: bytes | bytearray) -> tuple[bytes | memoryview, list[tuple[bytes, memoryview]]]:
    """A form's `payload_json`, `{}` for a form without one, and its files. ValueError for a form with any part but that and `files[n]`, with one
    of them twice or eleven files, or with its boundary anywhere but between two parts."""
    view, at, found, files = memoryview(body), len(mark), dict[bytes, bytes | memoryview](), []
    if not body.startswith(mark):
        raise ValueError
    while body[at:at + 2] == b"\r\n":
        gap = body.find(b"\r\n\r\n", at + 2, at + HEAD)
        end = body.find(mark, gap + 4)
        if gap < 0 or end < gap + 6 or body[end - 2:end] != b"\r\n":
            raise ValueError
        lines, content = bytes(view[at + 2:gap]).split(b"\r\n"), view[gap + 4:end - 2]
        named, typed = [m for x in lines if (m := NAMED.fullmatch(x))], [m for x in lines if (m := TYPED.fullmatch(x))]
        if len(named) != 1 or len(typed) > 1 or len(named) + len(typed) != len(lines) or named[0][1] in found:
            raise ValueError
        name, file = named[0].groups()
        if file is not None and (name == b"payload_json" or any(NAMES.match(x) for x in file.decode().split(";")[1:])):
            raise ValueError
        found[name], at = content, end + len(mark)
        if name != b"payload_json":
            files.append((head_of(typed[0][1] if typed else b"application/octet-stream", name, file), content))
        if len(files) > FILES:
            raise ValueError
    if not found or body[at:at + 5] not in (b"--", b"--\r\n"):
        raise ValueError
    return found.get(b"payload_json", b"{}"), files
