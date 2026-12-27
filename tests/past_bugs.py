"""The checks Yerk AI's own past bugs left behind, each by the shape of the code and never by a file's or a function's name: test_past_bugs.py runs
them over yerk_ai/ and plugins/. A check takes (path, source, tree) and gives [(line, what to write instead), ...]. It is here because the same
mistake was mended more than once, each time where it was found; the words above each check say which mistake, and what it cost.

Read off the syntax alone, a module at a time: standard library only, nothing of the package imported or run."""
from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

Hits = list[tuple[int, str]]
Got = frozenset[tuple[str, int, bool]]         # each file a value was read from; the line of a read that answers a bad file with nothing, else 0;
Held = dict[str, Got]                          # and whether the value is a part of what was read, so that having any of it proves the read
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
ANY = {"Exception", "BaseException"}
LOOKED = Counter[str]()                        # a check -> how many places of its kind it looked at: with none left it holds nothing, and says so


def name(f: ast.AST) -> str:
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def names(t: ast.AST | None) -> set[str]:
    """Every name in an except clause; a bare one takes them all."""
    return {name(n) for n in ast.walk(t) if isinstance(n, (ast.Name, ast.Attribute))} if t is not None else set(ANY)


def within(body: Iterable[ast.AST]) -> Iterator[ast.AST]:
    """Every node of `body` that runs where it stands: a function made there runs later, so its own are left out."""
    left = list(body)
    while left:
        yield (n := left.pop())
        if not isinstance(n, (*FUNCS, ast.Lambda, ast.ClassDef)):
            left.extend(ast.iter_child_nodes(n))


# 1 and 2. A FILE READ AND WRITTEN BACK. A state file that could not be read was taken for an empty one, and what wrote it next lost the rest: the
# needs' store, the hold's record and the texting cursor, each mended where it was found. And a file rewritten where it stands is half of itself
# to whoever reads it meanwhile (a job fired then never started), and empty after a full disk.
UNREAD = "a {f} that cannot be read is an empty one here, and is then written back, so all it held is lost: read it with config.json_to_change"
IN_PLACE = "{f} is read, changed and written where it stands, so a reader meanwhile, or a full disk, gets half of it: write it with config.write_private"
WIDE = ANY | {"OSError", "ValueError", "JSONDecodeError", "TOMLDecodeError", "UnicodeDecodeError", "UnicodeError", "PermissionError"}
GONE = {"FileNotFoundError", "NotADirectoryError"}
ENDS = (ast.Return, ast.Raise, ast.Continue, ast.Break)
GROWS = ("append", "extend", "update", "insert", "add", "setdefault")
READS, WRITES = ("read_text", "read_bytes"), ("write_text", "write_bytes")
DOOR, ASIDE = "json_to_change", "set_aside"    # config's two: its reader for a file that is written back, which raises on one it cannot open, so a
NONE: Got = frozenset()                        # guard round it that answers nothing is as blind as one round a plain read; and what keeps a bad file


def nothing(v: ast.AST | None) -> bool:
    """None, "", 0, False, an empty table or list, or a call with nothing in it (dict(), kind())."""
    return (v is None or isinstance(v, ast.Constant) and not v.value or isinstance(v, (ast.List, ast.Tuple, ast.Set)) and not v.elts
            or isinstance(v, ast.Dict) and not v.keys or isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and not v.args and not v.keywords)


def called(n: ast.Call) -> tuple[ast.expr, list[ast.expr]]:
    """What a call runs and with what: asyncio.to_thread(f, x) runs f(x)."""
    return (n.args[0], n.args[1:]) if name(n.func) == "to_thread" and n.args else (n.func, n.args)


def whose(f: ast.expr) -> str:
    """The function a call names: `f`, `self.f` and `self.x.f` are this module's `f`; `docs.f` is docs.py's."""
    if not isinstance(f, ast.Attribute):
        return name(f)
    at: ast.expr = f.value
    while isinstance(at, ast.Attribute):
        at = at.value
    return f.attr if name(at) in ("self", "cls") else f"{name(f.value)}.{f.attr}" if isinstance(f.value, ast.Name) else ""


def read(n: ast.AST) -> ast.expr | None:
    """The path a call reads; None for anything else."""
    if not isinstance(n, ast.Call):
        return None
    if name(f := n.func) == DOOR and n.args:
        return n.args[0]
    if isinstance(f, ast.Attribute):
        return f.value if f.attr in READS or f.attr == "open" and not n.args else None
    return n.args[0] if name(f) == "open" and n.args and not (len(n.args) > 1 and set(ast.unparse(n.args[1])) & set("wax+")) else None


def written(n: ast.Call) -> tuple[ast.expr, ast.expr, bool] | None:
    """(the path a call writes, what, whether where the file stands); None for any other call."""
    f, args = called(n)
    if name(f) == "write_private" and len(args) > 1:
        return args[0], args[1], False
    return (f.value, args[0], True) if isinstance(f, ast.Attribute) and f.attr in WRITES and args else None


def blind(st: ast.stmt, f: ast.FunctionDef | ast.AsyncFunctionDef, errors: set[str] = WIDE) -> tuple[bool, bool]:
    """Does this guard answer a file that cannot be read (one of `errors`) as it answers no file, and does the function `f` go on after it?"""
    if isinstance(st, (ast.With, ast.AsyncWith)):
        quiet = any(isinstance(c := i.context_expr, ast.Call) and name(c.func) == "suppress" and names(c) & errors for i in st.items)
        return quiet, quiet
    if not isinstance(st, ast.Try) or not any(names(h.type) & errors for h in st.handlers):
        return False, False
    there = {ast.unparse(t) for n in within(st.body) if isinstance(n, ast.Assign) for t in n.targets}
    gone = [ast.unparse(h.body[-1]) for h in st.handlers if names(h.type) <= GONE] + [        # what no file is answered with, here or asked before
        ast.unparse(n.body[-1]) for n in within(f.body) if isinstance(n, ast.If) and n.lineno < st.lineno and isinstance(n.body[-1], ast.Return)
        and re.search(r"\b(is_file|exists)\(", ast.unparse(n.test))]
    ways = []
    for h in st.handlers:
        if not names(h.type) & errors or gone and ast.unparse(h.body[-1]) not in gone:
            continue
        if not isinstance(h.body[-1], ENDS):         # it goes on, unless a name says what happened: another one set, or a marker written out
            ways += [True] * all(nothing(x.value) or ast.unparse(t) in there and not isinstance(x.value, (ast.Constant, ast.Dict, ast.List))
                                 for x in h.body if isinstance(x, ast.Assign) for t in x.targets)
        elif isinstance(end := h.body[-1], ast.Return) and nothing(end.value):
            ways.append(False)
    return bool(ways), any(ways)


class Files:
    """One module's files read and written back: which names hold what was read from which file (named by the last part of its path: STORE in
    `state / STORE`), followed through each function in order, the module's own functions and `self`. `soft`: functions of other modules, as this
    one calls them, that read the path they are handed and answer a bad file with nothing."""

    def __init__(self, tree: ast.AST, soft: Iterable[str] = ()) -> None:
        self.funcs: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}         # by name: a method may share a function's
        for n in ast.walk(tree):
            if isinstance(n, FUNCS):
                self.funcs.setdefault(n.name, []).append(n)
        self.gives: dict[str, Got] = {}                                  # a function -> what its answer holds
        self.of_path: dict[str, tuple[int, bool]] = dict.fromkeys(soft, (0, True))       # one that reads a path it is handed -> which, blindly
        self.takes: dict[str, dict[int, str]] = {}                       # one that writes what it is handed -> which argument, to which file
        self.own: Held = {}                                              # self.x -> what it holds
        self.hits: dict[str, tuple[dict[int, str], dict[int, str]]] = {}         # a function -> its blind reads written back, its writes in place
        calls = {k: [n for f in v for n in ast.walk(f) if isinstance(n, ast.Call)] for k, v in self.funcs.items()}
        said = {k: {whose(called(n)[0]) for n in c} for k, c in calls.items()}
        does = {k for k, c in calls.items() if any(read(n) is not None or written(n) for n in c)}
        due = {k for k in self.funcs if k in does or said[k] & set(self.of_path)}
        for _ in range(8):                                               # until what each function answers, writes and keeps stands still
            was, own = {k: self.told(k) for k in due}, dict(self.own)
            for k in (k for k in self.funcs if k in due):                # each time anew, in the order they stand: nothing said too soon stays
                for told in (self.gives, self.of_path, self.takes):
                    told.pop(k, None)
                self.hits[k] = {}, {}
                for f in self.funcs[k]:
                    self.function(f)
            moved = {k for k, v in was.items() if v != self.told(k)}
            if not (due := {k for k in self.funcs if said[k] & moved} | (does if self.own != own else set())):
                break
        self.unread = {ln: f for bad, _ in self.hits.values() for ln, f in bad.items()}
        self.in_place = {ln: f for _, here in self.hits.values() for ln, f in here.items()}

    def told(self, k: str) -> tuple[object, ...]:
        return self.gives.get(k), self.of_path.get(k), str(self.takes.get(k))

    def file(self, e: ast.expr) -> str:
        """The last part of a path, which names the file; a parameter is `=` and its place, any other name is the function's own."""
        while isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr in ("expanduser", "resolve", "absolute"):
            e = e.func.value
        if isinstance(e, ast.NamedExpr):
            e = e.value
        if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Div):
            e = e.right
            return f"{self.fn.name}:{e.id}" if isinstance(e, ast.Name) and not e.id.isupper() else ast.unparse(e)
        if isinstance(e, ast.Call) and name(e.func) == "Path" and e.args:
            return self.file(e.args[-1])
        if isinstance(e, ast.Name) and not e.id.isupper():
            return self.paths.get(e.id) or (f"={self.params.index(e.id)}" if e.id in self.params else f"{self.fn.name}:{e.id}")
        return ast.unparse(e)

    def held(self, e: ast.AST | None, env: Held) -> Got:
        """Each file whose content stands behind the value of `e`."""
        if isinstance(e, ast.Name):
            return self.trusted(env.get(e.id, NONE))
        if e is None or isinstance(e, (ast.Constant, ast.Lambda)):
            return NONE
        if isinstance(e, ast.Attribute) and name(e.value) == "self":
            return frozenset((f, ln, False) for f, ln, _ in self.own.get(e.attr, NONE))
        if isinstance(e, ast.Call):
            if (p := read(e)) is not None:
                return frozenset({(self.file(p), 0, True)})
            f, args = called(e)
            if (of := whose(f)) in self.of_path and len(args) > (at := self.of_path[of])[0]:
                return self.trusted(frozenset({(self.file(args[at[0]]), e.lineno * at[1], True)}))
            mine = self.trusted(self.gives.get(of, NONE)) if of != self.fn.name else NONE
            on = self.held(f.value, env) if isinstance(f, ast.Attribute) else NONE
            return mine | on | self.held_by((*args, *(k.value for k in e.keywords)), env, isinstance(f, ast.Name) or not on)
        if isinstance(e, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            made = [e.key, e.value] if isinstance(e, ast.DictComp) else [e.elt]
            return self.held(e.generators[0].iter, env) | self.held_by([*made, *(g.iter for g in e.generators[1:])], env)    # its `if`s only choose
        if isinstance(e, (ast.Attribute, ast.Subscript, ast.NamedExpr, ast.Starred, ast.Await)):
            return self.held(e.value, env)
        return self.held_by(ast.iter_child_nodes(e), env, isinstance(e, (ast.BoolOp, ast.IfExp)))

    def held_by(self, parts: Iterable[ast.AST], env: Held, keep: bool = False) -> Got:
        got = NONE.union(*(self.held(x, env) for x in parts))
        return got if keep or not got else frozenset((f, ln, False) for f, ln, _ in got)

    def trusted(self, got: Got) -> Got:
        return frozenset((f, 0 if f in self.sure else ln, part) for f, ln, part in got) if self.sure and got else got

    def bind(self, t: ast.AST, got: Got, env: Held) -> None:
        if isinstance(t, ast.Name):
            env[t.id] = got
        elif isinstance(t, (ast.Tuple, ast.List)):
            for x in t.elts:
                self.bind(x, got, env)
        elif isinstance(t, ast.Starred):
            self.bind(t.value, got, env)
        elif isinstance(t, (ast.Subscript, ast.Attribute)) and got:      # d[k] = v: d holds what v does too
            b: ast.AST = t
            while isinstance(b, (ast.Subscript, ast.Attribute)) and not (isinstance(b, ast.Attribute) and name(b.value) == "self"):
                b = b.value
            if isinstance(b, ast.Name):
                env[b.id] = env.get(b.id, NONE) | got
            elif isinstance(b, ast.Attribute):
                self.own[b.attr] = self.own.get(b.attr, NONE) | got

    def look(self, st: ast.AST, env: Held) -> None:
        """A statement's own calls: what each writes, with what its argument holds."""
        calls = [n for n in within([st]) if isinstance(n, (ast.Call, ast.NamedExpr))]
        for w in calls:
            if isinstance(w, ast.NamedExpr):
                self.bind(w.target, self.held(w.value, env), env)
        for n in calls:                                                  # a plain read that failed has raised, here or in what reads for it
            f, args = called(n) if isinstance(n, ast.Call) else (n, [])
            at, bad = self.of_path.get(whose(f), (len(args), True))
            if (p := read(n) if bad else args[at] if at < len(args) else None) is not None:
                self.sure |= {self.file(p)}
        for n in calls:
            if not isinstance(n, ast.Call):
                continue
            if name(n.func) == ASIDE and n.args:                         # kept beside itself first: whatever is written there now loses nothing
                self.kept.add(self.file(n.args[0]))
            if (put := written(n)) is not None:
                self.write(n.lineno, to := self.file(put[0]), put[2], self.held(put[1], env))
                for i, p in enumerate(self.params if to not in self.kept else ()):
                    if any(isinstance(x, ast.Name) and p in self.made.get(x.id, (x.id,)) for x in ast.walk(put[1])):
                        self.takes.setdefault(self.fn.name, {})[i] = to
            f, args = called(n)
            for i, to in self.takes.get(whose(f), {}).items() if whose(f) != self.fn.name else ():
                if i < len(args):
                    at = self.file(args[int(to[1:])]) if to.startswith("=") and int(to[1:]) < len(args) else to
                    self.write(n.lineno, at, False, self.held(args[i], env))
            if isinstance(f, ast.Attribute) and f.attr in GROWS and args and (got := self.held_by(args, env)):
                self.bind(ast.Subscript(f.value, ast.Constant(0), ast.Store()), got, env)

    def write(self, line: int, to: str, here: bool, got: Got) -> None:
        back = [ln for f, ln, _ in got if f == to]
        LOOKED["unread_written_back"] += bool(back)
        LOOKED["rewritten_in_place"] += 1
        if to in self.kept:
            back = [0] * bool(back)
        shown = re.sub(r"^\w+:|^=\d+$", "", to).strip("'") or "file"
        bad, there = self.hits[self.fn.name]
        bad.update(dict.fromkeys(filter(None, [*back, 0 if to in self.kept else self.blank.get(to, 0)]), shown))
        if here and back:
            there[line] = shown

    def proves(self, test: ast.AST, truth: bool, env: Held) -> dict[str, int]:
        """The files a test's answer proves were read, something of each being there, each with its blind read's line."""
        if isinstance(test, ast.BoolOp):
            return {k: v for x in test.values for k, v in self.proves(x, truth, env).items()} if isinstance(test.op, ast.And) is truth else {}
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return self.proves(test.operand, not truth, env)
        if isinstance(test, ast.Compare):
            op, to = test.ops[0], test.comparators[0]
            if isinstance(op, (ast.In, ast.NotIn)):
                return self.proves(to, True, env) if isinstance(op, ast.In) is truth else {}
            if not isinstance(op, (ast.Eq, ast.Is, ast.NotEq, ast.IsNot)) or (isinstance(op, (ast.Eq, ast.Is)) is truth) is nothing(to):
                return {}
            test, truth = test.left, True
        return {f: ln for f, ln, part in self.held(test, env) if part} if truth else {}

    def way(self, body: list[ast.stmt], env: Held, sure: Iterable[str], blank: dict[str, int] | None = None) -> tuple[bool, Held, frozenset[str], dict[str, int]]:
        """`body` run on a copy of what is known, `sure` read and `blank` taken for no file at all there: whether it always leaves, and what is
        then known."""
        was = self.sure, self.blank
        self.sure, self.blank = was[0].union(sure), {**was[1], **{k: v for k, v in (blank or {}).items() if v}}
        mine = {k: self.trusted(v) for k, v in env.items()}
        self.block(body, mine)
        got, (self.sure, self.blank) = (self.sure, self.blank), was
        return bool(body) and isinstance(body[-1], ENDS), mine, *got

    def join(self, env: Held, *ways: Held) -> None:
        got = {k: NONE.union(*(w.get(k, NONE) for w in ways)) for k in set[str]().union(*ways)}
        env.clear()
        env.update(got)

    def block(self, body: Iterable[ast.stmt], env: Held) -> None:
        for st in body:
            self.statement(st, env)

    def statement(self, st: ast.stmt, env: Held) -> None:
        if isinstance(st, (*FUNCS, ast.ClassDef)):
            return
        if isinstance(st, ast.If):
            self.look(st.test, env)
            plain = st.test.operand if isinstance(st.test, ast.UnaryOp) else st.test          # `if x`, `if not x`: the other way holds no file
            there = {t: self.proves(st.test, t, env) for t in (True, False)}
            ways = [self.way(b, env, there[t], there[not t] if not isinstance(plain, (ast.Compare, ast.BoolOp, ast.Call)) else None)
                    for b, t in ((st.body, True), (st.orelse, False))]
            stay = [w[1:] for w in ways if not w[0]] or [(env, self.sure, self.blank)]
            self.join(env, *[e for e, _, _ in stay])
            self.sure = frozenset.intersection(*[s for _, s, _ in stay])
            self.blank = {k: v for _, _, b in stay for k, v in b.items()}
        elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
            on = st.test if isinstance(st, ast.While) else st.iter
            self.look(on, env)
            if not isinstance(st, ast.While):
                self.bind(st.target, self.held(on, env), env)
            for _ in range(2):                                           # twice where the first round leaves something new to the second
                was = dict(env)
                self.join(env, was, self.way(st.body, env, self.proves(on, True, env))[1])
                if env == was:
                    break
            self.block(st.orelse, env)
        elif isinstance(st, (ast.With, ast.AsyncWith)):
            for i in st.items:
                self.look(i.context_expr, env)
                if i.optional_vars is not None:
                    self.bind(i.optional_vars, self.held(i.context_expr, env), env)
            self.guarded(st, st.body, env)
        elif isinstance(st, ast.Try):
            self.guarded(st, st.body, env)
            for h in st.handlers:
                left, mine, *_ = self.way(h.body, env, ())
                if not left:
                    self.join(env, dict(env), mine)
            self.block([*st.orelse, *st.finalbody], env)
        else:
            self.look(st, env)
            if isinstance(st, ast.Assign):
                for t in st.targets:
                    self.bind(t, self.held(st.value, env), env)
            elif isinstance(st, ast.AnnAssign) and st.value is not None:
                self.bind(st.target, self.held(st.value, env), env)
            elif isinstance(st, ast.AugAssign):
                self.bind(st.target, self.held(st.value, env) | self.held(st.target, env), env)
            elif isinstance(st, ast.Return):
                self.answer(self.held(st.value, env))

    def guarded(self, st: ast.stmt, body: list[ast.stmt], env: Held) -> None:
        """A guard's body. Inside it what was read was read; after it, or to the caller, what it set may be the nothing a bad file was answered with."""
        plain, door, after, sure = dict[str, int](), dict[str, int](), dict[str, int](), self.sure
        for n in within(body):
            if isinstance(n, ast.Call) and (p := read(n)) is not None:
                (door if name(n.func) == DOOR else plain)[self.file(p)] = n.lineno
        for here, errors in ((plain, WIDE), (door, ANY | {"OSError"})):          # the door raises an OSError and no other
            bad, on = blind(st, self.fn, errors) if here else (False, False)
            self.out.update(here if bad else {})
            self.whole.update(here if bad and not on else ())
            after.update(here if on else {})
        was, kept = dict(env), dict(self.own)
        self.block(body, env)
        self.sure = sure if self.out.keys() & {*plain, *door} else self.sure
        for held, before in ((env, was), (self.own, kept)) if after else ():
            for k, v in held.items():
                if v is not before.get(k):
                    held[k] = frozenset((f, after.get(f, ln), part) for f, ln, part in v)

    def answer(self, got: Got) -> None:
        """What this function's callers get: a file it answers blindly for may be nothing to them, whatever this function made of it; where a bad
        one ends it with nothing (`whole`), any answer at all proves the read."""
        for f, ln, part in got:
            ln, part = ln or self.out.get(f, 0), part or f in self.whole
            if f.startswith("="):
                self.of_path[self.fn.name] = int(f[1:]), bool(ln) or self.of_path.get(self.fn.name, (0, False))[1]
            elif not f.startswith(f"{self.fn.name}:"):
                self.gives[self.fn.name] = self.gives.get(self.fn.name, NONE) | {(f, ln, part)}

    def function(self, f: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.fn, self.sure, self.out, self.blank, self.whole, self.kept = (
            f, frozenset[str](), dict[str, int](), dict[str, int](), set[str](), set[str]())
        self.params = [a.arg for a in [*f.args.posonlyargs, *f.args.args] if a.arg not in ("self", "cls")]
        self.paths, self.made = dict[str, str](), dict[str, set[str]]()
        for n in within(f.body):
            if isinstance(n, (ast.Assign, ast.NamedExpr)):
                for t in [n.target] if isinstance(n, ast.NamedExpr) else n.targets:
                    several = isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts)
                    for x, v in zip(t.elts, n.value.elts) if several else [(t, n.value)]:      
                        if isinstance(x, ast.Name):
                            if isinstance(v, ast.BinOp) and isinstance(v.op, ast.Div):
                                self.paths[x.id] = self.file(v)
                            self.made.setdefault(x.id, {x.id}).update(y.id for y in ast.walk(v) if isinstance(y, ast.Name) and y.id in self.params)
        self.block(f.body, {})


def soft_readers(stem: str, tree: ast.AST) -> set[str]:
    """The functions of module `stem` that read the very path they are handed and answer a bad file with nothing, as `stem.function`."""
    return {f"{stem}.{f.name}" for f in ast.iter_child_nodes(tree) if isinstance(f, FUNCS) and (args := {a.arg for a in f.args.args}) and any(
        isinstance(st, (ast.Try, ast.With)) and any(isinstance(p := read(n), ast.Name) and p.id in args for n in within(st.body)) and blind(st, f)[0]
        for st in within(f.body))}


def imported(tree: ast.AST, soft: set[str]) -> set[str]:
    """`soft` as this module calls them: by the name it imports, or as `module.function`."""
    return soft | {a.asname or a.name for n in ast.iter_child_nodes(tree) if isinstance(n, ast.ImportFrom) and n.module for a in n.names
                   if f"{n.module.rpartition('.')[2]}.{a.name}" in soft}


_SOFT: set[str] | None = None
_LAST: tuple[ast.AST, Files] | None = None


def files(tree: ast.AST) -> Files:
    """`tree`'s Files, made once for the checks that ask. The package's soft readers are found once a run."""
    global _SOFT, _LAST
    if _SOFT is None:
        texts = {p.stem: p.read_text() for p in (Path(__file__).resolve().parents[1] / "yerk_ai").glob("*.py")}
        _SOFT = {x for k, v in texts.items() if re.search(r"^def \w+\(\w+: (?:str \| )?Path\b", v, re.M) for x in soft_readers(k, ast.parse(v))}
    if _LAST is None or _LAST[0] is not tree:
        _LAST = (tree, Files(tree, imported(tree, _SOFT)))
    return _LAST[1]


def unread_written_back(path: str, source: str, tree: ast.AST) -> Hits:
    return [(ln, UNREAD.format(f=f)) for ln, f in sorted(files(tree).unread.items())] if "write_" in source else []


def rewritten_in_place(path: str, source: str, tree: ast.AST) -> Hits:
    return [(ln, IN_PLACE.format(f=f)) for ln, f in sorted(files(tree).in_place.items())] if re.search(r"\.write_(text|bytes)\(", source) else []


# 3. A DISCORD CALL GUARDED AGAINST DISCORD'S ANSWERS ALONE. A dropped connection is no answer: aiohttp's own error, a timeout or an OSError, and it
# went past `except discord.HTTPException` four times: a message with a cut download never ran, a reply's post was lost, one channel ended every
# room's recovery.
ANSWERS = "a dropped connection is no discord.HTTPException, so it goes past this guard and ends what is round it: catch (discord.HTTPException, *LOST)"


def discords(t: ast.AST | None, made: dict[str, ast.expr]) -> set[str]:
    """The errors a clause names, a tuple of this module's (LOST) as what it holds: discord's own as `discord.X`."""
    got = set[str]()
    for n in ast.walk(t) if t is not None else ():
        if isinstance(n, ast.Attribute):
            got.add(ast.unparse(n))
        elif isinstance(n, ast.Name):
            got |= {n.id} | (discords(made[n.id], {}) if n.id in made else {"ClientError"} if n.id.isupper() else set())     # another module's: at its word
    return got


def answers_alone(path: str, source: str, tree: ast.AST) -> Hits:
    if "discord." not in source:
        return []
    made = {t.id: n.value for n in ast.iter_child_nodes(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Tuple) for t in n.targets if isinstance(t, ast.Name)}
    own = {f"discord.{a.asname or a.name}": a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "discord" for a in n.names}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Try):
            got = set[str]().union(*(discords(h.type, made) if h.type is not None else ANY for h in n.handlers))
        elif isinstance(n, (ast.With, ast.AsyncWith)):
            got = set[str]().union(*(discords(c, made) for i in n.items if isinstance(c := i.context_expr, ast.Call) and name(c.func) == "suppress"))
        else:
            continue
        all_of_them = {"discord.HTTPException", "discord.DiscordException", own.get("discord.HTTPException", "discord.HTTPException")}
        LOOKED["answers_alone"] += bool(got & all_of_them)
        if got & all_of_them and not got & (ANY | {"aiohttp.ClientError", "ClientError"}) and any(isinstance(x, ast.Await) for x in within(n.body)):
            out.append((n.lineno, ANSWERS))
    return out


# 4. A YES-OR-NO SETTING READ BY ITS TRUTH. "false" in quotes is a text, and any text is true: a setting switched off so stayed on. config.flag reads
# one strictly. Which settings are a yes or a no is what their own words say (config.ROOM_WORDS and YERKD_WORDS).
# `is True` and `is not False` are strict too, and stand.
TRUTH = "a yes-or-no setting read by its truth, and \"false\" in quotes is true: read it with config.flag(...)"


def yes_or_no(words: ast.AST) -> set[str]:
    """The keys of a settings table (its source) whose words say they are true or false."""
    return {k.value for d in ast.walk(words) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and isinstance(k.value, str)
            and not isinstance(v, ast.Dict) and re.match(r"['\"(f]*(?:true|false)\b", said := ast.unparse(v)) or isinstance(k, ast.Constant) and not isinstance(v, ast.Dict)
            and re.search(r"default (?:true|false)\b", said)}


_FLAGS: set[str] | None = None


def by_its_truth(path: str, source: str, tree: ast.AST) -> Hits:
    global _FLAGS
    if _FLAGS is None:
        config = ast.parse((Path(__file__).resolve().parents[1] / "yerk_ai" / "config.py").read_text())
        _FLAGS = {k for n in config.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and name(n.targets[0] if isinstance(n, ast.Assign) else n.target) in (
            "ROOM_WORDS", "YERKD_WORDS") and n.value for k in yes_or_no(n.value)}
    if not any(f'"{k}"' in source for k in _FLAGS):
        return []

    def reads(a: ast.AST) -> bool:
        """`conf.get("sealed")`, a setting's own table asked for it; with a yes or a no as its default, whatever the table is called."""
        return (isinstance(a, ast.Call) and isinstance(a.func, ast.Attribute) and a.func.attr == "get" and bool(a.args) and isinstance(a.args[0], ast.Constant)
                and a.args[0].value in _FLAGS and (isinstance(a.args[1], ast.Constant) and isinstance(a.args[1].value, bool) if len(a.args) > 1 else
                                                   bool(re.search(r"conf\b|toml", ast.unparse(a.func.value)))))
    out = set[int]()
    for n in ast.walk(tree):
        asked = [n.test] if isinstance(n, (ast.If, ast.IfExp, ast.While)) else [n.operand] if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not) else [
            n.args[0]] if isinstance(n, ast.Call) and name(n.func) == "bool" and n.args else n.ifs if isinstance(n, ast.comprehension) else (
            n.values if isinstance(n, ast.BoolOp) and not nothing(n.values[-1]) else [])
        out |= {a.lineno for a in asked if reads(a)}
        LOOKED["by_its_truth"] += isinstance(n, ast.Call) and name(n.func) == "flag" and any(isinstance(x, ast.Constant) and x.value in _FLAGS for x in ast.walk(n))
    return [(ln, TRUTH) for ln in sorted(out)]


# 5. ONE TEMPORARY NAME FOR EVERY WRITER. Two writers of one file at one moment had one temporary file between them, so one's content went out under
# the other's name (a login the owner saved, the table of sessions). config.write_private gives each its own.
SHARED = "every writer of this file takes this one temporary name, so two at once swap what they write: write it with config.write_private"


def shared_name(path: str, source: str, tree: ast.AST) -> Hits:
    if not re.search(r"os\.(replace|rename|link)\(", source):
        return []
    out = []
    for f in (f for f in ast.walk(tree) if isinstance(f, FUNCS)):
        here = list(within(f.body))
        calls = [n for n in here if isinstance(n, ast.Call)]
        moved = {ast.unparse(n.args[0]) for n in calls if ast.unparse(n.func) in ("os.replace", "os.rename", "os.link") and n.args}
        alone = {ast.unparse(n.args[0]): n.lineno for n in calls if ast.unparse(n.func) == "os.open" and len(n.args) > 1 and "O_EXCL" in ast.unparse(n.args[1])}
        for n in calls:                              # a second writer is refused there, but where the name is cleared for it first
            if isinstance(n.func, ast.Attribute) and n.func.attr == "unlink" and n.lineno < alone.get(ast.unparse(n.func.value), 0):
                del alone[ast.unparse(n.func.value)]
        LOOKED["shared_name"] += len(moved)
        for n in here:
            for t, v in ([(t, n.value) for t in n.targets] if isinstance(n, ast.Assign) else []):
                pairs = zip(t.elts, v.elts) if isinstance(t, ast.Tuple) and isinstance(v, ast.Tuple) else [(t, v)]
                out += [(n.lineno, SHARED) for x, y in pairs if ast.unparse(x) in moved - alone.keys() and re.search(r"\.(tmp|part|new)['\"]", ast.unparse(y))
                        and not re.search(r"pid|uuid|token|mkstemp|mkdtemp|count|time", ast.unparse(y), re.I)]
    return out


# 6. A COPY FROM BEFORE AN AWAIT PUT BACK AFTER IT. While one task waits another runs: a refused reminder put its room's list back as it was before
# the wait, and the one accepted meanwhile was gone from it.
STALE = "self.{x} was read before an await and is put back whole after it, so what another task put there meanwhile is lost: change it in place, " \
        "or read it again after the await"


def put_back(path: str, source: str, tree: ast.AST) -> Hits:
    def mine(e: ast.AST) -> set[str]:
        """Each self.x a value is read from; what a pop takes out is no copy of it."""
        return {n.attr for n in ast.walk(e) if isinstance(n, ast.Attribute) and name(n.value) == "self" and isinstance(n.ctx, ast.Load)} - {
            n.func.value.attr for n in ast.walk(e) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "pop"
            and isinstance(n.func.value, ast.Attribute)}
    out = []
    for f in (f for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef)):
        steps = [n for n in within(f.body) if isinstance(n, ast.Await) or isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and n.value is not None]
        copies, old = dict[str, set[str]](), set[str]()                  # a name -> the self.x it was read from; those an await has passed since
        for n in sorted(steps, key=lambda n: (n.end_lineno, n.end_col_offset, isinstance(n, (ast.Assign, ast.AnnAssign)))):
            if isinstance(n, ast.Await):
                old |= copies.keys()
                continue
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                to = t.value if isinstance(t, ast.Subscript) else t
                if isinstance(to, ast.Attribute) and name(to.value) == "self":
                    LOOKED["put_back"] += 1
                    used = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)} & old
                    if any(to.attr in copies[x] for x in used) and to.attr not in mine(n.value):
                        out.append((n.lineno, STALE.format(x=to.attr)))
                for x in (x.id for x in ast.walk(t) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)):
                    copies[x] = mine(n.value)
                    old.discard(x)
    return out


# 7. A WRITE THROUGH A ROOM'S OWN FOLDER. A room's shell writes its `work` folder and its `inbox`, so it can put a link in either, and what the
# daemon then wrote there by a path went wherever the link led: a zoom, a voice note, a page's files, a message's attachments. nolink.py is the door.
LINKED = "a room's shell can put a link in its own {x} folder, and a write there by a path goes through it: write it through nolink.Folder"
ROOMS_OWN = ("work", "inbox")                  # the two folders of a room its shell may write
MAKES = ("mkdir", "touch", "write_private", "copy", "copy2", "copyfile", "copytree", "move", "replace", "rename", *WRITES)


def by_a_path(path: str, source: str, tree: ast.AST) -> Hits:
    if not any(f'/ "{x}"' in source for x in ROOMS_OWN):
        return []
    out = []
    for f in (f for f in ast.walk(tree) if isinstance(f, FUNCS)):
        here, at = list(within(f.body)), dict[str, tuple[str, bool]]()   # a name -> the room's folder it is, and whether it is something in it

        def place(e: ast.AST) -> tuple[str, bool]:
            if isinstance(e, ast.NamedExpr):
                e = e.value
            if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Div):
                x, _ = place(e.left)
                return (x, True) if x else (e.right.value, False) if isinstance(e.right, ast.Constant) and e.right.value in ROOMS_OWN else ("", False)
            return at.get(e.id, ("", False)) if isinstance(e, ast.Name) else ("", False)
        for n in sorted((n for n in here if isinstance(n, (ast.Assign, ast.NamedExpr))), key=lambda n: n.lineno):
            at.update({t.id: place(n.value) for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)})
        for n in here:
            LOOKED["by_a_path"] += isinstance(n, ast.BinOp) and bool(place(n)[0])
            if isinstance(n, ast.Call) and name(n.func) in MAKES:
                own = isinstance(n.func, ast.Attribute) and name(n.func.value) not in ("shutil", "os")
                x, inside = place(n.func.value if own else n.args[0 if name(n.func) == "write_private" else 1] if len(n.args) > 1 else n)
                if x and inside:
                    out.append((n.lineno, LINKED.format(x=x)))
    return sorted(out)


CHECKS: dict[str, Callable[[str, str, ast.AST], Hits]] = {
    "unread_written_back": unread_written_back,
    "rewritten_in_place": rewritten_in_place,
    "answers_alone": answers_alone,
    "by_its_truth": by_its_truth,
    "shared_name": shared_name,
    "put_back": put_back,
    "by_a_path": by_a_path,
}
