import json
import re
import sys
from pathlib import Path

import checks
import gitdiff
from config import DEFAULTS, match

DATA = Path(__file__).resolve().parents[2] / "data"
EXT = {"text": {"md", "mdx", "txt", "rst", "adoc", "json", "yml", "yaml", "po", "strings", "xliff"}}
CODE_TEXT_EXT = {"ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "go", "rb", "kt", "swift", "dart", "vue", "svelte", "html", "astro"}
STRING = re.compile(r"""(["'`])((?:\\.|(?!\1).){3,})\1""")
JSX_TEXT = re.compile(r">([^<>{}]{3,})<")
HU_ONLY = re.compile(r"[őűŐŰ]")
MD_EXT = {"md", "mdx"}
INLINE_CODE = re.compile(r"`[^`\n]+`")
HU_ANY = re.compile(r"[áéíóöőúüű]", re.I)
HU_PATH = re.compile(r"(^|[/._-])hu([/._-]|$)", re.I)


def ext(path):
    return path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""


def load(kind):
    out = []
    for p in json.loads((DATA / f"slop-{kind}.json").read_text())["patterns"]:
        out.append({**p, "rx": re.compile(p["regex"], re.I | re.M)})
    return out


def markdown(lines):
    """Markdown without code: fenced blocks and inline code spans are quoted examples, not the writer's prose."""
    out, fenced = [], False
    for n, t in lines:
        if t.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if not fenced:
            out.append((n, INLINE_CODE.sub("", t)))
    return out


def prose(path, lines):
    """For code files keep only string literals and JSX text; for Markdown and replies drop code. Line numbers stay."""
    if ext(path) in MD_EXT or path == "<reply>":
        return markdown(lines)
    if ext(path) not in CODE_TEXT_EXT:
        return lines
    out = []
    for n, t in lines:
        parts = [m.group(2) for m in STRING.finditer(t)] + [m.group(1) for m in JSX_TEXT.finditer(t)]
        parts = [p for p in parts if " " in p.strip()]
        if parts:
            out.append((n, " | ".join(parts)))
    return out


def applies(p, kind, path, text):
    if p.get("paths") and not match(path, p["paths"]):
        return False
    if p.get("skip_tests") and (match(path, DEFAULTS["paths"]["tests"]) or ".stories." in path):
        return False
    if p.get("lang") == "hu" and not (HU_PATH.search(path) or HU_ONLY.search(text) or len(HU_ANY.findall(text)) >= 3):
        return False
    return True


def scan(kind, path, lines, patterns=None):
    """lines: [(lineno, text)]. Returns [(id, path, line, message, fix, block)]."""
    patterns = patterns or load(kind)
    if kind == "text":
        lines = prose(path, lines)
    blob = "\n".join(t for _, t in lines)
    found = []
    for p in patterns:
        if not applies(p, kind, path, blob):
            continue
        need = p.get("min_count", 1)
        if kind == "text" and need > 1:
            para, count, first = [], 0, None
            for n, t in lines + [(None, "")]:
                if t.strip():
                    hits = len(p["rx"].findall(t))
                    count += hits
                    first = first or (n if hits else None)
                    continue
                if count >= need:
                    found.append((p["id"], path, first, f"{p['message']} ({count}x in one paragraph)", p["fix"], p.get("block", False)))
                count, first = 0, None
            continue
        hits = [(n, m.group(0)) for n, t in lines for m in [p["rx"].search(t)] if m]
        if need > 1:
            if len(hits) >= need:
                found.append((p["id"], path, hits[0][0], f"{p['message']} ({len(hits)}x)", p["fix"], p.get("block", False)))
        else:
            found += [(p["id"], path, n, f"{p['message']}: {h.strip()[:60]}", p["fix"], p.get("block", False)) for n, h in hits]
    return found


def render(f, allowed=False):
    pid, path, line, message, fix, block = f
    label = "ALLOWED" if allowed else "FAIL" if block else "WARN"
    return f"GATE slop/{pid} {label} | WHAT {message} | WHERE {path}:{line} | FIX {fix}"


def run(root, cfg, kinds, paths, strict, base):
    found = []
    for kind in kinds:
        patterns = load(kind)
        if paths == ["-"]:
            found += scan(kind, "<stdin>", list(enumerate(sys.stdin.read().split("\n"), 1)), patterns)
            continue
        if paths:
            targets = [p for a in paths for p in ([Path(a)] if Path(a).is_file() else Path(a).rglob("*")) if p.is_file()]
            for p in targets:
                ok = ext(p.name) in EXT[kind] or (kind == "text" and ext(p.name) in CODE_TEXT_EXT)
                if ok and "node_modules" not in p.parts:
                    found += scan(kind, p.as_posix(), list(enumerate(p.read_text(errors="ignore").split("\n"), 1)), patterns)
            continue
        files, _ = gitdiff.collect(root, base)
        for f in files:
            e = ext(f.path)
            if f.status != "deleted" and (e in EXT[kind] or (kind == "text" and e in CODE_TEXT_EXT)):
                found += scan(kind, f.path, getattr(f, "new_lines", f.added), patterns)
    allow = {k for k, v in (cfg.get("allow") or {}).items() if str(v.get("until", "9999")) >= checks.datetime.date.today().isoformat()}
    blocked = warned = 0
    for f in found:
        ok = f"{f[0]}:{f[1]}" in allow
        print(render(f, ok))
        if not ok:
            blocked += f[5]
            warned += not f[5]
    print(f"{'FAIL' if blocked or (strict and warned) else 'PASS'} slop: {blocked} blocking, {warned} advisory in {', '.join(kinds)}")
    return 1 if blocked or (strict and warned) else 0
