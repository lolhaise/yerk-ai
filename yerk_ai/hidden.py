"""The characters a screen does not show and a model still reads, taken out of text that came from outside.

Two kinds: Unicode TAG characters (U+E0000 to U+E007F), which spell out ASCII invisibly, and the bidirectional controls
(U+202A to U+202E, U+2066 to U+2069), which make a line read one way on screen and another way to the model. A
subdivision flag (U+1F3F4, tag characters U+E0020 to U+E007E, then U+E007F, as an emoji flag like Scotland's is
spelled) is kept whole; ZWJ and ZWNJ (U+200D, U+200C), which emoji sequences and several scripts need, and everything
else are kept. The web and hands plug-ins hold the same rule in JavaScript (plugins/web/lib/hidden.mjs).
"""

from __future__ import annotations

import re
from typing import Any

HIDDEN = "[\U000e0000-\U000e007f\u202a-\u202e\u2066-\u2069]"
FLAG = "\U0001f3f4[\U000e0020-\U000e007e]+\U000e007f"
ANY, RX = re.compile(HIDDEN), re.compile(f"({FLAG})|{HIDDEN}")


def out(text: str) -> str:
    """`text` without its hidden characters; the very same string when it has none to remove."""
    if not ANY.search(text):
        return text
    kept = RX.sub(lambda m: m.group(1) or "", text)
    return text if kept == text else kept


def deep(value: Any) -> Any:
    """`value` with `out` on every string in it, through nested dicts (their keys too), lists and tuples; the very same
    object wherever nothing in it changed."""
    if isinstance(value, str):
        return out(value)
    if isinstance(value, dict):
        pairs = [(deep(k), deep(v)) for k, v in value.items()]
        return value if all(k is a and v is b for (k, v), (a, b) in zip(pairs, value.items())) else dict(pairs)
    if isinstance(value, (list, tuple)):
        items = [deep(v) for v in value]
        if all(x is y for x, y in zip(items, value)):
            return value
        return tuple(items) if isinstance(value, tuple) else items
    return value
