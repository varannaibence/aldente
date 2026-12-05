"""aldente: guard, ci, route, hooks and init for the aldente skill pack. Python 3.11+, stdlib only."""
import argparse
import json
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("aldente needs Python 3.11+ (tomllib)")

import checks
import ci
import cicd
import patterns as P
import afk
import afk_loop
import arena
import nitpick
import qa
import quality
import rules
import seed
import slop
import ui_audit
import config
import gitdiff
import feature_loop
import debug_bisect
import hooks
import project_context
import llm_evals
import onboard
import owner
import perf
import release
import security
import lessons
import metrics
import init

PACK = Path(__file__).resolve().parents[2]
SKILLS = PACK / "skills"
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
    skip = lambda p: P.omitted_from_size(p) or config.match(p, cfg["paths"].get("ignore", []))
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


def _guard(a, root, cfg, base):
    if a.diff:
        findings = checks.scan(gitdiff.drop_moved(gitdiff.parse(Path(a.diff).read_text())), cfg, a.proof)
        print("\n".join(checks.render(f) for f in findings) or "PASS guard")
        return 1 if any(f.sev == "block" for f in findings) else 0
    blocked, lines, _ = ci.guard(root, cfg, base, a.proof)
    print("\n".join(lines) or "PASS guard")
    return 1 if blocked else 0


def _ci(a, root, cfg, base):
    if not cfg.get("_error") and a.only and a.only not in ("guard", "quality", "rules", "ui") and a.only not in cfg["commands"]:
        print(f"aldente ci: no command named '{a.only}'. Known: guard, quality, rules, ui, {', '.join(cfg['commands']) or '(none)'}. Copy the reproduce: command from the GATE line.")
        return 2
    return ci.run(root, cfg, base, ci.Selection(a.only, a.fast and not a.only), a.proof)


def _slop(a, root, cfg, base):
    return slop.run(root, cfg, ["text"], a.paths, a.strict, base)


def _afk(a, root, cfg, base):
    actions = {
        "scout": lambda: afk.scout(root, cfg, base),
        "log": lambda: afk.log(root, a.fields),
        "report": lambda: afk.report(root, a.fields[0] if a.fields else None),
        "run": lambda: afk_loop.run(root, cfg, a),
    }
    return actions[a.action]()


def _rules(a, root, cfg, base):
    if a.all:
        return rules.everywhere(root, cfg)
    blocked, lines = rules.check(root, cfg, base)
    print("\n".join(lines) or "PASS rules")
    return 1 if blocked else 0


def _lesson(a, root, cfg, base):
    """A correction the person made, kept open until a mechanical check makes the mistake fail."""
    actions = {
        "add": lambda: lessons.add(root, " ".join(a.text), a.where or ""),
        "list": lambda: lessons.listing(root, a.all),
        "close": lambda: lessons.close(root, cfg, (a.text or [""])[0], a.by or ""),
    }
    return actions[a.action]()


def _qa(a, root, cfg, base):
    """Hidden user scenarios and a QA pass over the running app, outside the afk loop."""
    if a.action == "new":
        return qa.new(root, cfg, " ".join(a.title) or "untitled scenario")
    if a.action == "list":
        return qa.listing(root, cfg)
    return qa.run_once(root, cfg, a, afk_loop.BRIEFS)


def _hook(a):
    try:
        event = json.loads(sys.stdin.read() or "{}", strict=False)
        cwd = Path(event.get("cwd") or Path.cwd())
    except (ValueError, TypeError, AttributeError) as e:
        print(f"aldente hook: invalid event ({e})", file=sys.stderr)
        return 0
    if not cwd.is_dir():
        print(f"aldente hook: working directory does not exist: {cwd}", file=sys.stderr)
        return 0
    top = gitdiff.git(cwd, "rev-parse", "--show-toplevel", check=False).strip()
    if not top and a.event in ("session-start", "prompt"):
        return 0
    root = Path(top) if top else cwd
    cfg = config.load(root, infer=False)
    if a.event == "session-start":
        return hooks.session_start(root, cfg, SKILLS / "aldente" / "SKILL.md")
    if a.event == "prompt":
        return hooks.prompt(event, root, cfg, SKILLS / "aldente" / "SKILL.md")
    return (hooks.pre_tool if a.event == "pre-tool" else hooks.stop)(event, root, cfg)


BASE = [("--base", {})]
PROOF = [("--proof", {"default": "", "help": "extra text with Proof:/Justification: lines"})]
COMMANDS = {
    "context": ("show repository context and a skill's instructions for any coding agent",
                lambda a, r, c, b: project_context.show(r, c, SKILLS / a.skill / "SKILL.md"),
                [("skill", {"nargs": "?", "default": "aldente", "choices": sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))})]),
    "guard": ("scan the diff for cheats and bloat", _guard, BASE + PROOF + [("--diff", {"help": "scan a unified diff file instead of git"})]),
    "ci": ("guard, quality, then the project commands, fail-fast", _ci, BASE + PROOF + [("--only", {}), ("--fast", {"action": "store_true", "help": "guard, quality, lint and typecheck only"})]),
    "route": ("size the change and list stages and risk checks", lambda a, r, c, b: route(r, c, b), BASE),
    "quality": ("function length, nesting, params, branches, duplication; blocks only new or worse", lambda a, r, c, b: quality.run(r, c, b, a.all), BASE + [("--all", {"action": "store_true", "help": "report hotspots in every tracked file (advisory)"})]),
    "slop": ("find AI-sounding prose and invented proof in copy, docs and UI strings", _slop, BASE + [("paths", {"nargs": "*", "help": "files or dirs; '-' reads stdin; none = changed lines"}), ("--strict", {"action": "store_true", "help": "exit 1 on any finding"})]),
    "ui": ("render pages in Chromium and audit UI and UX: contrast, targets, focus, clipping, tokens, template tells", lambda a, r, c, b: ui_audit.run(r, c, ui_audit.Request(a.urls, a.viewports or "", a.snapshot or [], a.save or "", a.strict, a.monkey, a.seed or [])),
           [("urls", {"nargs": "*", "help": "pages to render; default [ui] urls"}), ("--viewports", {"help": "e.g. 1440x900,390x844"}), ("--snapshot", {"action": "append", "help": "audit a saved snapshot instead of rendering"}),
            ("--save", {"help": "write the rendered snapshot JSON here"}), ("--strict", {"action": "store_true", "help": "exit 1 on advisory findings too"}),
            ("--monkey", {"type": int, "default": 0, "help": "instead: this many seeded random actions on a local app, stop at the first error"}), ("--seed", {"type": int, "action": "append", "help": "monkey seed to replay (repeatable)"})]),
    "rules": ("the project's own [[rule]] bans and import boundaries on changed lines; --all lists old occurrences", _rules, BASE + [("--all", {"action": "store_true"})]),
    "lesson": ("log a correction, and close it only with a rule, test, type or API change", _lesson,
               [("action", {"choices": ["add", "list", "close"]}), ("text", {"nargs": "*", "help": "add: what went wrong; close: the lesson id"}),
                ("--where", {"help": "add: file:line of the mistake"}), ("--by", {"help": "close: rule:<id>, test:<path>, type:<path>, api:<path> or prose:<path>"}),
                ("--all", {"action": "store_true", "help": "list: closed ones too"})]),
    "seed": ("roll random creative axes that avoid recent picks", lambda a, r, c, b: seed.main(a.kind, a.keep, a.only, a.no_log, a.moves, a.record), [("kind", {"nargs": "?", "default": "idea"}), ("--keep", {"action": "append", "help": "axis=value to hold fixed"}), ("--only", {"help": "reroll just this axis"}), ("--no-log", {"action": "store_true"}), ("--moves", {"action": "store_true"}), ("--record", {"help": "record the main move of an answer you showed"})]),
    "afk": ("unattended improvement run", _afk, BASE + afk_loop.ARGS + [("action", {"choices": ["run", "scout", "log", "report"]}), ("fields", {"nargs": "*", "help": "log: status=... what=... why=... sha=...; report: [date]"})]),
    "loop": ("build one feature on its own: planner, then build, check, QA and review per step on loop/<slug>", lambda a, r, c, b: feature_loop.run(r, c, a), feature_loop.ARGS),
    "bisect": ("the first commit where a command fails, in a throwaway worktree", lambda a, r, c, b: debug_bisect.run(r, a.cmd, a.good, a.bad, a.with_ or []),
               [("cmd", {"help": "a command that fails now, e.g. the failing test"}), ("--good", {"help": "a commit where it passed; default: walk back"}),
                ("--bad", {"default": "HEAD"}), ("--with", {"dest": "with_", "action": "append", "help": "file to carry into every commit (a new test)"})]),
    "changelog": ("commits since the last tag, grouped, with the next semver version", lambda a, r, c, b: release.run(r, a.since), [("--since", {})]),
    "eval": ("an LLM feature's golden cases: deterministic checks, a calibrated judge, no regressions", lambda a, r, c, b: llm_evals.run(r, c, a.suite, a.record),
             [("suite", {"help": "a .jsonl file of cases"}), ("--record", {"action": "store_true", "help": "save which cases pass as the baseline (human)"})]),
    "security": ("gitleaks, osv-scanner and semgrep on what is new since the base", lambda a, r, c, b: security.run(r, c, b, a.require),
                 BASE + [("--require", {"action": "store_true", "help": "a missing scanner fails instead of skipping"})]),
    "perf": ("each [perf.<name>] metric against its budget and the recorded baseline", lambda a, r, c, b: perf.run(r, c, a.record),
             [("--record", {"action": "store_true", "help": "write the current values as the baseline (human)"})]),
    "cicd": ("audit GitHub Actions workflows for slop and holes, or --print a lean one for this repo", lambda a, r, c, b: cicd.run(r, a.print),
             [("--print", {"action": "store_true", "help": "print a lean ci.yml for this repo instead"})]),
    "onboard": ("what aldente would set up in this repo, read from the code; changes nothing", lambda a, r, c, b: onboard.run(r, c), []),
    "own": ("check the owner brief (.aldente/owner.toml), including optional user journeys",
            lambda a, r, c, b: owner.run(r), []),
    "metrics": ("revert rate, commits over 200 lines, and mixed dependency commits in a git range",
                lambda a, r, c, b: metrics.run(r, a.range or f"{b}..HEAD"),
                BASE + [("range", {"nargs": "?", "help": "git revision range; default <base>..HEAD"})]),
    "arena": ("arena helpers", lambda a, r, c, b: arena.tally(a.dir), [("action", {"choices": ["tally"]}), ("dir", {})]),
    "nitpick": ("nitpick helpers", lambda a, r, c, b: nitpick.check(a.report), [("action", {"choices": ["check"]}), ("report", {})]),
    "qa": ("hidden user scenarios and a QA agent that tests the running app like a person", _qa,
           [("action", {"choices": ["new", "list", "run"]}), ("title", {"nargs": "*", "help": "new: the scenario title"}), ("--qa", {"help": "QA agent command"}),
            ("--timeout", {"type": int, "default": 1800})]),
    "hook": ("harness hooks (JSON on stdin)", _hook, [("event", {"choices": ["pre-tool", "stop", "session-start", "prompt"]})]),
    "init": ("write an inferred aldente.toml, or print hook settings", lambda a, r, c, b: init.print_hooks() if a.hooks else init.write(r), [("--hooks", {"action": "store_true"})]),
}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aldente")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, (help_text, handler, args) in COMMANDS.items():
        p = sub.add_parser(name, help=help_text)
        for flag, opts in args:
            p.add_argument(flag, **opts)
        p.set_defaults(handler=handler)
    a = ap.parse_args(argv)
    if a.cmd == "hook":
        return a.handler(a)
    root = root_dir()
    cfg = config.load(root)
    if cfg.get("_error") and a.cmd not in ("context", "ci"):
        print(f"WARN {cfg['_error']}", file=sys.stderr)
    return a.handler(a, root, cfg, getattr(a, "base", None) or cfg["project"]["base"])


if __name__ == "__main__":
    sys.exit(main())
