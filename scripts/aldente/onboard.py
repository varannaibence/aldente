"""`aldente onboard`: what the pack would set up in a repo, from the code itself. It changes nothing: commands,
the import boundaries the code already keeps (as [[rule]] tables), a repo map the person may commit as AGENTS.md,
web app settings, routes for scenarios, hotspots, and a note when the default branch has no required status check."""
import json
import re
import shutil
import subprocess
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


TOOLCHAIN_FILES = (".tool-versions", "mise.toml", ".nvmrc", ".python-version", ".ruby-version", "rust-toolchain.toml", "devbox.json", "flake.nix")
ECOSYSTEM_FILES = ("package.json", "pyproject.toml", "setup.py", "requirements.txt", "Cargo.toml", "go.mod", "Gemfile", "pom.xml", "build.gradle")
NUMERIC_VERSION = re.compile(r"^v?\d+(?:\.\d+){0,2}(?:[+-][\w.]+)?$")


def pinned_file(root, name):
    path = root / name
    if not path.exists():
        return False
    if name in ("mise.toml", "devbox.json", "flake.nix"):
        return True
    text = path.read_text(errors="ignore").strip()
    if name == ".tool-versions":
        versions = (line.split("#", 1)[0].split() for line in text.splitlines())
        return any(len(parts) == 2 and NUMERIC_VERSION.fullmatch(parts[1]) for parts in versions)
    if name == "rust-toolchain.toml":
        m = re.search(r'^[ \t]*channel[ \t]*=[ \t]*["\']([^"\']+)', text, re.M)
        return bool(m and NUMERIC_VERSION.match(m.group(1)))
    if name == ".python-version":
        first = next((line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")), "")
        return bool(NUMERIC_VERSION.fullmatch(first))
    first = text.splitlines()[0].strip() if text else ""
    return bool(NUMERIC_VERSION.match(first))


_GO_DECIMAL = r"(?:0|[1-9][0-9]*)"
GO_TOOLCHAIN = re.compile(rf"^[ \t]*toolchain[ \t]+go1\.{_GO_DECIMAL}(?:\.{_GO_DECIMAL}|[a-z]+(?:{_GO_DECIMAL})?)(?:-[^\s/\\]+)?[ \t]*(?://[^\r\n]*)?\r?$", re.M)


def manifest_pins(root):
    out = []
    try:
        package = json.loads((root / "package.json").read_text()) if (root / "package.json").exists() else {}
    except (OSError, json.JSONDecodeError):
        package = {}
    if re.search(r"@\d+\.\d+\.\d+(?:\+|$)", str(package.get("packageManager") or "")):
        out.append("package.json packageManager")
    try:
        go = (root / "go.mod").read_text(errors="ignore") if (root / "go.mod").exists() else ""
    except OSError:
        go = ""
    if GO_TOOLCHAIN.search(go):
        out.append("go.mod toolchain")
    return out


def toolchain_note(root):
    found = [name for name in TOOLCHAIN_FILES if pinned_file(root, name)] + manifest_pins(root)
    if found:
        return "toolchain: pinned by " + ", ".join(found) + "; use the same runtime locally and in CI"
    if any((root / name).exists() for name in ECOSYSTEM_FILES):
        return "WARN toolchain: no runtime or package-manager pin found; add one of " + ", ".join(TOOLCHAIN_FILES[:6]) + " and use it locally and in CI"
    return "toolchain: no ecosystem manifest found"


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


def repo_map(root, cfg, files):
    found = [rule_text(a, b, n, files).rstrip() for a, b, n in boundaries(root, files)]
    lines = ["aldente ci", "boundaries:"]
    for block in found or ["(none)"]:
        lines.extend(block.splitlines())
    lines.append("protected: " + ", ".join(cfg["paths"]["protected"]))
    pause = [p for p in (cfg.get("pause") or {}).get("always") or [] if p]
    lines.append("pause: " + (", ".join(pause) if pause else "(none)"))
    skills = "Run `aldente context` before editing. Load other skills by name or read them with `aldente context <skill>`."
    lines.append(skills)
    if len(lines) > 100:
        lines = lines[:99] + [skills]
    return "\n".join(lines)


def _gh(root, *args):
    try:
        return subprocess.run(["gh", *args], cwd=root, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _json(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def _required(checks):
    named = list(checks.get("contexts") or [])
    named += [c.get("context") for c in checks.get("checks") or [] if isinstance(c, dict)]
    return [c for c in named if c]


def _ruleset_checks(root, owner, branch):
    """Status checks that repository rulesets require on branch. Rulesets replace classic branch protection."""
    api = _gh(root, "api", f"repos/{owner}/rules/branches/{branch}")
    found = _json(api.stdout) if api and api.returncode == 0 else []
    rules = [r for r in found if isinstance(r, dict) and r.get("type") == "required_status_checks"] if isinstance(found, list) else []
    return [c["context"] for r in rules for c in (r.get("parameters") or {}).get("required_status_checks") or [] if isinstance(c, dict) and c.get("context")]


def _protection_line(branch, api, ruleset=()):
    """What classic protection plus rulesets require on branch, a warning when nothing is, or a skip. Only GitHub's
    "Branch not protected" means unprotected: a bare 404 is also what a token without admin rights gets."""
    classic = _required(_json(api.stdout).get("required_status_checks") or {}) if api and api.returncode == 0 else []
    names = classic + [n for n in ruleset if n not in classic]
    if names:
        return f"branch protection: {branch} requires {', '.join(names)}"
    if api is None or (api.returncode != 0 and "Branch not protected" not in api.stdout + api.stderr):
        return "branch protection: skipped (could not read branch protection)"
    if api.returncode != 0:
        return f"WARN branch protection: {branch} has no branch protection and no required status check."
    return f"WARN branch protection: {branch} has no required status check."


def protection_note(root):
    if not shutil.which("gh"):
        return "branch protection: skipped (gh not on PATH)"
    if not gitdiff.git(root, "remote", "get-url", "origin", check=False).strip():
        return "branch protection: skipped (no origin remote)"
    view = _gh(root, "repo", "view", "--json", "nameWithOwner,defaultBranchRef")
    info = _json(view.stdout) if view and view.returncode == 0 else {}
    owner = info.get("nameWithOwner") or ""
    branch = (info.get("defaultBranchRef") or {}).get("name") or ""
    if not owner or not branch:
        return "branch protection: skipped (gh repo view failed)"
    return _protection_line(branch, _gh(root, "api", f"repos/{owner}/branches/{branch}/protection"), _ruleset_checks(root, owner, branch))


def run(root, cfg):
    root = Path(root)
    files = [p for p in gitdiff.git(root, "ls-files").splitlines() if p.endswith(CODE)]
    print(commands(root, cfg))
    print(toolchain_note(root))
    print("boundaries the code already keeps (paste the ones you agree with into aldente.toml):")
    for a, b, n in boundaries(root, files):
        print(rule_text(a, b, n, files))
    ui = detect_ui(root)
    print(f"web app: {'yes' if ui else 'no'}" + (": set [qa] serve (with {port}) and url, then `aldente qa new` for: " + ", ".join(routes(root, files) or ["/"]) if ui else ""))
    print("hotspots: run `aldente quality --all`; old rule occurrences: `aldente rules --all`")
    print("then: aldente init, aldente init --hooks, aldente ci on the untouched base (aldente-onboard OB1-OB8)")
    print("repo map (copy into AGENTS.md if you want it; this command does not write the file):")
    print(repo_map(root, cfg, files))
    print(protection_note(root))
    return 0
