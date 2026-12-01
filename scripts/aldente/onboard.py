"""`aldente onboard`: what the pack would set up in a repo, from the code itself. It changes nothing: commands,
the import boundaries the code already keeps (as [[rule]] tables), web app settings, routes for scenarios, hotspots."""
import re
from collections import Counter
from pathlib import Path

import gitdiff
import rules
from config import infer_commands
from init import detect_ui

ROOTS = ("src", "app", "lib", "packages", "apps", "server", "client")
CODE = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue", ".svelte")
ROUTE = re.compile(r"""\bpath\s*[=:]\s*["'](/[^"']*)["']""")


def module(path):
    parts = path.split("/")
    return "/".join(parts[:2]) if parts[0] in ROOTS and len(parts) >= 2 else parts[0] if len(parts) > 1 else ""


def edges(root, files):
    """(from module, to module) -> import count, over relative and resolvable imports."""
    out = Counter()
    for p in files:
        src = module(p)
        try:
            lines = (Path(root) / p).read_text(errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            for _, resolved in rules.imports(p, line):
                dst = module(resolved) if resolved else ""
                if src and dst and dst != src:
                    out[(src, dst)] += 1
    return out


def boundaries(root, files):
    """Module pairs where A imports B and B never imports A: keep it that way."""
    sizes = Counter(module(p) for p in files)
    e = edges(root, files)
    keep = [(a, b, n) for (a, b), n in e.items() if (b, a) not in e and sizes[a] >= 2 and sizes[b] >= 2]
    return sorted(keep, key=lambda x: -x[2])[:5]


def routes(root, files):
    found = set()
    for p in files:
        m = re.match(r"^(?:src/)?(?:app|pages)/(.*?)(?:/?page|/?index)?\.(?:tsx|jsx|js|ts)$", p)
        if m and not m.group(1).startswith(("_", "api")):
            found.add("/" + re.sub(r"\[(\w+)\]", r":\1", m.group(1)))
        elif p.endswith((".tsx", ".jsx")):
            found |= set(ROUTE.findall((Path(root) / p).read_text(errors="ignore")))
    return sorted(found)[:10]


def run(root):
    root = Path(root)
    files = [p for p in gitdiff.git(root, "ls-files").splitlines() if p.endswith(CODE)]
    cmds = infer_commands(root)
    print("commands: " + (", ".join(f'{k} "{v}"' for k, v in cmds.items()) or "none found; add them to [commands]"))
    print("boundaries the code already keeps (paste the ones you agree with into aldente.toml):")
    for a, b, n in boundaries(root, files):
        rid = re.sub(r"[^a-z0-9]+", "-", f"{b}-not-{a}".lower()).strip("-")
        print(f'[[rule]]\nid = "{rid}"\nboundary = {{ from = ["{b}/*"], to = ["{a}/*"] }}\nfix = "{b} does not import {a} today ({a} imports it {n}x); pass data in instead"\n')
    ui = detect_ui(root)
    print(f"web app: {'yes' if ui else 'no'}" + (": set [qa] serve (with {port}) and url, then `aldente qa new` for: " + ", ".join(routes(root, files) or ["/"]) if ui else ""))
    print("hotspots: run `aldente quality --all`; old rule occurrences: `aldente rules --all`")
    print("then: aldente init, aldente init --hooks, aldente ci on the untouched base (aldente-onboard OB1-OB8)")
    return 0
