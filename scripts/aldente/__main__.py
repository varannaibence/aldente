"""aldente: guard, ci, route, hooks and init for the aldente skill pack. Python 3.11+, stdlib only."""
import argparse
import json
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("aldente needs Python 3.11+ (tomllib)")

import checks
import ci
import patterns as P
import afk
import arena
import nitpick
import seed
import slop
import config
import gitdiff
import hooks
import init

PACK = Path(__file__).resolve().parents[2]
UI = (".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".sass", ".less", ".html", ".astro", ".swift", ".dart", ".erb", ".jinja", ".j2", ".twig", ".blade.php", ".xaml")
UI_PATH = ("/res/layout", "/views/", "/screens/", "/components/", "/ui/", "Compose", "Screen.kt", "View.kt", "Activity.kt")
RISK = {
    "dependency manifest": (("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "Gemfile", "requirements"), "add a Decided: line per new dependency; run osv-scanner"),
    "auth": (("auth", "session", "permission", "policy", "rbac", "acl"), "add a test proving an unauthorized caller is denied"),
    "migration": (("migration", "migrate", "schema."), "run the migration forward, back, forward on seeded data"),
    "ci or test config": (("workflows/", ".gitlab-ci", "conftest", "jest.config", "vitest.config", "playwright.config"), "add Justification: and get human review"),
}


def root_dir():
    top = gitdiff.git(Path.cwd(), "rev-parse", "--show-toplevel", check=False).strip()
    return Path(top) if top else Path.cwd()


def route(root, cfg, base):
    files, _ = gitdiff.collect(root, base)
    skip = lambda p: P.LOCKFILE.search(p) or "-snapshots/" in p or "__snapshots__/" in p or config.match(p, cfg["paths"].get("ignore", []))
    counted = [f for f in files if not skip(f.path)]
    lines = sum(len(f.new_lines) + len(f.removed) for f in counted)
    paths = [f.path for f in files]
    added = {f.path for f in counted if f.status == "added"}
    existing = {p.rsplit("/", 1)[0] for p in gitdiff.git(root, "ls-files", check=False).splitlines() if "/" in p and p not in added}
    source = lambda p: p.rsplit(".", 1)[-1] in P.CODE_EXT and not config.match(p, cfg["paths"]["tests"])
    new_dirs = {p.rsplit("/", 1)[0] for p in added if "/" in p and source(p)} - existing
    ui = any(p.endswith(UI) or any(u in "/" + p for u in UI_PATH) for p in paths)
    size = "TINY" if lines <= 30 and len(counted) <= 2 else "LARGE" if lines > 400 or new_dirs else "NORMAL"
    stages = {"TINY": "Build, Done", "NORMAL": "Spec, Prove, Build, Review, Done", "LARGE": "Spec, Prove, Build, Review (+ security and architecture lenses), mutation on changed lines, Done"}[size]
    if ui:
        stages = stages.replace(", Done", ", UI, Done")
    print(f"SIZE {size} ({lines} changed lines, {len(counted)} files{', new module ' + ', '.join(sorted(new_dirs)) if new_dirs else ''}; lockfiles and snapshots not counted)")
    print(f"STAGES {stages}")
    if ui:
        print("UI touched: run aldente-ui-tester for the changed screens")
    for name, (needles, action) in RISK.items():
        hit = [p for p in paths if any(n in p.lower() for n in needles)]
        if hit:
            print(f"RISK {name} ({', '.join(hit[:3])}): {action}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aldente")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("guard", help="scan the diff for cheats and bloat")
    g.add_argument("--base")
    g.add_argument("--diff", help="scan a unified diff file instead of git")
    g.add_argument("--proof", default="", help="extra text with Proof:/Justification: lines")
    c = sub.add_parser("ci", help="guard, then the project commands, fail-fast")
    c.add_argument("--base")
    c.add_argument("--only")
    c.add_argument("--fast", action="store_true", help="guard, lint and typecheck only")
    c.add_argument("--proof", default="", help="extra text with Proof:/Justification: lines")
    r = sub.add_parser("route", help="size the change and list stages and risk checks")
    r.add_argument("--base")
    h = sub.add_parser("hook", help="harness hooks (JSON on stdin)")
    h.add_argument("event", choices=["pre-tool", "stop", "session-start"])
    sl = sub.add_parser("slop", help="find AI-looking UI and text patterns (advisory unless --strict)")
    sl.add_argument("paths", nargs="*", help="files or dirs; '-' reads text from stdin; none = changed lines")
    sl.add_argument("--ui", action="store_true")
    sl.add_argument("--text", action="store_true")
    sl.add_argument("--strict", action="store_true", help="exit 1 on any finding")
    sl.add_argument("--base")
    sd = sub.add_parser("seed", help="roll random creative axes that avoid recent picks")
    sd.add_argument("kind", nargs="?", default="idea")
    sd.add_argument("--keep", action="append", help="axis=value to hold fixed")
    sd.add_argument("--only", help="reroll just this axis")
    sd.add_argument("--no-log", action="store_true")
    sd.add_argument("--moves", action="store_true", help="list recently recorded creative moves")
    sd.add_argument("--record", help="record the main move of an answer you showed")
    af = sub.add_parser("afk", help="unattended run helpers")
    af.add_argument("action", choices=["scout", "log", "report"])
    af.add_argument("fields", nargs="*", help="log: status=kept|reverted|parked|dropped what=... why=... sha=...; report: [date]")
    ar = sub.add_parser("arena", help="arena helpers")
    ar.add_argument("action", choices=["tally"])
    ar.add_argument("dir")
    nk = sub.add_parser("nitpick", help="nitpick helpers")
    nk.add_argument("action", choices=["check"])
    nk.add_argument("report")
    i = sub.add_parser("init", help="write an inferred aldente.toml, or print hook settings")
    i.add_argument("--hooks", action="store_true")
    a = ap.parse_args(argv)

    root = root_dir()
    cfg = config.load(root)
    base = getattr(a, "base", None) or cfg["project"]["base"]
    if a.cmd == "guard":
        if a.diff:
            files = gitdiff.drop_moved(gitdiff.parse(Path(a.diff).read_text()))
            findings = checks.scan(files, cfg, a.proof)
            for f in findings:
                print(checks.render(f))
            return 1 if any(f.sev == "block" for f in findings) else 0
        blocked, lines, _ = ci.guard(root, cfg, base, a.proof)
        print("\n".join(lines) or "PASS guard")
        return 1 if blocked else 0
    if cfg.get("_error"):
        print(f"WARN {cfg['_error']}", file=sys.stderr)
    if a.cmd == "ci":
        if a.only and a.only != "guard" and a.only not in cfg["commands"]:
            print(f"aldente ci: no command named '{a.only}'. Known: guard, {', '.join(cfg['commands']) or '(none)'}. Copy the reproduce: command from the GATE line.")
            return 2
        return ci.run(root, cfg, base, a.only, a.fast and not a.only, a.proof)
    if a.cmd == "slop":
        kinds = [k for k, on in (("ui", a.ui), ("text", a.text)) if on] or ["ui", "text"]
        return slop.run(root, cfg, kinds, a.paths, a.strict, base)
    if a.cmd == "seed":
        return seed.main(a.kind, a.keep, a.only, a.no_log, a.moves, a.record)
    if a.cmd == "afk":
        if a.action == "scout":
            return afk.scout(root, cfg, base)
        if a.action == "log":
            return afk.log(root, a.fields)
        return afk.report(root, a.fields[0] if a.fields else None)
    if a.cmd == "arena":
        return arena.tally(a.dir)
    if a.cmd == "nitpick":
        return nitpick.check(a.report)
    if a.cmd == "route":
        return route(root, cfg, base)
    if a.cmd == "hook":
        if a.event == "session-start":
            return hooks.session_start(PACK / "skills" / "aldente" / "SKILL.md")
        try:
            event = json.loads(sys.stdin.read() or "{}", strict=False)
        except ValueError as e:
            print(f"aldente hook: unreadable event JSON ({e}); skipping", file=sys.stderr)
            return 0
        root = Path(event.get("cwd") or root)
        top = gitdiff.git(root, "rev-parse", "--show-toplevel", check=False).strip()
        root = Path(top) if top else root
        cfg = config.load(root, infer=False)
        return (hooks.pre_tool if a.event == "pre-tool" else hooks.stop)(event, root, cfg)
    if a.cmd == "init":
        return init.print_hooks() if a.hooks else init.write(root)


if __name__ == "__main__":
    sys.exit(main())
