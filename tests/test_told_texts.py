"""A text the code tells a room says what a thing does; a state of the world (who can see a repository, which accounts an install
has, what a vendor charges, what is not built yet) can flip after the text is written, so it lives in a value the code reads when the
text is used, never in the sentence. A test cannot know the world, since it runs on any machine, but it can know the shape of a
sentence: this one reads every text a room is told and fails on six shapes of a state said as a word.

The texts: every tool's text in `yerk_ai/mcp_server.py`, read off its syntax tree (the module constant its `description=` names,
an f-string's `{...}` one placeholder word, else the docstring of its function, under the tool decorator or handed to it by a
call); every `description:` of the web plug-in's
tools and their parameters, read off `plugins/web/lib/tools.mjs`, where a template's `${...}` and any other joined operand is one
placeholder word (a value the code reads is no word of the sentence); `yerk_ai/mechanics.md` whole; and the `what`, `how`, `needs`,
`free_path` and `why_not` of every entry of `abilities.toml`.

A sentence that fires a shape has three ways out. Move the state into a value the code reads when the text is used. Give the
sentence its day, an ISO day in the same sentence (visibility, now-words, coming and only-one only): a dated fact tells its reader how
old it is. Or, when the sentence describes what the code does and states nothing about the world, excuse it on the line directly
above the text (a server tool's: above its decorator, its call or its constant) with `# flips-ok(<shape>): <reason>`, `// flips-ok(<shape>): <reason>` in the
plug-in, the reason five words or more; an excuse whose shape does not fire under it fails, and `mechanics.md` takes none. An amount
passes only when AMOUNTS below ties it to the constant the code charges by and that constant still says it in those words."""
import ast
import importlib
import re
import tomllib
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import pytest

from yerk_ai import mcp_server, transcribe

REPO = Path(__file__).resolve().parent.parent
SERVER = REPO / "yerk_ai" / "mcp_server.py"
WEB = REPO / "plugins" / "web" / "lib" / "tools.mjs"
MECHANICS = REPO / "yerk_ai" / "mechanics.md"
ABILITIES = REPO / "abilities.toml"
FIELDS = ("what", "how", "needs", "free_path", "why_not")
VALUE = "VALUE"  # what a template's ${...}, or any operand a description joins, is read as: one word, never a number


class Told(NamedTuple):
    source: str  # server, web, mechanics or abilities
    key: str  # the tool's name, tool.parameter, the file's name, or ability.field
    text: str
    where: tuple[Path, int]  # the file and the line the text starts on (a server tool's: its decorator's, call's or constant's); its excuse is the line above


# ---- the collector -------------------------------------------------------------------------------------------------------------------

def _is_tool(d: ast.expr) -> bool:
    f = d.func if isinstance(d, ast.Call) else d
    return isinstance(f, ast.Attribute) and f.attr == "tool" and isinstance(f.value, ast.Name) and f.value.id == "mcp"


def _said(node: ast.expr) -> str:
    """A module constant's text: its strings, an f-string's `{...}` and any other operand it joins one placeholder word (VALUE)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_said(v) if isinstance(v, ast.Constant) else VALUE for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _said(node.left) + _said(node.right)
    return VALUE


def server_texts(path: Path = SERVER) -> list[Told]:
    """Each tool's text, once: a `description=` naming a module constant, the constant's text at its first line; else the docstring
    of a function under the tool decorator (at its decorator's line) or handed to it by a call, `mcp.tool(...)(fn)` (at the call's)."""
    tree, out, said = ast.parse(path.read_text()), list[Told](), set[str]()
    consts = {t.id: n for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    defs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

    def add(calls: list[ast.Call], fn: ast.FunctionDef | ast.AsyncFunctionDef, line: int) -> None:
        named = [str(k.value.value) for c in calls for k in c.keywords if k.arg == "name" and isinstance(k.value, ast.Constant)]
        const = [k.value.id for c in calls for k in c.keywords if k.arg == "description" and isinstance(k.value, ast.Name) and k.value.id in consts]
        if const and const[0] not in said:          # one text a tool, however many times its constant is registered
            said.add(const[0])
            out.append(Told("server", named[0] if named else fn.name, _said(consts[const[0]].value), (path, consts[const[0]].lineno)))
        elif not const and (doc := ast.get_docstring(fn)) is not None:
            out.append(Told("server", named[0] if named else fn.name, doc, (path, line)))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(map(_is_tool, node.decorator_list)):
            add([d for d in node.decorator_list if _is_tool(d) and isinstance(d, ast.Call)], node, min(d.lineno for d in node.decorator_list))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Call) and _is_tool(node.func) and len(node.args) == 1
              and isinstance(node.args[0], ast.Name)):            # mcp.tool(...)(fn): fn the nearest def of that name above the call
            fns = [d for d in defs if d.name == node.args[0].id and d.lineno < node.lineno]
            if fns:
                add([node.func], max(fns, key=lambda d: d.lineno), node.lineno)
    return sorted(out, key=lambda t: t.where[1])


ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def _escape(src: str, i: int) -> tuple[str, int]:
    c = src[i + 1]
    if c == "u" and src[i + 2] == "{":
        j = src.index("}", i)
        return chr(int(src[i + 3:j], 16)), j + 1
    if c in "ux":
        n = 4 if c == "u" else 2
        return chr(int(src[i + 2:i + 2 + n], 16)), i + 2 + n
    return ("" if c == "\n" else ESCAPES.get(c, c)), i + 2


def _string(src: str, i: int) -> tuple[str, int]:
    out, quote, i = [], src[i], i + 1
    while src[i] != quote:
        s, i = _escape(src, i) if src[i] == "\\" else (src[i], i + 1)
        out.append(s)
    return "".join(out), i + 1


def _template(src: str, i: int) -> tuple[str, int]:
    out, i = [], i + 1
    while src[i] != "`":
        if src[i] == "\\":
            s, i = _escape(src, i)
        elif src.startswith("${", i):
            s, i = VALUE, _close(src, i + 2)
        else:
            s, i = src[i], i + 1
        out.append(s)
    return "".join(out), i + 1


def _close(src: str, i: int) -> int:
    """Where a template's ${ ... } ends, past the } that closes it."""
    depth = 0
    while True:
        c = src[i]
        if c in "\"'`":
            i = (_template if c == "`" else _string)(src, i)[1]
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            if not depth:
                return i + 1
            depth -= 1
        i += 1


def _operand(src: str, i: int) -> int:
    """Where an operand that is no literal (a name, a call) ends: a + , ; or a bracket it did not open."""
    depth = 0
    while i < len(src):
        c = src[i]
        if c in "\"'`":
            i = (_template if c == "`" else _string)(src, i)[1]
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if not depth:
                return i
            depth -= 1
        elif c in "+,;" and not depth:
            return i
        i += 1
    return i


def _skip(src: str, i: int) -> int:
    while True:
        while i < len(src) and src[i].isspace():
            i += 1
        if src.startswith("//", i):
            i = src.find("\n", i) % (len(src) + 1)
        elif src.startswith("/*", i):
            i = src.index("*/", i) + 2
        else:
            return i


def _joined(src: str, i: int) -> tuple[str, int]:
    """The words of a description's value at i: its literals joined, each template's ${...} and each other operand one VALUE.
    Returns them and where the value starts."""
    parts, start = [], _skip(src, i)
    i = start
    while True:
        if src[i] in "\"'`":
            s, i = (_template if src[i] == "`" else _string)(src, i)
        else:
            s, i = VALUE, _operand(src, i)
        parts.append(s)
        i = _skip(src, i)
        if i >= len(src) or src[i] != "+":
            return "".join(parts), start
        i = _skip(src, i + 1)


def _open(src: str, pos: int) -> int:
    """The { before pos that pos sits inside of, -1 at the top."""
    depth = 0
    for i in range(pos - 1, -1, -1):
        if src[i] == "}":
            depth += 1
        elif src[i] == "{":
            if not depth:
                return i
            depth -= 1
    return -1


def _key(src: str, brace: int) -> str:
    m = re.search(r"([\w$]+)\s*:\s*$", src[max(0, brace - 200):brace]) if brace >= 0 else None
    return m[1] if m else ""


def web_texts(path: Path = WEB) -> list[Told]:
    src, out = path.read_text(), []
    for m in re.finditer(r"\bdescription\s*:", src):
        if "//" in src[src.rfind("\n", 0, m.start()) + 1:m.start()]:
            continue  # a comment's words
        text, start = _joined(src, m.end())
        tool = re.findall(r"\bname\s*:\s*\"([^\"]+)\"", src[:m.start()])
        own = _open(src, m.start())
        param = _key(src, own) if _key(src, _open(src, own)) == "properties" else ""
        key = ".".join(k for k in (tool[-1] if tool else "", param) if k)
        out.append(Told("web", key, text, (path, src.count("\n", 0, start) + 1)))
    return out


def mechanics_text(path: Path = MECHANICS) -> list[Told]:
    return [Told("mechanics", path.name, path.read_text(), (path, 1))]


def ability_texts(path: Path = ABILITIES) -> list[Told]:
    src = path.read_text()
    out: list[Told] = []
    name, in_how = "", False
    for n, line in enumerate(src.splitlines(), 1):
        if m := re.match(r"\[abilities\.([^\]]+)\]\s*$", line):
            name, in_how = m[1], False
        elif line.startswith("["):
            name, in_how = "", False
        elif not name:
            continue
        elif in_how:
            item = line.strip()
            if item.startswith("]"):
                in_how = False
            elif item.startswith(("\"", "'")):
                out += [Told("abilities", f"{name}.how", s, (path, n)) for s in tomllib.loads(f"v = [\n{item}\n]")["v"]]
        elif f := re.match(r"(what|how|needs|free_path|why_not)\s*=\s*(.*)$", line):
            if f[1] == "how" and f[2].split("#")[0].strip() == "[":
                in_how = True
                continue
            value = tomllib.loads(f"v = {f[2]}")["v"]
            out += [Told("abilities", f"{name}.{f[1]}", s, (path, n)) for s in (value if isinstance(value, list) else [value])]
    want = [(f"{a}.{k}", s) for a, e in tomllib.loads(src).get("abilities", {}).items() for k in FIELDS if k in e
            for s in (e[k] if isinstance(e[k], list) else [e[k]])]
    assert sorted((t.key, t.text) for t in out) == sorted(want), f"{path}: the line reader and tomllib read different texts"
    return out


def told() -> list[Told]:
    """Every text the code tells a room."""
    return server_texts() + web_texts() + mechanics_text() + ability_texts()


# ---- the six shapes -------------------------------------------------------------------------------------------------------------------

SHAPES = {
    # "since that repository is private", "which is private", "none for a private repository": it had gone public.
    "visibility": re.compile(r"\b(?:is|are|was|were|stays|being|went|goes|made)\s+(?:(?:still|now)\s+)?(?:private|public)\b"
                             r"|\b(?:a|the|this|that)\s+(?:private|public)\s+repo(?:sitory)?\b", re.I),
    # "it is currently off": a setting said as it stood the day it was written.
    "now-words": re.compile(r"\b(?:currently|at\s+present|presently|as\s+of\s+(?:now|today|this\s+writing)|for\s+now|at\s+the\s+moment"
                            r"|right\s+now|so\s+far|these\s+days|nowadays|recently)\b", re.I),
    # "no room has it yet", "until the tool lands", "until the page is live", "(built, deploying next)": a build said as pending.
    "coming": re.compile(r"\bwill\s+be\b|\bsoon\b|\b(?:deploying|shipping|landing|coming|arriving)\s+(?:next|soon|shortly)\b"
                         r"|\bnot\s+yet\s+(?:built|live|merged|deployed|installed|on|shipped|done|there|supported)\b"
                         r"|\bnot\s+(?:built|live|merged|deployed|installed|on|shipped|done|there|supported)\s+yet\b"
                         r"|\bno\s+[\w'’-]+(?:\s+[\w'’-]+)?\s+(?:has|have|holds)\s+(?:it|one|them|any)\s+yet\b"
                         r"|\buntil\b.{0,80}?\b(?:lands|is\s+live|goes\s+live|ships|is\s+merged|is\s+built)\b", re.I),
    # "the install's one browser", "the only account with room this week": one of a thing an install can have more of.
    "only-one": re.compile(r"\bthe\s+only\b|\bthe\s+(?:install|box|machine|daemon|server|owner)['’]s\s+one\b|\bone\s+and\s+only\b", re.I),
    # "on account three": an account an install no longer had.
    "named-account": re.compile(r"\baccount\s+(?:one|two|three|four|five|six|\d+)\b", re.I),
    # "About 10 cents a run at medium": a vendor's price as a word beside the table the plug-in books a run's price from.
    "amount": re.compile(r"(?:\bUS)?\$\s?\d+(?:,\d{3})*(?:\.\d+)?|\b\d+(?:,\d{3})*(?:\.\d+)?\s?(?:cents?|dollars?)\b", re.I),
}
DATED = ("visibility", "now-words", "coming", "only-one")  # the shapes a day in the same sentence passes
DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*(?:[-*+]|#+|\d+\.)\s)")

# An amount a text may say: the words as they stand in the text, and the constant the code charges by with how it is said in
# words. The words pass only while the constant still says them; any amount not here is a finding.
AMOUNTS = {"US$1": ("yerk_ai.transcribe", "GATE_USD", lambda v: f"US${v:g}")}

EXCUSE = re.compile(r"^\s*(?:#|//)\s*flips-ok\(([^)]*)\)\s*:\s*(.*?)\s*$")
ADVICE = ("A text a room is told says what a thing does; a state of the world that can flip is no word of it. For each line above: "
          "move the state into a value the code reads when the text is used; or give the sentence its day, an ISO day (YYYY-MM-DD) in "
          "the same sentence (visibility, now-words, coming and only-one only); or, when the sentence describes what the code does and "
          "states nothing about the world, excuse it on the line directly above the text (a server tool's: above its decorator, its call or its constant) with "
          "`# flips-ok(<shape>): <reason>`, `// flips-ok(<shape>): <reason>` in the plug-in, the reason five words or more. For an "
          "amount: read it from the constant or table the code charges by, and name the constant in this test's AMOUNTS.")


def sentences(text: str) -> list[str]:
    return [" ".join(s.split()) for s in SENTENCE.split(text) if s.strip()]


def hits(text: str, field: str = "") -> list[tuple[str, str]]:
    """Each (shape, words) that fires in the text and that no day in its sentence passes; `coming` skips a `why_not`, whose whole
    job is to say what is not built and why."""
    out = []
    for s in sentences(text):
        dated = bool(DAY.search(s))
        for shape, rx in SHAPES.items():
            if not (shape == "coming" and field == "why_not") and not (dated and shape in DATED):
                out += [(shape, m[0]) for m in rx.finditer(s)]
    return out


def untied(words: str) -> str:
    """Why an amount fails, empty when AMOUNTS ties it to a constant that still says it."""
    if words not in AMOUNTS:
        return "no constant in this test's AMOUNTS says it"
    module, name, say = AMOUNTS[words]
    now = say(getattr(importlib.import_module(module), name))
    return "" if now == words else f"{module}.{name} now says {now}"


def _at(path: Path, line: int) -> str:
    return f"{path.relative_to(REPO) if path.is_relative_to(REPO) else path}:{line}"


def findings(texts: list[Told]) -> list[str]:
    """One line a finding: the file and line, the key, the shape and the words that fired."""
    read: dict[Path, list[str]] = {}

    def lines(path: Path) -> list[str]:
        return read.setdefault(path, path.read_text().splitlines())

    out: list[str] = []
    used: set[tuple[Path, int]] = set()
    for t in texts:
        path, n = t.where
        fired = hits(t.text, t.key.rsplit(".", 1)[-1] if t.source == "abilities" else "")
        above = lines(path)[n - 2] if t.source != "mechanics" and n >= 2 else ""
        if excuse := EXCUSE.match(above):
            used.add((path, n - 1))
            shape, reason = excuse[1].strip(), excuse[2]
            if shape not in SHAPES:
                out.append(f"{_at(path, n - 1)} {t.key}: an excuse names no shape this test knows: {shape!r}")
            elif shape == "amount":
                out.append(f"{_at(path, n - 1)} {t.key}: an amount takes no excuse: tie it to its constant in AMOUNTS")
            elif len(reason.split()) < 5:
                out.append(f"{_at(path, n - 1)} {t.key}: an excuse's reason is under five words: {reason!r}")
            elif shape not in (s for s, _ in fired):
                out.append(f"{_at(path, n - 1)} {t.key}: an excuse that excuses nothing: {shape} does not fire in the text under it")
            else:
                fired = [(s, w) for s, w in fired if s != shape]
        for shape, words in fired:
            why = untied(words) if shape == "amount" else "-"
            if why:
                out.append(f'{_at(path, n)} {t.key}: {shape} "{words}"' + (f" ({why})" if shape == "amount" else ""))
    for path in sorted({t.where[0] for t in texts if t.source != "mechanics"}):
        out += [f"{_at(path, n)}: a flips-ok line with no text a room is told on the line under it"
                for n, line in enumerate(lines(path), 1) if "flips-ok" in line and (path, n) not in used]
    return out


def report(found: list[str]) -> str:
    return "\n".join([*found, "", ADVICE])


# ---- the repository's own texts -------------------------------------------------------------------------------------------------------

def test_every_text_a_room_is_told_holds_no_fact_that_can_flip():
    found = findings(told())
    assert not found, report(found)


def test_every_amount_in_amounts_is_its_constant_in_words():
    assert {w: untied(w) for w in AMOUNTS} == {w: "" for w in AMOUNTS}
    assert transcribe.GATE_USD == 1.0 and "US$1" in AMOUNTS


# ---- D1: the collector ----------------------------------------------------------------------------------------------------------------

def test_the_collector_reads_every_text_a_room_is_told():
    texts = told()
    by = Counter(t.source for t in texts)
    assert by["server"] >= 25 and by["web"] >= 21 and by["mechanics"] == 1, by
    whats = [a for a, e in tomllib.loads(ABILITIES.read_text())["abilities"].items() if "what" in e]
    assert whats and sorted(t.key for t in texts if t.key.endswith(".what")) == sorted(f"{a}.what" for a in whats)
    keys = {t.key for t in texts}
    assert {"settings", "transcribe", "web_fetch", "web_research", "web_research.effort", "web_image.max_bytes"} <= keys
    tools = set(re.findall(r"\bname\s*:\s*\"([^\"]+)\"", WEB.read_text()))
    assert {t.key.split(".")[0] for t in texts if t.source == "web"} <= tools


def test_a_parameters_description_is_read_as_well_as_its_tools(tmp_path):
    web = tmp_path / "tools.mjs"
    web.write_text('export const TOOLS = [\n'
                   '  {\n'
                   '    name: "demo",\n'
                   '    description:\n'
                   '      "Reads one page, " + RUNG + " first.",\n'
                   '    inputSchema: {\n'
                   '      type: "object",\n'
                   '      properties: {\n'
                   '        url: { type: "string", description: "A public http or https URL." },\n'
                   '        tags: { type: "array", items: { type: "string" }, description: `At most ${CAP} tags.` },\n'
                   '        level: {\n'
                   '          type: "string",\n'
                   '          description: "low or high.",\n'
                   '        },\n'
                   '      },\n'
                   '    },\n'
                   '  },\n'
                   '];\n')
    assert web_texts(web) == [Told("web", "demo", "Reads one page, VALUE first.", (web, 5)),
                              Told("web", "demo.url", "A public http or https URL.", (web, 9)),
                              Told("web", "demo.tags", "At most VALUE tags.", (web, 10)),
                              Told("web", "demo.level", "low or high.", (web, 13))]


def test_every_string_of_a_how_list_is_read(tmp_path):
    manifest = tmp_path / "abilities.toml"
    manifest.write_text('[abilities.demo]\n'
                        'state = "built"\n'
                        'what = "Reads a page."\n'
                        'how = [\n'
                        '  "First it fetches.",\n'
                        '  "Then it reads.",\n'
                        '  "Last it answers.",\n'
                        ']\n'
                        'price = "not a field a room is told"\n')
    assert [(t.key, t.text, t.where[1]) for t in ability_texts(manifest)] == [
        ("demo.what", "Reads a page.", 3), ("demo.how", "First it fetches.", 5), ("demo.how", "Then it reads.", 6),
        ("demo.how", "Last it answers.", 7)]
    assert len([t for t in told() if t.key.endswith(".how")]) == sum(
        len(e.get("how", [])) for e in tomllib.loads(ABILITIES.read_text())["abilities"].values())


def test_a_server_tools_text_is_its_docstring_where_its_decorator_is(tmp_path):
    server = tmp_path / "mcp_server.py"
    server.write_text('def build(mcp):\n'
                      '    @mcp.tool()\n'
                      '    async def pins() -> str:\n'
                      '        """Says what the pins hold."""\n'
                      '\n'
                      '    async def helper() -> str:\n'
                      '        """Not a tool."""\n')
    assert server_texts(server) == [Told("server", "pins", "Says what the pins hold.", (server, 2))]


def test_a_function_under_another_decorator_is_no_tool_and_a_tool_is_named_by_its_decorator(tmp_path):
    """Only what the server registers as a tool is told to a room: a route's handler or a helper has a docstring too."""
    server = tmp_path / "mcp_server.py"
    server.write_text('def build(mcp, app):\n'
                      '    @app.route("/hook")\n'
                      '    async def hook() -> str:\n'
                      '        """Not told to a room."""\n'
                      '\n'
                      '    @staticmethod\n'
                      '    def helper() -> str:\n'
                      '        """Nor this."""\n'
                      '\n'
                      '    @mcp.tool(name="pins")\n'
                      '    async def tool_pins() -> str:\n'
                      '        """Says what the pins hold."""\n')
    assert server_texts(server) == [Told("server", "pins", "Says what the pins hold.", (server, 10))]


def test_a_comment_that_says_description_is_no_text(tmp_path):
    """A description commented out is told to nobody, whatever it says."""
    web = tmp_path / "tools.mjs"
    web.write_text('const TOOLS = [{\n'
                   '  name: "demo",\n'
                   '  // description: "Currently a draft, until the tool lands.",\n'
                   '  description: "Reads a page.",\n'
                   '}];\n')
    assert web_texts(web) == [Told("web", "demo", "Reads a page.", (web, 4))]


def test_the_collector_reads_the_tools_registered_by_a_call_and_by_a_constant():
    """`remember` and `seen` are handed to the decorator by a call; `recall` and `read_memory` take a module constant, each
    registered twice (a room's server and a worker's): four texts, each once, at the call's line or the constant's."""
    lines, by = SERVER.read_text().splitlines(), {}
    for t in server_texts():
        by.setdefault(t.key, []).append(t)
    assert all(len(by[k]) == 1 for k in ("remember", "seen", "recall", "read_memory")), by.keys()
    assert lines[by["remember"][0].where[1] - 1].startswith("    mcp.tool(description=inspect.cleandoc(remember.__doc__")
    assert lines[by["seen"][0].where[1] - 1].startswith("    mcp.tool(description=inspect.cleandoc(seen.__doc__")
    assert by["remember"][0].text.startswith("File in memory now, before you write the answer") and "`older`" in by["remember"][0].text
    assert lines[by["recall"][0].where[1] - 1].startswith("RECALL = (") and lines[by["read_memory"][0].where[1] - 1].startswith("READ_MEMORY = (")
    assert by["recall"][0].text == mcp_server.RECALL
    assert by["read_memory"][0].text.startswith(f"Exact lines of a memory file, `lines` of them (default {VALUE}; ask more")


def test_a_tool_handed_to_the_decorator_by_a_call_is_read_at_the_calls_line(tmp_path):
    server = tmp_path / "mcp_server.py"
    server.write_text('BOARD = ("Reads the board, "\n'
                      '         f"{MOST} pins at most.")\n'
                      'def build(mcp):\n'
                      '    async def pins() -> str:\n'
                      '        """Says what the pins hold."""\n'
                      '    mcp.tool(description=inspect.cleandoc(pins.__doc__ or ""))(pins)\n'
                      '\n'
                      '    @mcp.tool(description=BOARD)\n'
                      '    async def board() -> str:\n'
                      '        """Not what the room is told: the description is."""\n'
                      '\n'
                      'def worker(mcp):\n'
                      '    async def board() -> str:\n'
                      '        return ""\n'
                      '    mcp.tool(description=BOARD)(board)\n'
                      '    helper(pins)\n')
    assert server_texts(server) == [Told("server", "board", f"Reads the board, {VALUE} pins at most.", (server, 1)),
                                    Told("server", "pins", "Says what the pins hold.", (server, 6))]


def test_an_excuse_above_a_calls_line_or_a_constants_passes_a_text_that_fires(tmp_path):
    server = tmp_path / "mcp_server.py"
    told = ('def build(mcp):\n'
            '    async def pins() -> str:\n'
            '        """It is currently off."""\n'
            '{excuse}'
            '    mcp.tool(description=inspect.cleandoc(pins.__doc__ or ""))(pins)\n')
    server.write_text(told.format(excuse=""))
    assert [f.split(" ", 1)[1] for f in findings(server_texts(server))] == ['pins: now-words "currently"']
    server.write_text(told.format(excuse="    # flips-ok(now-words): the line says what the code does there\n"))
    assert findings(server_texts(server)) == []
    server.write_text('# flips-ok(coming): the sentence says what the code does\n'
                      'BOARD = "It will be read."\n'
                      'def build(mcp):\n'
                      '    async def board() -> str:\n'
                      '        return ""\n'
                      '    mcp.tool(description=BOARD)(board)\n')
    assert findings(server_texts(server)) == []
    server.write_text(server.read_text().split("\n", 1)[1])
    assert [f.split(" ", 1)[1] for f in findings(server_texts(server))] == ['board: coming "will be"']


def test_a_flip_planted_in_remembers_docstring_is_found(tmp_path):
    copy = tmp_path / "mcp_server.py"
    src = SERVER.read_text()
    assert src.count("`replaces`: for a correction") == 1 and not findings(server_texts(SERVER))
    copy.write_text(src.replace("`replaces`: for a correction", "The repository is private. `replaces`: for a correction"))
    assert [f.split(" ", 1)[1] for f in findings(server_texts(copy))] == ['remember: visibility "is private"']


# ---- D2: the shapes, from sentences written out by hand -------------------------------------------------------------------------------

@pytest.mark.parametrize(("sentence", "shape"), [
    ("Its source on GitHub, which is private.", "visibility"),
    ("There is none for a private repository.", "visibility"),
    ("It reads the code, since that repository is private.", "visibility"),
    ("The repository went public.", "visibility"),
    ("Put this room on Opus on account three.", "named-account"),
    ("It runs on account 2.", "named-account"),
    ("A room asks for it, but no room has it yet.", "coming"),
    ("It refuses until the tool lands.", "coming"),
    ("It waits until the page is live.", "coming"),
    ("The cap line (built, deploying next).", "coming"),
    ("The tool is not yet live.", "coming"),
    ("A fix will be in the next release.", "coming"),
    ("It drives the install's one browser.", "only-one"),
    ("It moves to the only account with room this week.", "only-one"),
    ("The probe is currently off.", "now-words"),
    ("Nothing has failed so far.", "now-words"),
    ("About 10 cents a run at medium.", "amount"),
    ("A run costs US$0.50 at high.", "amount"),
    ("It costs $3 a month.", "amount"),
    ("At most 2 dollars a day.", "amount"),
])
def test_a_stale_sentence_fires_its_shape(sentence, shape):
    assert shape in [s for s, _ in hits(sentence)], hits(sentence)


@pytest.mark.parametrize("sentence", [
    "A public http or https URL.",
    "The picture's own public http or https URL.",
    "Says there is no copy yet rather than guess.",
    "It reads a store not yet converted.",
    "It opens only when nothing opened yet.",
    "It sweeps what nothing uses any more.",
    "It waits on a sign-in in progress.",
    "Two tools on Yerk's own MCP server.",
    "`said` is the owner's own words in this turn asking it.",
    "With none it says what the room runs now.",
    "`account` an account's name (tried first, the others behind it).",
    "Keeps a picture up to 15 MB for 7 days.",
    "Most bytes to keep (default and most VALUE, 15 MB).",
    "It lists the answers kept in the last VALUE days, else US$VALUE.",
    "It is privately held in the presentation folder.",
])
def test_a_right_sentence_fires_no_shape(sentence):
    assert hits(sentence) == []


@pytest.mark.parametrize("field", ["what", "how", "needs", "free_path", ""])
def test_coming_skips_why_not_and_only_why_not(field):
    sentence = "It waits until the tool lands, and no room has it yet."
    assert [s for s, _ in hits(sentence, field)] == ["coming", "coming"]
    assert hits(sentence, "why_not") == []
    assert [s for s, _ in hits("It runs on account two until the tool lands.", "why_not")] == ["named-account"]


def test_the_why_not_skip_is_the_manifests_field_and_no_other_text(tmp_path):
    """A tool, or a tool's parameter, that happens to be named why_not is not the manifest's field: its sentence is read as any other."""
    web = tmp_path / "tools.mjs"
    web.write_text('const TOOLS = [{\n'
                   '  name: "demo",\n'
                   '  description: "Reads a page.",\n'
                   '  inputSchema: { properties: {\n'
                   '    why_not: { type: "string", description: "It refuses until the tool lands." },\n'
                   '  } },\n'
                   '}];\n')
    assert [f.split(" ", 1)[1] for f in findings(web_texts(web))] == ['demo.why_not: coming "until the tool lands"']
    server = tmp_path / "mcp_server.py"
    server.write_text('def build(mcp):\n    @mcp.tool()\n    async def why_not() -> str:\n        """It refuses until the tool lands."""\n')
    assert [f.split(" ", 1)[1] for f in findings(server_texts(server))] == ['why_not: coming "until the tool lands"']


# ---- D3: a sentence that says its day ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sentence", [
    "The repository is private (read 2026-03-14).",
    "The probe is currently off, as of 2026-03-14.",
    "It refuses until the tool lands, said on 2026-03-14.",
    "It drives the install's one browser (2026-03-14).",
])
def test_a_dated_sentence_passes_the_four_shapes_that_take_a_day(sentence):
    assert hits(sentence) == []


def test_a_day_in_another_sentence_excuses_nothing():
    assert [s for s, _ in hits("The repository is private. Read on 2026-03-14.")] == ["visibility"]
    assert [s for s, _ in hits("Read on 2026-03-14.\n\nIt refuses until the tool lands.")] == ["coming"]


def test_a_day_excuses_no_amount_and_no_named_account():
    assert hits("On account three since 2026-03-14.") == [("named-account", "account three")]
    assert hits("About 10 cents a run, read 2026-03-14.") == [("amount", "10 cents")]


def test_a_number_that_is_no_day_passes_nothing():
    """A year alone, a size or a count is four digits and no day: only a whole ISO day tells a reader how old a sentence is."""
    assert [s for s, _ in hits("The repository is private since 2026.")] == ["visibility"]
    assert [s for s, _ in hits("A picture is shown at most 2000 px wide, and the probe is currently off.")] == ["now-words"]


def test_a_day_in_one_line_of_a_list_passes_no_other_line():
    """mechanics.md is one bullet a line and the lines end with no full stop: each line of a list and each heading is its own sentence."""
    assert [s for s, _ in hits("- Read on 2026-03-14\n- It refuses until the tool lands")] == ["coming"]
    assert [s for s, _ in hits("Read on 2026-03-14\n## The repository is private")] == ["visibility"]


# ---- D4: an amount is one the code holds -----------------------------------------------------------------------------------------------

def _one(tmp_path, text: str) -> list[str]:
    manifest = tmp_path / "abilities.toml"
    manifest.write_text(f'[abilities.demo]\nstate = "built"\nwhat = "{text}"\n')
    return findings(ability_texts(manifest))


def test_us1_passes_while_the_gate_says_it_and_fails_when_the_gate_moves(tmp_path, monkeypatch):
    assert _one(tmp_path, "A recording past US$1 waits for the owner's yes.") == []
    monkeypatch.setattr(transcribe, "GATE_USD", 2.0)
    assert _one(tmp_path, "A recording past US$1 waits for the owner's yes.") == [
        f'{tmp_path / "abilities.toml"}:3 demo.what: amount "US$1" (yerk_ai.transcribe.GATE_USD now says US$2)']


@pytest.mark.parametrize(("text", "words"), [("A recording past US$5 waits.", "US$5"), ("About 10 cents a run at medium.", "10 cents"),
                                             ("A note past $1 waits.", "$1"), ("It books US$1.50 a run.", "US$1.50")])
def test_an_amount_no_constant_says_fails(tmp_path, text, words):
    assert _one(tmp_path, text) == [f'{tmp_path / "abilities.toml"}:3 demo.what: amount "{words}" (no constant in this test\'s AMOUNTS says it)']


def test_a_templates_value_holds_no_amount(tmp_path):
    web = tmp_path / "tools.mjs"
    web.write_text('const TOOLS = [{ name: "demo", description: `About ${usd(PRICE.medium)} a run, else US$${DAILY_USD}.` }];\n')
    texts = web_texts(web)
    assert [t.text for t in texts] == ["About VALUE a run, else US$VALUE."] and findings(texts) == []


# ---- D5: the excuse --------------------------------------------------------------------------------------------------------------------

PINS = "Until the fix lands, the check keeps its pin's words."
REASON = "it says what the check does meanwhile"


def _excused(tmp_path, comment: str, text: str = PINS, blank: bool = False) -> list[str]:
    manifest = tmp_path / "abilities.toml"
    manifest.write_text(f'[abilities.demo]\nstate = "built"\n{comment}\n' + ("\n" if blank else "") + f'what = "{text}"\n')
    return findings(ability_texts(manifest))


def test_an_excuse_above_a_text_that_fires_passes_it(tmp_path):
    assert _excused(tmp_path, f"# flips-ok(coming): {REASON}") == []


def test_an_excuse_for_another_shape_does_not(tmp_path):
    found = _excused(tmp_path, f"# flips-ok(now-words): {REASON}")
    assert [f.split(": ", 1)[1] for f in found] == ["an excuse that excuses nothing: now-words does not fire in the text under it",
                                                    'coming "Until the fix lands"']
    found = _excused(tmp_path, f"# flips-ok(coming): {REASON}", text="Until the fix lands, it runs on account two.")
    assert [f.split(": ", 1)[1] for f in found] == ['named-account "account two"']


def test_an_excuse_above_a_text_that_fires_nothing_fails(tmp_path):
    found = _excused(tmp_path, f"# flips-ok(coming): {REASON}", text="The check keeps its pin's words.")
    assert [f.split(": ", 1)[1] for f in found] == ["an excuse that excuses nothing: coming does not fire in the text under it"]


def test_an_excuse_with_a_shape_this_test_does_not_know_fails(tmp_path):
    found = _excused(tmp_path, f"# flips-ok(pending): {REASON}")
    assert [f.split(": ", 1)[1] for f in found] == ["an excuse names no shape this test knows: 'pending'", 'coming "Until the fix lands"']


def test_a_reason_of_four_words_fails_and_five_pass(tmp_path):
    found = _excused(tmp_path, "# flips-ok(coming): it says the check")
    assert [f.split(": ", 1)[1] for f in found] == ["an excuse's reason is under five words: 'it says the check'",
                                                    'coming "Until the fix lands"']
    assert _excused(tmp_path, "# flips-ok(coming): it says what the check") == []


def test_an_excuse_two_lines_above_is_no_excuse(tmp_path):
    found = _excused(tmp_path, f"# flips-ok(coming): {REASON}", blank=True)
    assert [f.split(" ", 1)[1] for f in found] == ['demo.what: coming "Until the fix lands"',
                                                   "a flips-ok line with no text a room is told on the line under it"]


def test_an_amount_takes_no_excuse(tmp_path):
    found = _excused(tmp_path, f"# flips-ok(amount): {REASON}", text="About 10 cents a run at medium.")
    assert [f.split(": ", 1)[1] for f in found] == ["an amount takes no excuse: tie it to its constant in AMOUNTS",
                                                    'amount "10 cents" (no constant in this test\'s AMOUNTS says it)']


def test_a_server_tool_is_excused_above_its_decorator_and_the_plug_in_by_its_own_comment(tmp_path):
    server = tmp_path / "mcp_server.py"
    server.write_text(f'def build(mcp):\n    # flips-ok(coming): {REASON}\n    @mcp.tool()\n    async def pins() -> str:\n        """{PINS}"""\n')
    assert findings(server_texts(server)) == []
    web = tmp_path / "tools.mjs"
    web.write_text(f'const TOOLS = [{{\n  name: "pins",\n  description:\n    // flips-ok(coming): {REASON}\n    "{PINS}",\n}}];\n')
    assert findings(web_texts(web)) == []
    web.write_text(f'const TOOLS = [{{\n  name: "pins",\n  // flips-ok(coming): {REASON}\n  description:\n    "{PINS}",\n}}];\n')
    assert [f.split(" ", 1)[1] for f in findings(web_texts(web))] == ['pins: coming "Until the fix lands"',
                                                                      "a flips-ok line with no text a room is told on the line under it"]


def test_mechanics_takes_no_excuse(tmp_path):
    mechanics = tmp_path / "mechanics.md"
    mechanics.write_text(f"# flips-ok(coming): {REASON}\n- {PINS}\n")
    assert [f.split(" ", 1)[1] for f in findings(mechanics_text(mechanics))] == ['mechanics.md: coming "Until the fix lands"']


# ---- D6: the failure message -----------------------------------------------------------------------------------------------------------

def test_the_message_names_file_line_key_shape_and_words_then_what_to_do(tmp_path):
    manifest = tmp_path / "abilities.toml"
    manifest.write_text('[abilities.demo]\nstate = "built"\nhow = [\n  "Reads a page.",\n  "It runs on account three.",\n]\n')
    found = findings(ability_texts(manifest))
    assert found == [f'{manifest}:5 demo.how: named-account "account three"']
    message = report(found)
    assert message.startswith(f'{manifest}:5 demo.how: named-account "account three"\n\nA text a room is told says what a thing does')
    ways = [message.index(w) for w in ("move the state into a value the code reads", "give the sentence its day", "excuse it on the line")]
    assert ways == sorted(ways) and message.count("flips-ok(<shape>)") == 2 and "AMOUNTS" in message
