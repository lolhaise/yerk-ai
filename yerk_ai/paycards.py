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

import contextlib
import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, TypeGuard

from yerk_ai import words
from yerk_ai.config import write_private
from yerk_ai.logins import NAME                     # the browser plug-in's name rule for a kept file (hands' LOGIN_NAME)

EXPIRY = re.compile(r"(0?[1-9]|1[0-2])\s*/\s*(?:20)?(\d{2})")
BRANDS = ((re.compile(r"3[47]"), "Amex"), (re.compile(r"4"), "Visa"), (re.compile(r"5[1-5]|2[2-7]"), "Mastercard"),
          (re.compile(r"6(?:011|5)"), "Discover"))     # hands' BRANDS, so both say a card the same way
MOST = 80                                            # characters of a name on the card or a postal code
PAY_KEYS = frozenset({"action", "where", "tab", "card", "total", "site", "label", "spots", "confirmed"})   # what hands' pay takes
ORDER_KEYS = frozenset({"action", "where", "tab", "site", "label", "shows"})   # what its order takes, and nothing more: never `confirmed`
ORDER_MOST, ORDER_CHARS, ORDER_HEAD = 14, 200, 100   # the lines one order's card takes, the characters of each as the plug-in counts them, and in its first line
# a line of an order's page that says money or a way of paying, for the card's first line and the owner's standing word (same), by the plug-in's own list
# (hands, MONEY_SIGN and MONEY_WORD: the press goes by that one), so no card says that none is shown over a line that holds one; every line of the call
# stands below it
CURRENCY = "usd|cad|cdn|eur|gbp|aud|nzd|jpy|cny|chf|sek|nok|dkk|inr|mxn|brl|zar|sgd|hkd|krw|pln|czk|huf|ils|aed|kr|z\u0142"
AMOUNT = (r"\d[.,]\d{2}(?![\d%])|\d\s?(?:/|per )\s?(?:mo|month|yr|year|wk|week|day|ea|each|item|unit|order)\b|\d\s?% off|sav(?:e|es|ed) \d"
          r"|(?<![^\W_])(?:(?:" + CURRENCY + r")\s?\d+|\d+\s?(?:" + CURRENCY + r"))(?![^\W_])")
MONEY = re.compile(
    AMOUNT + r"|(?<![^\W_])(?:(?:pre|pr\u00e9|re|un|over|under|co|post|auto|micro)?-?pa(?:y(?:s|ing|ables?|ons|ant|ees?|ers?|ments?|outs?|back|day|wall|roll|slips?|stubs?|che(?:ck|que)s?|ez)?|y\u00e9e?s?|id|ie\w*)"
    r"|(?:sur|re|over|up|un)?-?charg\w*|(?:re|e)?-?bill(?:s|ed|ers?|ings?|able)?|invoic\w*|factur\w*|(?:gift|debit|credit|bank|e|i)?-?cards?"
    r"|cardholders?|cartes?|cost(?:s|ed|ings?|ly)?|co[u\u00fb]t(?:s|e|ent|er)?|pric(?:es?|ed|ey|ings?|y)|prix|frais|(?:sub|grand)?-?total(?:s|l?ed|l?ing)?"
    r"|fees?|d[e\u00e9]p[o\u00f4](?:sit|t)\w*|(?:over|past-)?dues?|(?:im)?balances?|soldes?|cr[e\u00e9]dit\w*|d[e\u00e9]bit\w*|(?:non)?refund\w*"
    r"|reimburs\w*|rembours\w*|free|gratuit\w*|complimentary|gratis|on the house|tax\w*|[ghpqt][sv]t|vat|tips?|discount\w*|coupons?|vouchers?"
    r"|rebates?|rabais|promo(?:s|tions?|tional)?|amounts?|montants?|ow(?:e|es|ed|ing)|cash|argent|cheques?|mon(?:ey|ies)|dollars?|cents?"
    r"|bucks?|euros?|sterling|wallets?|fund(?:s|ed)?|financ\w*|instal?lments?|loans?|leas(?:e|es|ed|ing)|rent(?:s|al|als|ed)?|interest|apr"
    r"|layaway|savings?|points?|rewards?|redeem\w*|donat\w*|shipping|purchas\w*|buy(?:s|ing|er)?|bought|sales?|sold|spen(?:d|ds|t|ding)"
    r"|ach(?:at|ats|eter|etez)|quot(?:e|es|ed|ations?)|expens\w*|subscri\w*|abonnements?|auto-?renew\w*|recurring|trials?|check-?out|insur\w*"
    r"|co-?insurance|deductibles?|out[- ]of[- ]pocket|settl\w*|remi(?:ts?|tted|ttance|ses?)|tariffs?|dut(?:y|ies)|postage|deduct\w*|withdr\w*"
    r"|penalt\w*|per month|monthly|yearly|annually|on file|in-?store|in (?:the |our |your |a )?(?:store|shop|person|branch)|on (?:delivery|pick-?up|collection|receipt)"
    r"|(?:at|upon|by|when you|before|after) (?:the )?(?:time of )?(?:pick[- ]?up|delivery|collection)|en magasin|at (?:the |our )?(?:counter|till|register|cash|front desk)"
    r"|cover(?:ed by|age)|covers? (?:the|your|up|all|\d+)|(?:next|your|account) statements?|net \d+|e-?transfers?|arrears|lev(?:y|ies)|premiums?|commissions?"
    r"|msrp|rrp|on us|rates (?:may )?apply|(?:hourly|daily|nightly|flat|standard) rates?|c\.?o\.?d|\u00e0 la livraison|au comptoir|au ramassage|(?:on|to|from|against) (?:your |my |the |a )?(?:\w+ )?(?:account|tab))(?![^\W_])", re.I)
# a line that only names what the next one says (the plug-in's MONEY_LABEL): "Payment method", then whatever way it is
LABEL = re.compile(
    r"(?:payment(?: methods?| options?| type| details)?|methods? of payment|billing(?: method)?|pay(?:ing)? (?:with|by|from|using)|paid (?:with|by|from)|charged? to"
    r"|bill(?:ed)? to|(?:(?:order|grand|estimated|your|sub|new|amount|balance|total)[ -]?){0,2}(?:total|amount|price|cost|balance|fee|charge|due|owing|deposit|payment"
    r"|tax)s?)(?: (?:due|owing|now|today|payable))?\s*\*?\s*:?", re.I)
CODE, NUMBER = re.compile(CURRENCY, re.I), re.compile(r"[.,]?\d[\d\s.,'\u2019]*")   # a price drawn in boxes of its own is a line for each part
SIGN = re.compile(r"[^\W\d_]{0,3}\W")             # "$", "US$": a currency's sign and nothing else, where one is in the line
# the browser plug-in's own line on a card (hands, ORDER_BEHIND), word for word: what stands under it is on the page behind the order's window, none of the
# order's own. There a shop's own talk is not compared: a line whose only words of money are TALK's (a promo's, a tip's, an article's), with no amount in it
# (PRICED, "costs 45" one too). Every word of being charged, billed or paid, of a price, a fee or what is due is none of them
BEHIND = "on the page behind it, not in the order:"
TALK = re.compile(
    r"(?<![^\W_])(?<!co-)(?:free|complimentary|gratis|costs?|sav(?:e[sd]?|ings?)|sales?|points?|rewards?|discount(?:s|ed)?|coupons?|promo(?:s|tions?|tional)?"
    r"|gift[- ]?cards?|insurances?|insured|coverage|covered by|buy(?:s|ing)?|purchas(?:es?|ing)|gratuit(?:e?s?|ement)|co[u\u00fb]ts?|rabais|sans frais"
    r"|tips?|spen(?:ds?|t|ding)|interest|premium|balances?|trials?|subscribe(?:rs?)?|shipping|sold|quotes?|money|financ(?:e|ial|ing)|withdraw(?:als?|ing|n|s)?"
    r"|in[- ]?store|in (?:the |our |your |a )?(?:store|shop|person|branch)|(?:health|loyalty|member(?:ship)?|rewards|points) cards?|tak(?:es?|ing) charge|due to(?! be\b))(?![^\W_])", re.I)
PRICED = re.compile(AMOUNT + r"|(?<![^\W_])co(?:sts?|[u\u00fb]ts?)\W{0,3}\d", re.I)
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


def on_file(private: Path, name: str) -> dict[str, Any]:
    """The card `name` as its file holds it, the name read as the plug-in reads one (trimmed, lower case, .card off); {} when no
    plain NAME.card is there or it does not read, a link never followed."""
    n = name.strip().lower().removesuffix(".card")
    p = path(private, n)
    try:
        if not NAME.fullmatch(n) or p.is_symlink() or not p.is_file():
            return {}
        with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as f:
            kept = json.load(f)
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def numbers(private: Path) -> tuple[str, ...]:
    """The saved cards' numbers, for a look by value: only of the shape save writes. Never logged, never in an answer."""
    kept = (on_file(private, p.stem).get("number") for p in (private / "secrets").glob("*.card"))
    return tuple(sorted({n for n in kept if isinstance(n, str) and digits(n) and luhn(n)}))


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


def plain(v: object) -> TypeGuard[str]:
    """A value the hold's preview shows as it stands: a string of one line with no control or format character in it."""
    return isinstance(v, str) and bool(v.strip()) and not any(unicodedata.category(c) in UNPLAIN for c in v)


def said(private: Path, name: str) -> str:
    """The card a pay names, as the hold says it: its brand and last four off the saved file by its name (the plug-in's
    rule: trimmed, lower case, .card off), never more of it; "" when no plain NAME.card of the shape save writes is there."""
    num = on_file(private, name).get("number")
    return f"{brand(num)} ending {num[-4:]}" if isinstance(num, str) and is_number(num) and digits(num) else ""


def parts(private: Path, name: str) -> dict[str, str] | None:
    """A saved card's parts in the order save writes them, for the owner's eyes alone (Yerkd.saved_parts: the owner's tap on a
    `saved` offer or /saved, never a room), off its file by its name as said() reads it; None when no plain NAME.card of that
    shape is there."""
    kept = on_file(private, name)
    return {k: kept[k] for k in PARTS} if all(isinstance(kept.get(k), str) for k in PARTS) else None


def preview(private: Path, tool: str, ti: dict[str, Any]) -> str:
    """A held purchase as the owner reads it before the word, the total first. Only an add-on's call whose action is pay and that holds
    nothing but the keys pay takes, with its total, site, card and label plain lines; "" for any other, shown as it was, so no part of a call
    is ever hidden behind words that do not say it. The word still releases the whole call (gates.call_key), and the ledger keeps it."""
    if ADDON.match(tool) and ti.get("action") == "order":       # one whose page does not say how it is paid: shown the same way
        return order(ti)
    if not ADDON.match(tool) or ti.get("action") != "pay" or not set(ti) <= PAY_KEYS:
        return ""
    if not all(plain(ti.get(k)) for k in ("total", "site", "card", "label")):
        return ""
    card = str(ti["card"])
    return words.PAY_HELD.format(total=ti["total"], site=ti["site"], card=card, said=said(private, card) or words.PAY_NO_CARD,
                                 label=ti["label"])


def weigh(lines: list[str]) -> list[str]:
    """What each line says of money or a way of paying, by the plug-in's own rule: "money", "talk" where all it says is a shop's talk (TALK), "" for nothing.
    A sign or a code is money too, and a number alone beside one that stands alone; one after a line about money goes with that line; and whatever stands
    after a line that only names it (LABEL, or one about money that ends in a colon) is money, as that line is."""
    said: list[str] = []
    was, names = "", False                                # the line before, and whether it only names this one
    for v in lines:
        sign, label = any(unicodedata.category(c) == "Sc" for c in v), bool(LABEL.fullmatch(v))
        alone = bool(CODE.fullmatch(v)) or sign and bool(SIGN.fullmatch(v))
        if (alone or label) and NUMBER.fullmatch(was):
            said[-1] = "money"
        about = alone or sign or bool(MONEY.search(v))
        named, names = names, label or about and v.endswith(":")
        if about or named:
            # the promo words out of it, a word in the place of each, since "from your savings account" names one; what is left is asked again
            said.append("money" if named or names or alone or sign or PRICED.search(v) or MONEY.search(TALK.sub("x", v)) else "talk")
        else:
            said.append(said[-1] if said and NUMBER.fullmatch(v) else "")
        was = v
    return said


def about_money(lines: list[str]) -> list[str]:
    """The lines that say money or a way of paying (weigh), a shop's talk among them."""
    return [v for v, kind in zip(lines, weigh(lines)) if kind]


def counted(lines: list[str]) -> tuple[list[str], list[str]]:
    """The lines about money the card says first and the owner's standing word compares (same), by where they stand: the order's own, each of them above the
    plug-in's line (BEHIND), and under it, on the page behind, each but a shop's talk. With no such line in the call nothing is said to be behind."""
    at = lines.index(BEHIND) if BEHIND in lines else len(lines)
    return about_money(lines[:at]), [v for v, kind in zip(lines[at + 1:], weigh(lines[at + 1:])) if kind == "money"]


def says(lines: list[str]) -> str:
    """What an order's page says of money in one line, each line that counts cut to fit it; where none does, that none is shown."""
    if money := " / ".join(words.line(v, ORDER_HEAD) for where in counted(lines) for v in where):
        return words.ORDER_SAYS.format(lines=money)
    return words.ORDER_SILENT_BEHIND if BEHIND in lines else words.ORDER_SILENT


def order(ti: dict[str, Any]) -> str:
    """A held order as the owner reads it before the word: the site and what its page says of money (says), the button, every line of the page the call
    holds, said to be the room's since Yerk AI cannot see that page, and last, always, that a card kept there could still be charged. "" for a
    call with another key or a value that is no plain line (a break, a mark that turns text round, a fence), shown as it was."""
    lines = ti.get("shows")
    if not set(ti) <= ORDER_KEYS or not isinstance(lines, list) or not 0 < len(lines) <= ORDER_MOST:
        return ""
    if not all(plain(v) and "```" not in v for v in [*(v for k, v in ti.items() if k != "shows"), ti.get("tab"), ti.get("site"), ti.get("label"), *lines]) \
            or any(len(v) > ORDER_CHARS for v in lines):
        return ""
    return words.ORDER_HELD.format(site=ti["site"], money=says(lines), label=ti["label"], lines="\n".join(lines))


def same(tool: str, ti: dict[str, Any]) -> tuple[str, str, list[str], list[str]] | None:
    """What makes an order the same order for the owner's standing word on one (Yerkd.orders): its site, its button's words and the lines about money that
    count (counted), the order's own and the page's behind it, each as it stands. None for a call that is no plain order: one `order` gives no card for was
    never shown in words."""
    return (ti["site"], ti["label"], *counted(ti["shows"])) if ADDON.match(tool) and ti.get("action") == "order" and order(ti) else None


def ordered(call: str) -> tuple[str, dict[str, Any]]:
    """An add-on's order as its approval's row keeps it (gates.call_key), its tool and its input; ("", {}) for any other call."""
    tool, _, rest = call.partition(" ")
    with contextlib.suppress(ValueError):
        if ADDON.match(tool) and isinstance(ti := json.loads(rest), dict) and str(ti.get("action")).lower() == "order":
            return tool, ti
    return "", {}


def standing(row: object) -> TypeGuard[dict[str, Any]]:
    """A standing order's row that reads whole: a site, a button's words and the message that gave it, each a text, and its lines about money a list of them,
    those on the page behind the order's window in a list of their own, where there are any."""
    return isinstance(row, dict) and all(isinstance(row.get(k), str) and row[k] for k in ("site", "label", "by")) and all(
        isinstance(at, list) and all(isinstance(v, str) for v in at) for at in (row.get("money"), row.get("behind", [])))


def alike(row: dict[str, Any], one: tuple[str, str, list[str], list[str]]) -> bool:
    """Whether the order `one` (same) says of money what the standing order's row does: the same lines in the same place, in whatever order they stand."""
    return sorted(row["money"]) == sorted(one[2]) and sorted(row.get("behind", [])) == sorted(one[3])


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
    file = path(private, name)
    if file.is_symlink() or (file.exists() and not file.is_file()):
        return {"ok": False, "line": words.CARD_LINK.format(name=name)}
    again = file.exists()
    body = json.dumps({"number": number, "expiry": f"{exp[1].zfill(2)}/{exp[2]}", "cvc": cvc.strip(), "holder": holder.strip(),
                       "postal": postal.strip(), "saved": date.today().isoformat()})
    write_private(file, body + "\n")                 # whole or not at all, never a half-written card
    said = {"name": name, "brand": brand(number), "last4": number[-4:]}
    return {"ok": True, "again": again, **said, "line": (words.CARD_REPLACED if again else words.CARD_SAVED).format(**said)}
