"""`aldente onboard`: what the pack would set up in a repo, from the code itself. It changes nothing: commands,
the import boundaries the code already keeps (as [[rule]] tables), web app settings, routes for scenarios, hotspots."""
import re
from collections import Counter
from pathlib import Path

import gitdiff
import rules
from config import infer_commands
from init import detect_ui

CODE = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue", ".svelte")
ROUTE = re.compile(r"""\bpath\s*[=:]\s*["'](/[^"']*)["']""")


def module(path):
    """A file's module: its folder, at most two levels deep (src/ui, app/db, scripts/aldente). Root files have none."""
    return "/".join(path.split("/")[:-1][:2])


def edges(root, files):
    """(from module, to module) -> import count, over every import that lands in a tracked file."""
    out, known = Counter(), set(files)
    for p in files:
        src = module(p)
        try:
            lines = (Path(root) / p).read_text(errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            for _, resolved in rules.imports(p, line):
                hit = rules.locate(p, resolved, known)
                dst = module(hit) if hit in known else module(hit + "/_") if hit and any(f.startswith(hit + "/") for f in known) else ""
                if src and dst and dst != src:
                    out[(src, dst)] += 1
    return out


def boundaries(root, files):
    """Module pairs where A imports B and B never imports A: keep it that way."""
    sizes = Counter(module(p) for p in files)
    e = edges(root, files)
    keep = [(a, b, n) for (a, b), n in e.items() if (b, a) not in e and sizes[a] >= 2 and sizes[b] >= 2]
    return sorted(keep, key=lambda x: -x[2])[:5]


def globs(mod, files):
    """mod/* unless another module sits inside it; then mod's own files, so the rule never covers the inner one."""
    nested = any(module(f).startswith(mod + "/") for f in files)
    return sorted(f for f in files if module(f) == mod) if nested else [mod + "/*"]


def routes(root, files):
    found = set()
    for p in files:
        m = re.match(r"^(?:src/)?(?:app|pages)/(.*?)(?:/?page|/?index)?\.(?:tsx|jsx|js|ts)$", p)
        if m and not m.group(1).startswith(("_", "api")):
            found.add("/" + re.sub(r"\[(\w+)\]", r":\1", m.group(1)))
        elif p.endswith((".tsx", ".jsx")):
            found |= set(ROUTE.findall((Path(root) / p).read_text(errors="ignore")))
    return sorted(found)[:10]


def commands(root, cfg):
    pinned = cfg.get("_found") and not cfg.get("_inferred") and cfg.get("commands")
    cmds = cfg["commands"] if pinned else infer_commands(root)
    where = "pinned in aldente.toml" if pinned else "inferred from the manifests"
    return f"commands ({where}): " + (", ".join(f'{k} "{v}"' for k, v in cmds.items()) or "none found; add them to [commands]")


def rule_text(a, b, n, files):
    rid = re.sub(r"[^a-z0-9]+", "-", f"{b}-not-{a}".lower()).strip("-")
    quote = lambda gs: "[" + ", ".join(f'"{g}"' for g in gs) + "]"
    return (f'[[rule]]\nid = "{rid}"\nboundary = {{ from = {quote(globs(b, files))}, to = {quote(globs(a, files))} }}\n'
            f'fix = "{b} does not import {a} today ({a} imports it {n}x); pass data in instead"\n')


def run(root, cfg):
    root = Path(root)
    files = [p for p in gitdiff.git(root, "ls-files").splitlines() if p.endswith(CODE)]
    print(commands(root, cfg))
    print("boundaries the code already keeps (paste the ones you agree with into aldente.toml):")
    for a, b, n in boundaries(root, files):
        print(rule_text(a, b, n, files))
    ui = detect_ui(root)
    print(f"web app: {'yes' if ui else 'no'}" + (": set [qa] serve (with {port}) and url, then `aldente qa new` for: " + ", ".join(routes(root, files) or ["/"]) if ui else ""))
    print("hotspots: run `aldente quality --all`; old rule occurrences: `aldente rules --all`")
    print("then: aldente init, aldente init --hooks, aldente ci on the untouched base (aldente-onboard OB1-OB8)")
    return 0
