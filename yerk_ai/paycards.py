"""Saves a card you approve for buying with the /card slash command as a secret file only yerkd writes, unseen by any room.

Before it (need 140), a room asked to buy something reached the checkout's total and stopped: it held no card, and a card
typed through a tool call lands in the room's kept transcript. /card, the owner's own slash command, comes to the daemon as
an interaction, never as a message, so no room's session sees it: the card is written as NAME.card in the private folder's
secrets/ (JSON number, expiry, cvc, holder and postal, 0600 in a 0700 folder), and the browser plug-in types it into a
checkout's card fields by that name, only in a pay call the owner's word released for one total (hands, browser pay; the
money gate holds that call with its total shown). Saving a card is the approval: a card no /card saved is none a room can
pay with. numbers() reads the saved numbers back, and shown() each one as a line may hold it, for the places that look for
one by value beside logins.passwords() (doctor.kept: the seen refusal, the doctor's scan and its scrub). parts() reads one
card's parts by name for the owner's own tap on a saved secret's offer or his /saved, to him alone (Yerkd.saved_parts)."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from yerk_ai import words
from yerk_ai.logins import NAME                     # the browser plug-in's name rule for a kept file (hands' LOGIN_NAME)

EXPIRY = re.compile(r"(0?[1-9]|1[0-2])\s*/\s*(?:20)?(\d{2})")
BRANDS = ((re.compile(r"3[47]"), "Amex"), (re.compile(r"4"), "Visa"), (re.compile(r"5[1-5]|2[2-7]"), "Mastercard"),
          (re.compile(r"6(?:011|5)"), "Discover"))     # hands' BRANDS, so both say a card the same way
MOST = 80                                            # characters of a name on the card or a postal code
PAY_KEYS = frozenset({"action", "where", "tab", "card", "total", "site", "label", "spots", "confirmed"})   # what hands' pay takes
ADDON = re.compile(r"^mcp__(?!yerk__)")              # an add-on's tool, as the money-action rule reads it (gates.EXTERNAL)
UNPLAIN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})   # a line break, a tab, a bidi override: no plain line
PARTS = ("number", "expiry", "cvc", "holder", "postal")   # a card's parts, in the order save writes them


def luhn(number: str) -> bool:
    """The check digit every card number carries, so a number typed wrong is refused before it is kept."""
    total = 0
    for i, d in enumerate(reversed(number)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def brand(number: str) -> str:
    return next((b for p, b in BRANDS if p.match(number)), "card")


def path(private: Path, name: str) -> Path:
    return private / "secrets" / f"{name}.card"


def numbers(private: Path) -> tuple[str, ...]:
    """The saved cards' numbers, for a look by value: only a plain NAME.card of the shape save writes; a link, a file that
    cannot be read or one of another shape is skipped. Never logged, never in an answer."""
    out = set[str]()
    for p in sorted((private / "secrets").glob("*.card")):
        try:
            if not NAME.fullmatch(p.stem) or p.is_symlink() or not p.is_file():
                continue
            with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as f:
                kept = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(kept, dict) and isinstance(n := kept.get("number"), str) and digits(n) and luhn(n):
            out.add(n)
    return tuple(sorted(out))


def shown(private: Path) -> tuple[str, ...]:
    """Each saved card's number as a line may hold it, as the browser plug-in scrubs it: whole, in fours with spaces or
    dashes, and an Amex's 4-6-5."""
    out = set[str]()
    for n in numbers(private):
        for groups in ([n[i:i + 4] for i in range(0, len(n), 4)], [n[:4], n[4:10], n[10:]] if len(n) == 15 else []):
            out.update(sep.join(groups) for sep in (" ", "-") if groups)
        out.add(n)
    return tuple(sorted(out))


def is_number(value: str) -> bool:
    """A value doctor.kept looks for that is a saved card's number in a shape shown() gives it (digits, a space or a dash
    between groups, the check digit right), so the line holding it is said as a card's own kind, never a saved password's."""
    n = re.sub(r"[ -]", "", value)
    return digits(n) and 12 <= len(n) <= 19 and luhn(n)


def plain(v: object) -> bool:
    """A value the hold's preview shows as it stands: a string of one line with no control or format character in it."""
    return isinstance(v, str) and bool(v.strip()) and not any(unicodedata.category(c) in UNPLAIN for c in v)


def said(private: Path, name: str) -> str:
    """The card a pay names, as the hold says it: its brand and last four off the saved file by its name (the plug-in's
    rule: trimmed, lower case, .card off), never more of it; "" when no plain NAME.card of the shape save writes is there."""
    n = name.strip().lower().removesuffix(".card")
    p = path(private, n)
    try:
        if not NAME.fullmatch(n) or p.is_symlink() or not p.is_file():
            return ""
        with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as f:
            kept = json.load(f)
    except (OSError, ValueError):
        return ""
    num = kept.get("number") if isinstance(kept, dict) else None
    return f"{brand(num)} ending {num[-4:]}" if isinstance(num, str) and is_number(num) and digits(num) else ""


def parts(private: Path, name: str) -> dict[str, str] | None:
    """A saved card's parts in the order save writes them, for the owner's eyes alone (Yerkd.saved_parts: the owner's tap on a
    `saved` offer or /saved, never a room), off its file by its name as said() reads it; None when no plain NAME.card of that
    shape is there."""
    n = name.strip().lower().removesuffix(".card")
    p = path(private, n)
    try:
        if not NAME.fullmatch(n) or p.is_symlink() or not p.is_file():
            return None
        with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as f:
            kept = json.load(f)
    except (OSError, ValueError):
        return None
    return {k: kept[k] for k in PARTS} if isinstance(kept, dict) and all(isinstance(kept.get(k), str) for k in PARTS) else None


def preview(private: Path, tool: str, ti: dict[str, Any]) -> str:
    """A held purchase as the owner reads it before the word, the total first, beside a text's, an email's and a delete's
    (texts.preview, emails.preview, deletes.preview): before it they were shown the call's key, a line of JSON whose last
    key was the total. Only an add-on's call whose action is pay and that holds nothing but the keys pay takes, with its
    total, site, card and label plain lines; "" for any other, shown as it was, so no part of a call is ever hidden behind
    words that do not say it. The word still releases the whole call (gates.call_key), and the ledger keeps it."""
    if not ADDON.match(tool) or ti.get("action") != "pay" or not set(ti) <= PAY_KEYS:
        return ""
    if not all(plain(ti.get(k)) for k in ("total", "site", "card", "label")):
        return ""
    card = str(ti["card"])
    return words.PAY_HELD.format(total=ti["total"], site=ti["site"], card=card, said=said(private, card) or words.PAY_NO_CARD,
                                 label=ti["label"])


def digits(s: str) -> bool:
    """ASCII digits only: str.isdigit() takes a superscript or another script's digits, which int() or the plug-in refuse."""
    return s.isascii() and s.isdigit()


def save(private: Path, name: str, number: str, expiry: str, cvc: str, holder: str = "", postal: str = "") -> dict[str, Any]:
    """Write the card, the owner's own word, so replacing one of the same name is theirs to do (a new card). The line back
    names the card, its brand and its last four digits, never the number, the expiry or the cvc."""
    name = name.strip().lower().removesuffix(".card")
    number = re.sub(r"[\s-]", "", number)
    exp = EXPIRY.fullmatch(expiry.strip())
    if not NAME.fullmatch(name):
        return {"ok": False, "line": words.CARD_NAME}
    if not (digits(number) and 12 <= len(number) <= 19 and luhn(number)):
        return {"ok": False, "line": words.CARD_NUMBER}
    if not exp:
        return {"ok": False, "line": words.CARD_EXPIRY}
    if not (digits(cvc.strip()) and len(cvc.strip()) in (3, 4)):
        return {"ok": False, "line": words.CARD_CVC}
    if any(len(v) > MOST or "\n" in v or "\r" in v for v in (holder, postal)):
        return {"ok": False, "line": words.CARD_LONG}
    folder = private / "secrets"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file, tmp = path(private, name), folder / f".{name}.card.tmp"
    if file.is_symlink() or (file.exists() and not file.is_file()):
        return {"ok": False, "line": words.CARD_LINK.format(name=name)}
    again = file.exists()
    body = json.dumps({"number": number, "expiry": f"{exp[1].zfill(2)}/{exp[2]}", "cvc": cvc.strip(), "holder": holder.strip(),
                       "postal": postal.strip(), "saved": date.today().isoformat()})
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w") as f:
        f.write(body + "\n")
    os.replace(tmp, file)                            # whole or not at all, never a half-written card
    said = {"name": name, "brand": brand(number), "last4": number[-4:]}
    return {"ok": True, "again": again, **said, "line": (words.CARD_REPLACED if again else words.CARD_SAVED).format(**said)}
