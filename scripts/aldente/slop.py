import json
import re
import sys
from pathlib import Path

import gitdiff

DATA = Path(__file__).resolve().parents[2] / "data"
EXT = {
    "ui": {"tsx", "jsx", "vue", "svelte", "html", "htm", "css", "scss", "sass", "less", "astro", "erb", "twig", "jinja", "j2"},
    "text": {"md", "mdx", "txt", "rst", "adoc", "json", "yml", "yaml", "po", "strings", "xliff", "html", "tsx", "jsx", "vue", "svelte"},
}


def load(kind):
    data = json.loads((DATA / f"slop-{kind}.json").read_text())
    out = []
    for p in data["patterns"]:
        flags = re.I if kind == "text" else 0
        out.append({**p, "rx": re.compile(p["regex"], flags | re.M)})
    return out


def scan(kind, path, lines, patterns=None):
    """lines: [(lineno, text)]. Returns [(id, path, line, message, fix)]."""
    patterns = patterns or load(kind)
    found = []
    for p in patterns:
        hits = [(n, m.group(0)) for n, t in lines for m in [p["rx"].search(t)] if m]
        if not hits:
            continue
        if p.get("min_count", 1) > 1:
            if len(hits) >= p["min_count"]:
                found.append((p["id"], path, hits[0][0], f"{p['message']} ({len(hits)}x)", p["fix"]))
        else:
            found += [(p["id"], path, n, f"{p['message']}: {h.strip()[:60]}", p["fix"]) for n, h in hits]
    return found


def render(f):
    pid, path, line, message, fix = f
    return f"GATE slop/{pid} WARN | WHAT {message} | WHERE {path}:{line} | FIX {fix}"


def run(root, cfg, kinds, paths, strict, base):
    found = []
    for kind in kinds:
        patterns = load(kind)
        if paths == ["-"]:
            text = sys.stdin.read()
            found += scan(kind, "<stdin>", list(enumerate(text.split("\n"), 1)), patterns)
            continue
        if paths:
            targets = [p for a in paths for p in ([Path(a)] if Path(a).is_file() else Path(a).rglob("*")) if p.is_file()]
            for p in targets:
                if p.suffix.lstrip(".").lower() in EXT[kind] and "node_modules" not in p.parts:
                    text = p.read_text(errors="ignore")
                    found += scan(kind, str(p), list(enumerate(text.split("\n"), 1)), patterns)
            continue
        files, _ = gitdiff.collect(root, base)
        for f in files:
            if f.status != "deleted" and f.path.rsplit(".", 1)[-1].lower() in EXT[kind]:
                found += scan(kind, f.path, getattr(f, "new_lines", f.added), patterns)
    for f in found:
        print(render(f))
    print(f"{'FAIL' if found and strict else 'PASS' if not found else 'WARN'} slop: {len(found)} finding(s) in {', '.join(kinds)}")
    return 1 if found and strict else 0
