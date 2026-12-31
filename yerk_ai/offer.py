"""The owner's go said first: words to send that a room showed the owner, with who gets them, compared with the call that sends them. Where the two are the
same and the owner's next words were a plain go-ahead ("send it"), the call needs no card (Yerkd.said_first): the owner has just read all it would show.

- The draft is the one piece of code in the offer, a fenced block or an inline span, of SPAN characters or more unless it stands alone on its line, read
  as Discord shows it (draft). With two of them "send it" does not say which, and a backtick that closes nothing leaves in doubt what was shown: neither is a draft.
- The words: the draft is the call's text, character for character but for line endings and the white space round it, and an email's subject stands in
  the offer on a line of its own (stands).
- Who gets them: the line right above the draft and the go's own word name one person, the call's (meant), by the number or the address itself or by
  the first name the owner's lists (texting/people.toml, and names.toml beside it) have for it.

Everything here compares and nothing judges. What it cannot tell is a no, and a no is the card, as ever."""
from __future__ import annotations

import json
import re
from typing import Any, NamedTuple

from . import emails, texts
from .gates import HIM, Go
from .texting.people import People, Person

SPAN = 12                        # the characters from which an inline code span is words to send, not a name or a command
# a fenced block, less the language Discord takes off its first line and never shows, or an inline span on one line
CODE = re.compile(r"(?<!`)```(?!`)(?:[A-Za-z0-9_+\-.#]+\n)?(.+?)(?<!`)```(?!`)|(?<!`)(`{1,2})(?!`)([^\n]+?)(?<!`)\2(?!`)", re.S)
HERE = "\0"                      # where the draft stood, in the words round it
NUMBER = re.compile(r"\+?\(?\d[\d\s().-]{3,}\d")
MARKS = re.compile(r"[\w'\s*_#<>:,.()\"+@/-]*")           # the marks a line that says who may hold: a question, an "&" or an emoji may say more
HIDES = re.compile(r"[*_~|`\\<>\[\]]")                   # what Discord may take for its own outside a code block, and not show
# a line that names a person by name alone says only who gets the words: with any word but these beside it ("Dana's mother", "Dana and Lee",
# "about Dana") it may name somebody the code does not know, so it is no name. None of them is a name itself
PLAIN = frozenset("to for the a this that is it here here's i i'd i'll would you you'd your text texts message sms imessage email mail e note draft "
                  "words version reply answer back send sending say saying tell goes going now again new updated proposed him her them".split())
NOT = frozenset("not no never don't dont isn't and or both except but instead cc also about from".split())     # beside a number: it may be another's


class Draft(NamedTuple):
    text: str                    # the words to send, as they were shown
    above: list[str]             # the lines over them, the nearest first
    rest: list[str]              # every line of the offer outside them


def draft(posts: list[str]) -> Draft | None:
    """The one draft of an offer, its posts in order, else None. Each post is read by itself, as Discord shows it: a block cut in two by the
    2,000 characters a post holds is two."""
    found: list[str] = []

    def out(m: re.Match[str]) -> str:
        line = m.string[m.string.rfind("\n", 0, m.start()) + 1:].partition("\n")[0]
        if m[1] is None and len(m[3]) < SPAN and line.strip() != m[0]:
            return m[3]
        found.append(m[1] or m[3])
        return HERE
    round_ = "\n".join(CODE.sub(out, p.removesuffix(f" ({i}/{len(posts)})")) for i, p in enumerate(posts, 1))
    if len(found) != 1 or round_.count(HERE) != 1 or "`" in round_ or "||" in round_ or any("\\`" in p for p in posts):
        return None                                                         # "||" hides what stands in it until it is tapped
    above, below = round_.split(HERE)
    return Draft(same_words(found[0]), above.split("\n")[::-1], [*above.split("\n"), *below.split("\n")])


def same_words(text: str) -> str:
    """Words as they are compared: every line ending one, none of the white space round them; not one character else."""
    return re.sub(r"\r\n?", "\n", text).strip()


def alike(a: str, b: str) -> bool:
    """Whether two handles are one: an address in any case, a number by its digits, one written without its country code by its last ten."""
    a, b = sorted((texts.same(a), texts.same(b)), key=len)
    return bool(a) and (a == b or a.isdigit() and b.isdigit() and len(a) == 10 and b.endswith(a))


def theirs(to: str, who: People) -> list[Person]:
    """The person `to` reaches, as each list has them: one, or one by two names; none where it is in no list."""
    return [p for p in who.people.values() if any(alike(h, to) for h in p.handles)]


def meant(line: str, whom: str, to: str, who: People) -> bool:
    """Whether `line`, the one above the draft, and `whom`, the word the go itself names someone by, name one person and that is the one `to`
    reaches. HIM names nobody; another known name in either, in any form ("Dana's"), and it is not."""
    line, whom = line.replace("’", "'").casefold(), "" if whom in HIM else whom.casefold()
    mine = theirs(to, who)
    bare = line.replace("*", "")
    given = [a.rstrip(".") for a in emails.ADDRESS.findall(bare)] + NUMBER.findall(left := emails.ADDRESS.sub(" ", bare))
    if not all(alike(g, to) for g in given):
        return False

    def said(name: str) -> str:
        return f" {' '.join(re.findall(r'[^\W_]+', name.casefold()))} "
    # split at every mark here, an apostrophe too: a name in any form counts against the line, and only one that stands clean for it
    if any(said(n).strip() and said(n) in said(f"{left} {whom}") for n in [who.owner, *(p.first for p in who.people.values() if p not in mine)]):
        return False
    words = re.findall(r"[\w']+", NUMBER.sub(" ", left).replace("_", " "))
    names = [re.findall(r"[\w']+", p.first.replace("’", "'").casefold()) for p in mine]
    if whom and [whom] in names:                                 # the go's own word is their name, whatever the line leaves open
        return True
    if not MARKS.fullmatch(line):
        return False
    rest = [w for w in words if w not in PLAIN and not any(w in n for n in names)]     # what may be somebody the code does not know
    if whom:                     # a person in no list: the word that stands beside their number
        return bool(given) and not mine and rest == [whom]
    if given:                    # a number a list has a name for, beside any other word, may be the wrong one
        return not NOT.intersection(words) and not (mine and rest)
    return not rest and any(not PLAIN.issuperset(n) and f" {' '.join(n)} " in f" {' '.join(words)} " for n in names)


def stands(posts: list[str], go: Go, kind: str, call: dict[str, Any], who: People) -> bool:
    """Whether the offer `posts` showed just what `call` sends, one text or one email (`kind`) as its tool sends it, to the one person the offer and
    `go` name. A list of texts, a group chat, a second address or a file is more than an offer shows."""
    shown = draft(posts)
    to = [call.get("to")] if kind == "text" else call.get("to") or []
    if shown is None or go.kind not in ("", kind) or call.get("files") or len(to) != 1 or not texts.same(to[0]):     # a list of texts has no `to`
        return False
    if not shown.text or shown.text != same_words(str(call["text"])):
        return False
    above = [x for x in shown.above if x.strip()]
    if kind == "email":
        subject = str(call["subject"]).strip()
        if not subject or HIDES.search(subject) or subject not in map(titled, shown.rest):
            return False
        above = [x for x in above if titled(x) != subject]          # over the draft or not, it says nothing of who
    return meant(above[0] if above else "", go.whom, str(to[0]), who)


def unnamed(posts: list[str], go: Go, kind: str, call: dict[str, Any], who: People) -> str:
    """The first name the list has for the person of `call`, where that name is all the offer lacked: with it in the go it would stand. "" otherwise."""
    to = str((call.get("to") if kind == "text" else (call.get("to") or [""])[0]) or "")
    first = next((p.first for p in theirs(to, who)), "")
    return first if first and go.whom in ("", *HIM) and stands(posts, go._replace(whom=first), kind, call, who) else ""


def on_card(go: Go, call: str, who: People) -> bool:
    """Whether a go said after a card is for the held `call` (gates.call_key) that card shows: what it names has to be that call's own. "Text her that"
    is no go for an email, "send it to dana" is one for a text or an email to Dana alone, and him or her is one person."""
    if go == ("", ""):
        return True
    tool, _, rest = call.partition(" ")
    if (kind := "text" if tool == texts.TOOL else "email" if tool == emails.TOOL else "") == "" or go.kind not in ("", kind):
        return False
    ti = json.loads(rest)
    to = [r["to"] for r in texts.listed(ti)] or ([ti["to"]] if kind == "text" else ti["to"])
    return go.whom in ("", "them") or len(to) == 1 and bool(texts.same(to[0])) and (go.whom in HIM or meant("", go.whom, to[0], who))


def titled(line: str) -> str:
    """What a line says as an email's subject: all of it, or what stands after "Subject:", with no mark round it."""
    return re.sub(r"(?i)^[*_#>\s-]*subject[*_\s]*:", "", line).strip("*_#> ")
