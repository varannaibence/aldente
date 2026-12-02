"""Project rules from aldente.toml [[rule]]: a banned pattern or a banned import edge, each with the fix to make.
A mistake an agent made once becomes one of these, so it fails CI next time instead of living in a prose note.
Only added lines are judged, like the guard; `aldente rules --all` lists the old occurrences to clean up."""
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path

import checks
import gitdiff
from config import match

SOURCE = ("*.py", "*.ts", "*.tsx", "*.js", "*.jsx", "*.mjs", "*.cjs", "*.vue", "*.svelte", "*.go", "*.rs", "*.rb", "*.kt", "*.swift", "*.dart", "*.java", "*.cs", "*.php", "*.css", "*.scss")
JS_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*|^\s*import\s+)['"]([^'"]+)['"]""")
PY_IMPORT = re.compile(r"^\s*(?:from\s+(\.*[\w.]*)\s+import\b|import\s+([\w.]+(?:\s*,\s*[\w.]+)*))")
GO_IMPORT = re.compile(r"""^\s*(?:import\s+)?(?:[\w.]+\s+)?"([\w./-]+)"\s*$""")
JS_EXT = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", "/index.ts", "/index.tsx", "/index.js")
LOCATE_EXT = JS_EXT + (".py", "/__init__.py")


@dataclass
class Hit:
    rule: str
    path: str
    line: int
    what: str
    fix: str


def load(cfg):
    """The project's rules, and the problems with the ones that cannot be used."""
    good, bad = [], []
    for i, r in enumerate(cfg.get("rule") or []):
        rid = str(r.get("id") or f"rule-{i + 1}")
        if not r.get("fix") or not (r.get("ban") or isinstance(r.get("boundary"), dict)):
            bad.append(f"{rid}: needs fix and either ban (a regex) or boundary (from and to globs)")
            continue
        try:
            rx = re.compile(r["ban"]) if r.get("ban") else None
        except re.error as e:
            bad.append(f"{rid}: ban is not a valid regex ({e})")
            continue
        good.append({**r, "id": rid, "rx": rx})
    return good, bad


def scoped(rule, path, globs):
    """globs: where this kind of rule looks (source files for a ban, the boundary's from side); paths narrows a ban."""
    return match(path, rule.get("paths") or globs) and not match(path, rule.get("except") or [])


def imports(path, text):
    """(line, raw specifier, resolved repo path or None) for each import in a source line."""
    if path.endswith(".py"):
        m = PY_IMPORT.match(text)
        if not m:
            return []
        mods = [m.group(1)] if m.group(1) is not None else [s.strip() for s in m.group(2).split(",")]
        return [(mod, py_path(path, mod)) for mod in mods if mod]
    if path.endswith(".go"):
        m = GO_IMPORT.match(text)
        return [(m.group(1), None)] if m else []
    return [(spec, posixpath.normpath(posixpath.join(posixpath.dirname(path), spec)) if spec.startswith(".") else None) for spec in JS_IMPORT.findall(text)]


def locate(path, guess, files):
    """The tracked file an import lands in: as written from the repo root, beside the importer (script-style Python),
    or the one file under a src-style root that ends with it. Otherwise the guess itself (a package folder, or
    something outside the repo such as the stdlib), which boundary globs and onboard's file check still judge."""
    if guess is None or not files:
        return guess
    for cand in (guess, posixpath.join(posixpath.dirname(path), guess)):
        hit = next((cand + e for e in LOCATE_EXT if cand + e in files), None)
        if hit:
            return hit
    tails = [f for f in files if f.endswith(("/" + guess + ".py", "/" + guess + "/__init__.py"))]
    return tails[0] if len(tails) == 1 else guess


def py_path(path, mod):
    dots = len(mod) - len(mod.lstrip("."))
    if not dots:
        return mod.replace(".", "/")
    base = posixpath.dirname(path)
    for _ in range(dots - 1):
        base = posixpath.dirname(base)
    return posixpath.join(base, mod.lstrip(".").replace(".", "/")) if mod.strip(".") else base


def crosses(rule, spec, resolved):
    """True when an import lands in the boundary's forbidden side, by specifier or by resolved path."""
    to = rule["boundary"].get("to") or []
    if match(spec, to):
        return True
    if resolved is None:
        return False
    return any(match(resolved + ext, to) or fnmatch_dir(resolved + ext, to) for ext in JS_EXT + (".py", "/__init__.py"))


def fnmatch_dir(path, globs):
    return any(g.endswith("/*") and (path == g[:-2] or path.startswith(g[:-1])) for g in globs)


def scan_lines(rules, path, lines, files=None):
    """Hits for one file. lines: [(lineno, text)]. files: the tracked paths, to resolve absolute imports."""
    hits = []
    for rule in rules:
        if rule["rx"] and scoped(rule, path, SOURCE):
            hits += [Hit(rule["id"], path, n, f"banned pattern: {t.strip()[:80]}", rule["fix"]) for n, t in lines if rule["rx"].search(t)]
        if isinstance(rule.get("boundary"), dict) and match(path, rule["boundary"].get("from") or []) and not match(path, rule.get("except") or []):
            hits += [Hit(rule["id"], path, n, f"import of {spec} crosses a banned boundary", rule["fix"])
                     for n, t in lines for spec, resolved in imports(path, t) if crosses(rule, spec, locate(path, resolved, files))]
    return hits


def check(root, cfg, base):
    """Hits on the changed lines. Returns (blocked, lines) for aldente ci."""
    rules, bad = load(cfg)
    lines = [f"GATE rules/config FAIL | WHAT {b} | WHERE aldente.toml | FIX a human fixes the rule (aldente.toml is protected)" for b in bad]
    if not rules:
        return bool(bad), lines
    files, _ = gitdiff.collect(root, base)
    today = checks.datetime.date.today().isoformat()
    allow = {k for k, v in (cfg.get("allow") or {}).items() if str(v.get("until", "9999")) >= today}
    tracked = set(gitdiff.git(root, "ls-files").splitlines()) | {f.path for f in files}
    hits = [h for f in files if f.status != "deleted" for h in scan_lines(rules, f.path, getattr(f, "new_lines", f.added), tracked)]
    blocked = bool(bad)
    for h in hits:
        ok = f"{h.rule}:{h.path}" in allow
        blocked |= not ok
        lines.append(f"GATE rules/{h.rule} {'ALLOWED' if ok else 'FAIL'} | WHAT {h.what} | WHERE {h.path}:{h.line} | FIX {h.fix}"
                     " | NOT disabling or narrowing the rule (aldente.toml is human-only), or hiding the pattern")
    return blocked, lines


def everywhere(root, cfg):
    """Every existing occurrence, per rule: the clean-up list after a new rule lands. Advisory."""
    rules, bad = load(cfg)
    for b in bad:
        print(f"WARN {b}")
    counts = {r["id"]: 0 for r in rules}
    tracked = gitdiff.git(root, "ls-files").splitlines()
    for p in tracked:
        try:
            text = (Path(root) / p).read_text(errors="ignore")
        except OSError:
            continue
        for h in scan_lines(rules, p, list(enumerate(text.split("\n"), 1)), set(tracked)):
            counts[h.rule] += 1
            print(f"  {h.rule}  {h.path}:{h.line}  {h.what}")
    for rid, n in counts.items():
        print(f"{rid}: {n} existing occurrence(s){' to clean up' if n else ''}")
    return 0
