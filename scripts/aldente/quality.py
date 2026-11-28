"""Code quality metrics per function: length, nesting, parameters, branches; plus duplicated blocks.
Python is measured with ast; brace languages with a tokenizer-light heuristic. Generated files are skipped."""
import ast
import hashlib
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

import gitdiff

LIMITS = {"func_lines": 60, "nesting": 4, "params": 5, "branches": 12, "duplicate_lines": 8}
BRACE_EXT = {"js", "jsx", "ts", "tsx", "mjs", "cjs", "mts", "cts", "go", "rs", "java", "kt", "kts", "cs", "swift", "dart", "c", "cc", "cpp", "h", "hpp", "php", "scala"}
JS_EXT = {"js", "jsx", "ts", "tsx", "mjs", "cjs", "mts", "cts"}
STRICT = {"swift", "kt", "kts", "scala", "go", "rs"}  # a function always has a keyword (func/fun/fn/def) or is init
NL_END = {"swift", "kt", "kts", "scala"}  # the body opens on the signature's own line; a newline means a prototype
FIX = {
    "func_lines": "split by concept: name each step as its own function; never cut a function into sequential halves",
    "nesting": "return early on the edge cases (guard clauses), and move the inner loop body into a named function",
    "params": "group related parameters into one typed object, or split the function by caller need",
    "branches": "replace the branch chain with a table or registry keyed by kind (M5), or split by case",
    "duplicate_lines": "move the shared block to one function at the nearest common seam; leave it if the copies are meant to diverge",
}
NOT = "splitting a function into f1/f2 halves, cramming lines together, or moving code into a 'utils' file to dodge the count"
GEN_NAME = re.compile(r"(?:\.pb\.go|_pb2\.py|\.g\.dart|\.min\.js)$|\.generated\.")
GEN_HEAD = re.compile(r"Code generated .* DO NOT EDI[T]|@genera[t]ed|<auto-genera[t]ed")  # [t]: this file must not match itself

# Literals and comments are blanked (newlines kept) before anything is measured; template ${...} expressions stay.
CLEAN = (r"(?P<c>/\*[\s\S]*?\*/|//[^\n]*)|(?P<s>\"\"\"[\s\S]*?\"\"\"|\"(?:\\.|[^\"\\\n])*\"|SQ)"
         r"|(?P<t>T1)"
         r"|(?P<p>[(,=:\[!&|?{;]|\breturn)[ \t]*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
T0 = r"`(?:\\.|[^`\\$]|\$(?!\{)|\$\{[^{}`]*\})*`"  # ponytail: templates nest two deep, ${} holds one level of {}
E1 = r"(?:[^{}`]|\{[^{}`]*\}|" + T0 + ")*"
T1 = r"`(?:\\.|[^`\\$]|\$(?!\{)|\$\{" + E1 + r"\})*`"
CLEAN = CLEAN.replace("T1", T1)
EXPR = re.compile(r"\$\{(" + E1 + r")\}")
CLEAN_RS = re.compile(CLEAN.replace("SQ", r"'(?:\\.[^'\n]*|[^'\\\n])'"))  # 'a' is a char, 'a alone a lifetime
CLEAN_ANY = re.compile(CLEAN.replace("SQ", r"'''[\s\S]*?'''|'(?:\\.|[^'\\\n])*'"))


GO = re.compile(r"[ \t]*func[ \t]+(?:\([^)\n]*\)[ \t]*)?(?P<name>\w+)")
RUST = re.compile(r"[ \t]*(?:pub(?:\([^)\n]*\))?[ \t]+)?(?:(?:const|async|unsafe|extern(?:[ \t]+\"\")?)[ \t]+)*fn[ \t]+(?P<name>\w+)")
ARROW = re.compile(r"[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+(?P<name>[\w$]+)[ \t]*(?::[^=\n]+)?=[ \t]*"
                   r"(?:(?:[A-Z][\w$]*\.)?[\w$]+[ \t]*(?:<[^()]*>)?[ \t]*\(\s*)*(?:async[ \t]*)?(?P<fn>function\b[ \t]*\*?[ \t]*[\w$]*[ \t]*)?"
                   r"(?:<[^()\n]*>[ \t]*)?(?P<open>\(|[\w$]+[ \t]*=>)")
HEAD = re.compile(r"[ \t]*(?P<pre>(?:@[\w.]+(?:\([^()\n]*\))?[ \t]+)*(?:[\w$:.<>\[\],*&?]+[ \t]+)*?)"
                  r"[*&]*(?:[\w$]+::)*(?P<name>~?[\w$]+\??)[ \t]*(?=[<(])")
GENERIC = re.compile(r"[ \t]*(?:<(?:[^<>()]|\([^()]*\)|<(?:[^<>]|<[^<>]*>)*>)*>|\[[^\]\n]*\])?[ \t]*\(")
TAIL = re.compile(r"(?P<ws>\s+)|(?P<arrow>=>)|(?P<type>->|:)|(?P<word>[\w$.@]+)|(?P<open>[({])|(?P<other>.)", re.S)

KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "function", "else", "match", "foreach", "using", "lock", "when",
            "synchronized", "guard", "with", "sizeof", "new", "throw", "func", "fn", "fun", "do", "try", "await", "yield",
            "case", "typeof", "delete", "defer", "super", "this", "elif"}
DEF = {"function", "func", "fn", "fun", "def"}
STOP = (KEYWORDS - DEF) | {"go", "class", "struct", "enum", "interface", "record", "object", "trait", "extends", "implements", "namespace"}
CONTROL = {"if", "else", "for", "foreach", "while", "do", "switch", "match", "try", "catch", "finally", "when", "guard",
           "select", "loop", "unsafe", "with", "using", "lock", "synchronized"}
VALUE = {"return", "yield", "throw", "await", "new", "typeof", "case", "in", "of", "as", "satisfies"}  # '{' after these is a value
C_BRANCH = re.compile(r"(?<![\w$.])(?:if|for|foreach|while|switch|catch|when|match)\s*\(|\bcatch\s*\{|\bcase\b[^:\n]*:|&&|\|\||\?\?|\s\?:"
                      r"|(?<![\w?)\]!.])\?(?![?.:])(?=[^\n]*:|[ \t]*\(?[ \t]*$)", re.M)
LINE_BRANCH = re.compile(r"^[ \t]*(?:\}[ \t]*)?(?:else[ \t]+)?(?:if|for|while|when|match|guard)\b"
                         r"(?![ \t]*(?:[(=.,;:)\[\]}?]|&&|\|\|))"
                         r"|^[ \t]*\?[ \t](?![^\n]*:)", re.M)
PY_NEST = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.Match)
PY_BRANCH = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.match_case)


@dataclass
class Func:
    name: str
    line: int
    lines: int
    nesting: int
    params: int
    branches: int
    end: int = 0
    scope: str = ""
    key: tuple = ()


def _py_depth(node, d=0):
    best = d
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            best = max(best, _py_depth(child, d + isinstance(child, PY_NEST)))
    return best


def _py_func(node, cls):
    a = node.args
    params = len(a.posonlyargs) + len(a.args) + len(a.kwonlyargs) + bool(a.vararg) + bool(a.kwarg)
    params -= bool(a.args) and a.args[0].arg in ("self", "cls")
    branches = sum(isinstance(n, PY_BRANCH) for n in ast.walk(node))
    branches += sum(len(n.values) - 1 for n in ast.walk(node) if isinstance(n, ast.BoolOp))
    first = node.decorator_list[0].lineno if node.decorator_list else node.lineno
    return Func(node.name, node.lineno, node.end_lineno - first + 1, _py_depth(node), params, branches, node.end_lineno, cls)


def _py(text):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    out = []

    def visit(node, cls):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append(_py_func(child, cls))
            visit(child, child.name if isinstance(child, ast.ClassDef) else cls)
    visit(tree, "")
    return sorted(out, key=lambda f: f.line)


def _clean(text, ext):
    """Comments, strings and regex literals blanked; template literals keep only their ${...} expressions."""
    def sub(m):
        nl = "\n" * m.group().count("\n")
        if m["t"] is not None:
            return '"" ' + " ".join(_clean(e, ext).replace("\n", " ") for e in EXPR.findall(m["t"])) + nl
        return nl if m["c"] is not None else m["p"] + '""' if m["p"] is not None else '""' + nl
    return (CLEAN_RS if ext == "rs" else CLEAN_ANY).sub(sub, text)


def _pairs(src):
    """Matching positions of () and {}, both directions."""
    pairs, stack = {}, {"(": [], "{": []}
    for m in re.finditer(r"[(){}]", src):
        ch, i = m.group(), m.start()
        if ch in "({":
            stack[ch].append(i)
        elif stack["(" if ch == ")" else "{"]:
            o = stack["(" if ch == ")" else "{"].pop()
            pairs[o], pairs[i] = i, o
    return pairs


def _count_params(inner):
    """Top-level commas of a parameter list; '<' opens only after a word character, and '=>' / '->' close nothing."""
    if inner.strip() in ("", "void"):
        return 0
    depth, count, prev = 0, 1, " "
    for ch in inner:
        if ch in "([{" or ch == "<" and (prev.isalnum() or prev == "_"):
            depth += 1
        elif ch in ")]}" or ch == ">" and prev not in "=-" and depth:
            depth -= 1
        elif ch == "," and depth == 0:
            count += 1
        prev = ch
    return count - inner.rstrip().endswith(",") - bool(re.match(r"\s*this\s*:", inner))


def _type_brace(src, close, typed):
    """In a typed signature, a '{...}' before the body is a type when '{', '&', '|', '>', '=>' ... follows it."""
    nxt = src[close + 1:close + 80].lstrip()
    return typed and bool(nxt) and (nxt[0] in "{&|>[;" or nxt.startswith("=>"))


def _tail(src, pairs, p, typed):
    """Tokens after a parameter list up to the body '{' (paren groups and type braces skipped), and that brace or None."""
    toks = []
    while p < len(src) and len(toks) < 60:
        m = TAIL.match(src, p)
        kind, tok, p = m.lastgroup, m.group(), m.end()
        typed = typed or kind == "type"
        if kind == "ws":
            toks += [("nl", "")] if "\n" in tok else []
            continue
        if tok in (";", "}", "=") or kind == "open" and m.start() not in pairs:
            return toks, None
        if kind == "open":
            if tok == "{" and (toks[-1:] == [("arrow", "=>")] or not _type_brace(src, pairs[m.start()], typed)):
                return toks, m.start()
            p = pairs[m.start()] + 1
        toks.append((kind, tok))
    return toks, None


def _body_open(src, pairs, p, arrow, ext):
    """Position of the body's '{' after a parameter list that closed at p - 1; None for a prototype, call or expression body."""
    toks, body = _tail(src, pairs, p, ext in STRICT)
    kinds = [k for k, _ in toks]
    typed = ext in STRICT or "type" in kinds
    after_nl = kinds[(kinds + ["nl"]).index("nl"):]
    bad = (arrow and kinds[-1:] != ["arrow"] or "arrow" in kinds and not (arrow or typed) or ext in NL_END and "nl" in kinds
           or not typed and ("other" in kinds or "word" in after_nl))
    return None if bad else body


def _accept(rx, m, ext):
    """Whether a header match names a function in this language, not a keyword, statement, class or call."""
    name = m["name"].rstrip("?")
    toks = set((m.groupdict().get("pre") or "").split())
    if name in KEYWORDS or toks & STOP or rx is ARROW and ext not in JS_EXT:
        return False
    return not (rx is HEAD and ext in STRICT and not (toks & DEF or name == "init"))


def _signature(src, pairs, rx, m, ext):
    """(params, body brace position) of a header match, or None."""
    if rx is ARROW and m["open"] != "(":  # x => {
        body = _body_open(src, pairs, m.end("open") - 2, True, ext)
        return None if body is None else (1, body)
    g = None if rx is ARROW else GENERIC.match(src, m.end("name"))
    start = m.start("open") if rx is ARROW else g.end() - 1 if g else -1
    close = pairs.get(start)
    body = close and _body_open(src, pairs, close + 1, rx is ARROW and not m["fn"], ext)
    return (_count_params(src[start + 1:close]), body) if body else None


def _header(src, pairs, s, ext):
    """(name, params, body brace position) when the line starting at s opens a function."""
    if src.find("\n", s, s + 400) < 0 and len(src) - s > 400:
        return None
    for rx in (GO, RUST, ARROW, HEAD):
        m = rx.match(src, s)
        sig = m and _accept(rx, m, ext) and _signature(src, pairs, rx, m, ext)
        if sig:
            return (m["name"].rstrip("?"), *sig)
    return None


def _is_control(src, pairs, p):
    """Whether the '{' at p opens a control-flow block (if/for/try...), not an object, closure, JSX or composite literal."""
    q = p - 1
    while q >= 0 and src[q] in " \t\r\n":
        q -= 1
    lo = src.rfind("\n", 0, q + 1) + 1
    if any(pairs.get(lo + m.start(), 0) > p for m in re.finditer(r"\(", src[lo:p])):
        return False  # inside a condition's parentheses: a literal or closure argument
    if q < 0 or src[q] in "(,=:[{" or src[q - 1:q + 1] == "=>" or re.search(r"\w*$", src[max(0, q - 12):q + 1]).group() in VALUE:
        return False
    words = {re.search(r"(\w*)\s*$", src[max(0, pairs[q] - 30):pairs[q]]).group(1)} if src[q] == ")" and q in pairs else set()
    words.add(re.match(r"\W*(\w*)", src[lo:q + 1]).group(1))
    return bool(words & CONTROL)


def _measure(src, pairs, body, end):
    """(control-flow nesting, branch count) of the body between its braces."""
    text, stack, deepest = src[body + 1:end], [], 0
    for m in re.finditer(r"[{}]", text):
        if m.group() == "{":
            stack.append(_is_control(src, pairs, body + 1 + m.start()))
            deepest = max(deepest, sum(stack))
        elif stack:
            stack.pop()
    return deepest, len(C_BRANCH.findall(text)) + len(LINE_BRANCH.findall(text))


def _brace(text, ext):
    src = _clean(text, ext)
    pairs = _pairs(src)
    starts = [0] + [m.end() for m in re.finditer("\n", src)]
    out, i = [], 0
    while i < len(starts):
        hit = _header(src, pairs, starts[i], ext)
        if not hit:
            i += 1
            continue
        name, params, body = hit
        end = pairs.get(body, len(src) - 1)
        nesting, branches = _measure(src, pairs, body, end)
        last = bisect_right(starts, end) - 1
        out.append(Func(name, i + 1, last - i + 1, nesting, params, branches, last + 1))
        i = bisect_right(starts, body)
    return out


def generated(path, text, attrs=()):
    """Generated by name, by a marker in the first 20 lines, or by a linguist-generated pattern from .gitattributes."""
    base = path.rsplit("/", 1)[-1]
    return bool(GEN_NAME.search(path) or GEN_HEAD.search("\n".join(text.split("\n", 20)[:20]))
                or any(fnmatch(path, a) or fnmatch(base, a) for a in attrs))


def _gen_attrs(root):
    try:
        lines = (Path(root) / ".gitattributes").read_text(errors="ignore").splitlines()
    except OSError:
        return []
    return [l.split()[0].lstrip("/") for l in lines if re.search(r"\slinguist-generated(?:=true)?(?:\s|$)", l) and not l.startswith("#")]


def functions(path, text):
    """Functions in source order; key = (class, name, ordinal among same-named) identifies one across versions."""
    e = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if generated(path, text):
        return []
    fns = _py(text) if e == "py" else _brace(text, e) if e in BRACE_EXT else []
    seen = Counter()
    for fn in fns:
        fn.key = (fn.scope, fn.name, seen[fn.scope, fn.name])
        seen[fn.scope, fn.name] += 1
    return fns


def _source(root, path, attrs):
    """Text of a file worth measuring; unreadable (sockets, permissions) and generated files are skipped."""
    try:
        text = (Path(root) / path).read_text(errors="ignore")
    except OSError:
        return None
    return None if generated(path, text, attrs) else text


def _limit(cfg, key):
    return int((cfg.get("quality") or {}).get(key, LIMITS[key]))


def duplicates(texts, touched, n):
    """texts: {path: text}; touched: {path: set(lines)}. Returns [(path, line, other_path, other_line)]."""
    seen, hits = defaultdict(list), []
    for path, text in texts.items():
        norm = [(i + 1, " ".join(l.split())) for i, l in enumerate(text.split("\n"))]
        norm = [(i, l) for i, l in norm if len(l) > 3 and not l.startswith(("//", "#", "*", "import ", "from "))]
        for k in range(len(norm) - n + 1):
            window = norm[k:k + n]
            seen[hashlib.sha1("\n".join(l for _, l in window).encode()).hexdigest()].append((path, window[0][0], window[-1][0]))
    reported = set()
    for places in seen.values():
        if len(places) < 2:
            continue
        for path, start, end in places:
            if touched.get(path) and any(start <= ln <= end for ln in touched[path]) and (path, start) not in reported:
                other = next(p for p in places if p[:2] != (path, start))
                hits.append((path, start, other[0], other[1]))
                reported.update((p[0], p[1]) for p in places)
                break
    return hits


MEASURE = ("func_lines", "nesting", "params", "branches")
MEASURED_EXT = BRACE_EXT | {"py"}


def _metrics(fn):
    return {"func_lines": fn.lines, "nesting": fn.nesting, "params": fn.params, "branches": fn.branches}


def _targets(root, base, all_files):
    """{path: touched line numbers}. All tracked files in --all mode, else the changed ones."""
    if all_files:
        return {p: set() for p in gitdiff.git(root, "ls-files").splitlines() if p.rsplit(".", 1)[-1] in MEASURED_EXT}
    files, _ = gitdiff.collect(root, base)
    return {f.path: {n for n, _ in getattr(f, "new_lines", f.added)} for f in files
            if f.status != "deleted" and f.path.rsplit(".", 1)[-1] in MEASURED_EXT}


def _file_findings(cfg, path, text, before, touched):
    """Findings for one file. touched=None measures every function, advisory only.
    Otherwise a function over a limit blocks only if it is new or got worse (ratchet)."""
    out = []
    for fn in functions(path, text):
        if touched is not None and not any(fn.line <= ln <= fn.end for ln in touched):
            continue
        now, old = _metrics(fn), _metrics(before[fn.key]) if fn.key in before else None
        for key in MEASURE:
            limit = _limit(cfg, key)
            if now[key] <= limit:
                continue
            worse = old is None or now[key] > old[key]
            sev = "FAIL" if worse and touched is not None else "WARN"
            history = "new" if old is None else f"was {old[key]}"
            out.append(f"GATE quality/{key} {sev} | WHAT {fn.name}(): {key.replace('_', ' ')} {now[key]} (limit {limit}, {history}) | WHERE {path}:{fn.line} | FIX {FIX[key]} | NOT {NOT}")
    return out


def check(root, cfg, base, all_files=False):
    """Returns (findings, blocked)."""
    b = None if all_files else gitdiff.resolve_base(root, base)
    targets, texts, findings, attrs = _targets(root, base, all_files), {}, [], _gen_attrs(root)
    for path, touched in targets.items():
        text = _source(root, path, attrs)
        if text is None:
            continue
        texts[path] = text
        old_text = gitdiff.git(root, "show", f"{b}:{path}", check=False) if b else ""
        before = {fn.key: fn for fn in functions(path, old_text)}
        findings += _file_findings(cfg, path, text, before, None if all_files else touched)
    exts = {t.rsplit(".", 1)[-1] for t in targets}
    for p in gitdiff.git(root, "ls-files").splitlines():
        if p not in texts and p.rsplit(".", 1)[-1] in exts and (t := _source(root, p, attrs)) is not None:
            texts[p] = t
    touched = {p: {1} for p in texts} if all_files else {p: t for p, t in targets.items() if p in texts}
    n = _limit(cfg, "duplicate_lines")
    for path, line, other, oline in duplicates(texts, touched, n):
        findings.append(f"GATE quality/duplicate WARN | WHAT {n}+ lines repeat {other}:{oline} | WHERE {path}:{line} | FIX {FIX['duplicate_lines']}")
    return findings, any(" FAIL " in f for f in findings)


def run(root, cfg, base, all_files):
    findings, blocked = check(root, cfg, base, all_files)
    for f in findings:
        print(f)
    print(f"{'FAIL' if blocked else 'PASS'} quality: {sum(' FAIL ' in f for f in findings)} blocking, {sum(' WARN ' in f for f in findings)} advisory")
    return 1 if blocked else 0
