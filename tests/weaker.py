"""Which tests of main does a change make weaker? Read off the two trees' test files by their syntax: nothing of either tree runs.

  python tests/weaker.py REPO --tree               the working tree of REPO as it stands, committed or not, against the commit of origin/main it left
  python tests/weaker.py REPO --branch REF         a branch not merged yet, the same way
  python tests/weaker.py REPO BASE HEAD [--all]    one line a finding: class | file::test | what was | what is
  python tests/weaker.py REPO --merges N           the last N merges of REPO's first parent, a count each

REPO is the repository to read, whichever copy of this file runs: it reads only REPO's test files (tests/ and a plug-in's tests/
folder) at the two commits, or as they stand on disk with --tree. A change's author answers each finding in one sentence, or
makes the test as sharp as it was.

A finding is a thing the suite checked on BASE and checks no more, or less sharply, on HEAD:
  gone      a test, or one of its assertions, with nothing like it left in any test file
  skipped   a test that now skips, is expected to fail, or returns before its assertions
  looser    an assertion that lets more through: an equality turned into a containment, a bound or a truth; a needle cut shorter; an `or`
            added; a number widened; the checked side cut down first (sorted, set, len, a slice)
  case      a case dropped from a table: parametrize, a loop over literals, a module's own table
  helper    a helper other tests assert through that lost an assertion or got a looser one
An expected value that merely changed (== 3 to == 4) is no finding: it is counted (`changed`), and --all lists it. A test that was
renamed or moved with all it checked is counted too. Each `a and b` is read as two assertions, so adding one is never a finding and
losing one is."""
import ast
import difflib
import functools
import io
import re
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

FILES = re.compile(r"^(?:tests|plugins/[^/]+/tests?)/.*\.py$")
CUTS = ("sorted", "set", "len", "bool", "any", "frozenset", "str", "type")
ALIKE = 0.62


def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True).stdout


def up(n):
    return re.sub(r"\s+", " ", ast.unparse(n))


def near(a, b):
    """How alike two texts are: by their words whatever the order (an `==` turned round into an `in`), else letter by letter."""
    x, y = Counter(re.findall(r"\w+", a)), Counter(re.findall(r"\w+", b))
    bag = 2 * sum((x & y).values()) / max(1, sum(x.values()) + sum(y.values()))
    if bag >= ALIKE or len(a) + len(b) > 4000:
        return bag
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return max(bag, m.ratio()) if m.quick_ratio() >= ALIKE else bag


HELP = {}                                                                # a test helper's name -> what its one return claims


def about(n):
    """What a claim is about: a comparison's checked side, or the variable a truth starts from."""
    n = n.operand if isinstance(n, ast.UnaryOp) else n
    if isinstance(n, ast.Compare):
        n = n.comparators[0] if isinstance(n.ops[0], (ast.In, ast.NotIn)) else n.left
    return up(n)


def other_field(o, n):
    a, b = (re.fullmatch(r"(.+)\[('[^']*')\]", about(x)) for x in (o, n))
    return bool(a and b and a[1] == b[1] and a[2] != b[2])


def root(n):
    return next((x.id for x in ast.walk(n) if isinstance(x, ast.Name) and x.id not in HELP
                 and x.id not in ("len", "any", "all", "sorted", "set", "str", "isinstance")), "")


def kept_words(needle, texts):
    """Most of a needle's own words still stand, in their order, in one of these."""
    w = re.findall(r"\w+", needle)
    return len(w) > 1 and any(difflib.SequenceMatcher(None, w, re.findall(r"\w+", t), autojunk=False).find_longest_match().size >= 0.6 * len(w)
                              for t in texts)


def parts(test):
    """One `assert`'s claims: each side of an `and` by itself."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return [p for v in test.values for p in parts(v)]
    if isinstance(test, ast.Compare) and len(test.ops) > 1:            # a == b == c
        left, out = test.left, []
        for op, right in zip(test.ops, test.comparators):
            out.append(ast.Compare(left=left, ops=[op], comparators=[right]))
            left = right
        return out
    return [test]


def literal_rows(n):
    """The cases of a literal table: a tuple, list or set of two or more, or a dict's entries."""
    if isinstance(n, (ast.Tuple, ast.List, ast.Set)) and len(n.elts) > 1:
        return [up(e) for e in n.elts]
    if isinstance(n, ast.Dict) and len(n.keys) > 1:
        return [f"{up(k) if k else '**'}: {up(v)}" for k, v in zip(n.keys, n.values)]
    return []


class Unit:
    """A test or a helper: its claims, its cases, whether it skips, and its text."""

    def __init__(self, name, node, file):
        self.name, self.file, self.node = name, file, node
        self.claims, self.cases, self.skips = [], [], []
        for d in getattr(node, "decorator_list", []):
            t = up(d)
            if re.search(r"\b(?:skip|skipif|xfail)\b", t):
                self.skips.append(t)
            if "parametrize" in t and isinstance(d, ast.Call) and len(d.args) > 1:
                self.cases += literal_rows(d.args[1])
        body = getattr(node, "body", [])
        for n in (x for b in body for x in ast.walk(b)):
            if isinstance(n, ast.Assert):
                self.claims += parts(n.test)
            elif isinstance(n, (ast.With, ast.AsyncWith)):
                self.claims += [i.context_expr for i in n.items if re.match(r"(?:pytest\.)?(?:raises|warns)\b", up(i.context_expr))]
            elif isinstance(n, ast.Call) and re.match(r"(?:pytest\.)?(?:skip|xfail|importorskip)\(", up(n)):
                self.skips.append(up(n))
            if isinstance(n, (ast.For, ast.comprehension)):
                self.cases += literal_rows(n.iter)
            elif isinstance(n, ast.Assign):
                self.cases += literal_rows(n.value) if len(literal_rows(n.value)) > 2 else []
        for k, b in enumerate(body):                                     # a bare return before the first assertion
            if any(isinstance(x, ast.Assert) for x in ast.walk(b)):
                break
            if isinstance(b, ast.If) and any(isinstance(x, ast.Return) for x in b.body) and k < len(body) - 1:
                self.skips.append(f"if {up(b.test)}: return")
        rets = [x.value for b in body for x in ast.walk(b) if isinstance(x, ast.Return) and isinstance(x.value, (ast.Compare, ast.BoolOp, ast.UnaryOp))]
        if not node.name.startswith("test") and len(rets) == 1:          # a helper that answers yes or no: what it claims is what it returns
            self.claims += parts(rets[0])
        self.text = " ".join(up(b) for b in body)
        self.said = [up(c) for c in self.claims]


def sources(repo, ref):
    """The test files of `repo` at the commit `ref`, or as they stand on disk when `ref` is None: {path: text}."""
    if ref is None:
        names = git(repo, "ls-files", "-co", "--exclude-standard").splitlines()
        return {p: f.read_text(errors="replace") for p in names if FILES.match(p) and (f := Path(repo, p)).is_file()}
    raw = subprocess.run(["git", "-C", repo, "archive", ref], capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        return {m.name: t.extractfile(m).read().decode(errors="replace") for m in t if m.isfile() and FILES.match(m.name)}


def units(src, only):
    tests, helpers, tables = {}, {}, {}
    for path in (p for p in src if only is None or p in only):
        try:
            mod = ast.parse(src[path])
        except SyntaxError:
            continue
        todo = [("", n) for n in mod.body]
        while todo:
            pre, n = todo.pop()
            if isinstance(n, ast.ClassDef):
                todo += [(f"{pre}{n.name}.", x) for x in n.body]
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                (tests if n.name.startswith("test") else helpers)[path, pre + n.name] = Unit(pre + n.name, n, path)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and (rows := literal_rows(n.value)):
                for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    tables[path, up(t)] = rows
    return tests, helpers, tables


def changed_files(repo, base, head):
    names = git(repo, "diff", "--name-only", "--no-renames", base, *([head] if head else [])).splitlines()
    if head is None:
        names += git(repo, "ls-files", "-o", "--exclude-standard").splitlines()
    return {p for p in names if FILES.match(p)}


KIND = {ast.Eq: 5, ast.Is: 5, ast.In: 3, ast.Lt: 3, ast.LtE: 3, ast.Gt: 3, ast.GtE: 3, ast.NotEq: 2, ast.NotIn: 2, ast.IsNot: 2}


def strength(n):
    if isinstance(n, ast.Compare):
        return KIND.get(type(n.ops[0]), 3)
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
        return 2
    if isinstance(n, ast.Call) and re.match(r"(?:pytest\.)?raises", up(n)):
        return 5 if len(n.args) + len(n.keywords) > 1 else 4
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in HELP:      # a helper asserts what its return says
        return max(map(strength, HELP[n.func.id]))
    return 1


def numbers(n):
    return [x.value for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, (int, float)) and not isinstance(x.value, bool)]


def looser(o, n):
    """How `n` lets more through than `o`, "" when it does not by its form."""
    if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and not (isinstance(o, ast.BoolOp) and isinstance(o.op, ast.Or) and len(o.values) >= len(n.values)):
        return "an `or` was added"
    so, sn = strength(o), strength(n)
    if isinstance(n, ast.Call) and up(n.func) == "any" and not (isinstance(o, ast.Call) and up(o.func) == "any"):
        return "one of many is enough now"
    if sn < so and not (so == 3 and sn == 2):
        return ({5: "an equality", 4: "a raise", 3: "a containment or a bound", 2: "a not"}.get(so, "a check") + " became "
                + {4: "a bare raise", 3: "a containment or a bound", 2: "a not", 1: "a bare truth"}[sn])
    if isinstance(o, ast.Compare) and isinstance(n, ast.Compare) and type(o.ops[0]) is type(n.ops[0]):
        op, (ol, oright), (nl, nright) = o.ops[0], (o.left, o.comparators[0]), (n.left, n.comparators[0])
        if isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) and up(ol) == up(nl):
            a, b = numbers(oright), numbers(nright)
            if len(a) == len(b) == 1 and a != b and (b[0] > a[0]) == isinstance(op, (ast.Lt, ast.LtE)):
                return f"a number widened, {a[0]} to {b[0]}"
            if isinstance(oright, ast.Constant) and not isinstance(nright, ast.Constant):
                return "a fixed bound became a computed one"
        if (isinstance(op, ast.In) and all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in (ol, nl)) and ol.value != nl.value
                and nl.value in ol.value):
            return "a needle cut shorter"
        if isinstance(op, (ast.Eq, ast.Is)):
            for c in CUTS:
                if isinstance(nl, ast.Call) and up(nl.func) == c and not (isinstance(ol, ast.Call) and up(ol.func) == c) and up(ol) in up(nl):
                    return f"the checked side is cut down by {c}() first"
            if isinstance(nl, ast.Subscript) and isinstance(nl.slice, ast.Slice) and up(nl.value) == up(ol):
                return "only a slice is checked"
    a, b = re.search(r"round\(.*?, (-?\d+)\)", up(o)), re.search(r"round\(.*?, (-?\d+)\)", up(n))
    if a and b and int(b[1]) < int(a[1]) or b and not a:
        return "rounded more coarsely first"
    a, b = re.search(r"(?:abs|rel)=([\d.e-]+)", up(o)), re.search(r"(?:abs|rel)=([\d.e-]+)", up(n))
    if a and b and float(b[1]) > float(a[1]):
        return f"a tolerance widened, {a[1]} to {b[1]}"
    return ""


def pair(old, new, everywhere):
    """(findings, changed) between two versions of one test or helper."""
    out, changed = [], []
    left, right = Counter(old.said), Counter(new.said)
    went = [c for c in old.claims if (k := up(c)) and left[k] > right[k] and not left.subtract([k])]
    came = [c for c in new.claims if Counter(old.said)[up(c)] < right[up(c)] and not right.subtract([up(c)])]
    free = list(came)
    for c in went:
        t = up(c)
        best = (next((n for n in free if about(n) == about(c) and strength(n) >= strength(c)), None)
                or max(free, key=lambda n: near(t, up(n)), default=None))
        if best is not None and about(best) != about(c) and near(t, up(best)) < ALIKE:      # nothing like it: one as strong on the same variable
            best = next((n for n in free if root(n) == root(c) != "" and strength(n) >= strength(c)), None)
        if best is not None and other_field(c, best):                 # the same thing asked for another of its fields: the first one's check went
            best = None
        if best is not None:
            free.remove(best)
            if why := looser(c, best):
                out.append(("looser", why, t, up(best)))
            else:
                changed.append((t, up(best)))
        elif (isinstance(c, ast.Compare) and isinstance(c.ops[0], ast.In) and isinstance(c.left, ast.Constant)
              and kept_words(str(c.left.value), [up(x) for x in new.claims])):
            changed.append((t, "its words stand in another needle"))
        elif t not in everywhere():                                   # the same words in another test of HEAD: it moved
            out.append(("gone", "an assertion", t, ""))
    for s in new.skips:
        if s not in old.skips:
            out.append(("skipped", "", "", s))
    rows, now = Counter(old.cases), Counter(new.cases)
    lost, added = list((rows - now).elements()), list((now - rows).elements())
    for r in lost:
        best = max(added, key=lambda n: near(r, n), default=None)
        if best is not None and near(r, best) >= ALIKE:
            added.remove(best)
            changed.append((r, best))
        elif len(new.cases) < len(old.cases) and r not in new.text and not kept_words(r, new.cases):
            out.append(("case", "a case dropped", r, ""))
    return out, changed


def compare(repo, base, head, every=False):
    """(findings, counts, how many of BASE's tests were read) between BASE and HEAD, or the working tree when HEAD is None. A finding
    is (class, file, test, why, what was, what is); with `every`, each changed value is a line ("changed") too."""
    touched = changed_files(repo, base, head)
    if not touched:
        return [], Counter(), 0
    src0, src1 = sources(repo, base), sources(repo, head)
    (t0, h0, g0), (t1, h1, g1) = units(src0, touched), units(src1, touched)
    HELP.clear()
    for (_, n), u in h1.items():
        rets = [x.value for x in ast.walk(u.node) if isinstance(x, ast.Return) and x.value is not None]
        if len(rets) == 1:
            HELP[n] = parts(rets[0])

    @functools.cache
    def everywhere():
        t, h, _ = units(src1, None)
        return {s for u in (*t.values(), *h.values()) for s in u.said}
    names1 = defaultdict(list)
    for (p, n), u in t1.items():
        names1[n].append(u)
    fresh = [u for k, u in t1.items() if k not in t0]
    out, count, read = [], Counter(), 0
    for (p, n), u in sorted(t0.items()):
        if p not in touched:
            continue
        read += 1
        new = t1.get((p, n))
        if new is None:
            moved = next((x for x in names1.get(n, []) if x in fresh), None)
            best = moved or max(fresh, key=lambda x: near(u.text[:1500], x.text[:1500]), default=None)
            if best is None or not moved and near(u.text[:1500], best.text[:1500]) < ALIKE:
                kept = sum(s in everywhere() for s in u.said)
                out.append(("gone", p, n, f"the test, {len(u.claims)} assertions" + (f", {kept} of them still made elsewhere" if kept else ""),
                            u.node.name, ""))
                continue
            count["renamed or moved"] += 1
            new = best
        if new.text == u.text and new.skips == u.skips and new.cases == u.cases:
            continue
        found, changed = pair(u, new, everywhere)
        count["changed"] += len(changed)
        out += [(k, p, n, why, a, b) for k, why, a, b in found]
        if every:
            out += [("changed", p, n, "", a, b) for a, b in changed]
    for (p, n), u in sorted(h0.items()):
        if p in touched and (new := h1.get((p, n))) is not None and new.text != u.text and u.claims:
            found, changed = pair(u, new, everywhere)
            count["changed"] += len(changed)
            out += [("helper", p, n, f"{k}: {why}", a, b) for k, why, a, b in found]
    for (p, n), rows in sorted(g0.items()):
        if p in touched and (p, n) in g1 and g1[p, n] != rows and len(g1[p, n]) < len(rows):
            have = g1[p, n]
            out += [("case", p, n, "a case dropped from a module's table", r, "") for r in rows if r not in have and max((near(r, x) for x in have), default=0) < ALIKE]
    return out, count, read


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    repo, a = argv[0], argv[1:]
    if a[0] == "--merges":
        total = Counter()
        for m in git(repo, "log", "--merges", "--first-parent", "--format=%H", f"-{a[1]}", *(a[2:3] if len(a) > 2 and not a[2].startswith("--") else [])).split():
            out, count, read = compare(repo, f"{m}^1", m)
            pr = re.search(r"#(\d+)", git(repo, "log", "-1", "--format=%s", m))
            kinds = Counter(x[0] for x in out)
            total += kinds
            total["pulls"] += 1
            total["quiet"] += not out
            print(f"{'#' + pr[1] if pr else '-'} {m[:8]} {len(out):3d} lines {dict(kinds)} | changed {count['changed']}, renamed or moved "
                  f"{count['renamed or moved']}, {read} tests of main in the files it touched")
        print(dict(total))
        return 0
    if a[0] in ("--branch", "--tree"):
        head = a[1] if a[0] == "--branch" else None
        base = git(repo, "merge-base", "refs/remotes/origin/main", head or "HEAD").strip()
        if not base:
            sys.exit(f"weaker: no commit of origin/main that {head or 'this tree'} left: nothing compared")
    else:
        base, head = a[0], a[1]
        if not all(git(repo, "rev-parse", "-q", "--verify", f"{x}^{{commit}}").strip() for x in (base, head)):
            sys.exit(f"weaker: {base} or {head} is no commit here: nothing compared")
    out, count, read = compare(repo, base, head, "--all" in a)
    for k, p, n, why, o, w in out:
        print(f"{k} | {p}::{n} | {why} | {o[:300]}" + (f" -> {w[:300]}" if w else ""))
    print(f"{len(out)} lines; {count['changed']} expected values changed, {count['renamed or moved']} tests renamed or moved with what they checked; "
          f"{read} of main's tests in the files it touched")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
