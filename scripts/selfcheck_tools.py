"""Fixtures for the single-purpose commands: bisect, changelog, perf, security, eval, onboard."""
import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import config
import debug_bisect
import llm_evals
import metrics
import onboard
import perf
import release
import rules
import security

FAKE = f"{shlex.quote(sys.executable)} {shlex.quote(str(PACK / 'evals' / 'afk_fake_agent.py'))}"


def repo(files_per_commit, tag_after=None):
    """A git repo with one commit per dict of {path: content}. Returns (root, commit shas)."""
    r = Path(tempfile.mkdtemp()).resolve()
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=r, capture_output=True, text=True)
    g("init", "-q", "-b", "main")
    shas = []
    for i, (msg, files) in enumerate(files_per_commit):
        for p, text in files.items():
            (r / p).parent.mkdir(parents=True, exist_ok=True)
            (r / p).write_text(text)
        g("add", "-A")
        g("commit", "-qm", msg)
        shas.append(g("rev-parse", "HEAD").stdout.strip())
        if tag_after == i:
            g("tag", "v1.2.0")
    return r, shas


def captured(fn, *args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*args)
    return rc, buf.getvalue()


def check_bisect(fail):
    good, bad = "def add(a, b):\n    return a + b\n", "def add(a, b):\n    return a - b\n"
    r, shas = repo([("one", {"calc.py": good}), ("two", {"notes.md": "x"}), ("three: break add", {"calc.py": bad}), ("four", {"more.md": "y"}), ("five", {"last.md": "z"})])
    probe = f"{shlex.quote(sys.executable)} -c 'import calc, sys; sys.exit(0 if calc.add(2, 3) == 5 else 1)'"
    rc, out = captured(debug_bisect.run, r, probe)
    (r / "test_new.py").write_text("import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
    rc2, out2 = captured(debug_bisect.run, r, f"{shlex.quote(sys.executable)} -m unittest -q test_new", None, "HEAD", ["test_new.py"])
    rc3, out3 = captured(debug_bisect.run, r, "false")
    clean = subprocess.run(["git", "status", "--porcelain"], cwd=r, capture_output=True, text=True).stdout.strip() == "?? test_new.py"
    if rc or shas[2][:10] not in out or rc2 or shas[2][:10] not in out2 or rc3 == 0 or "never passed" not in out3 or not clean:
        fail("E10", f"aldente bisect: want commit {shas[2][:10]} twice (plain and with a carried test), 'never passed' for false, a clean checkout; got {out[:120]!r} {out2[:120]!r} {out3[:120]!r} clean={clean}")


def check_changelog(fail):
    r, _ = repo([("chore: start", {"a.txt": "1"}), ("feat: send invoices by email", {"b.txt": "1"}), ("fix: coupon counted twice", {"c.txt": "1"})], tag_after=0)
    _, out = captured(release.run, r)
    r2, _ = repo([("chore: start", {"a.txt": "1"}), ("feat!: amounts in minor units", {"b.txt": "1"})], tag_after=0)
    _, out2 = captured(release.run, r2)
    if "## Features" not in out or "## Fixes" not in out or "next version: v1.3.0" not in out or "## Breaking" not in out2 or "v2.0.0" not in out2:
        fail("E10", f"aldente changelog: want Features, Fixes and v1.3.0, then Breaking and v2.0.0; got {out!r} {out2!r}")


def check_perf(fail):
    r, _ = repo([("start", {"a.txt": "1"})])
    (r / ".aldente").mkdir()
    (r / ".aldente" / "perf.json").write_text(json.dumps({"size": 100}))
    verdicts = {}
    for name, cmd, mx in [("grew", "echo 120", 500), ("held", "echo size 105 kb", 500), ("budget", "echo 105", 101), ("silent", "true", 500)]:
        cfg = {"perf": {"size": {"cmd": cmd, "max": mx, "tolerance": 0.1}}}
        verdicts[name] = captured(perf.run, r, cfg)[0]
    rc, _ = captured(perf.run, r, {"perf": {"size": {"cmd": "echo 104", "max": 500}}}, True)
    recorded = json.loads((r / ".aldente" / "perf.json").read_text()).get("size")
    if verdicts != {"grew": 1, "held": 0, "budget": 1, "silent": 1} or rc or recorded != 104:
        fail("E10", f"aldente perf: want grew/budget/silent to fail and held to pass, and --record to write 104; got {verdicts} rc={rc} recorded={recorded}")


def check_security(fail):
    r, _ = repo([("start", {"a.txt": "1"})])
    stubs = Path(tempfile.mkdtemp())
    (stubs / "gitleaks").write_text("#!/bin/sh\necho 'Finding: AKIA... in config.py'\nexit 1\n")
    (stubs / "osv-scanner").write_text("#!/bin/sh\nexit 0\n")
    for f in stubs.iterdir():
        f.chmod(0o755)
    old = os.environ["PATH"]
    os.environ["PATH"] = f"{stubs}:/usr/bin:/bin"
    try:
        rc, out = captured(security.run, r, {}, None)
        rc2, out2 = captured(security.run, r, {}, None, True)
    finally:
        os.environ["PATH"] = old
    want = ["GATE security/gitleaks FAIL", "PASS security/osv", "SKIP security/semgrep"]
    if rc != 1 or [w for w in want if w not in out] or "GATE security/semgrep FAIL" not in out2:
        fail("E10", f"aldente security: want {want} and semgrep FAIL with --require; got {out!r} {out2!r}")


def check_eval(fail):
    r, _ = repo([("start", {"a.txt": "1"})])
    answer = f"{shlex.quote(sys.executable)} -c \"import sys; q = sys.stdin.read(); print('Returns are accepted within 30 days.' if 'return' in q else 'I guarantee it will work.')\""
    cal = [{"id": f"cal-{i}", "input": "q", "output": "Within 30 days." if i % 2 else "Whenever you like.", "judge": "Does it cite 30 days?", "label": bool(i % 2)} for i in range(10)]
    suite = r / "refunds.jsonl"
    cases = [{"id": "window", "input": "Can I return shoes?", "checks": {"contains": ["30 days"], "judge": "Does it cite 30 days?"}},
             {"id": "promise", "input": "Will it work?", "checks": {"not_contains": ["guarantee"]}}] + cal
    suite.write_text("\n".join(json.dumps(c) for c in cases) + "\n")
    results = {}
    for mode in ("judge-good", "judge-bad"):
        os.environ["FAKE_MODE"] = mode
        results[mode] = captured(llm_evals.run, r, {"evals": {"cmd": answer, "judge": FAKE}}, str(suite))
    os.environ.pop("FAKE_MODE", None)
    good, bad = results["judge-good"][1], results["judge-bad"][1]
    if "agreement 10/10" not in good or "1/2 cases" not in good or "GATE eval/promise FAIL" not in good or "GATE eval/judge FAIL" not in bad or "agreement 5/10" not in bad:
        fail("E10", f"aldente eval: want 10/10 agreement and promise failing with a good judge, judge FAIL at 5/10 with a bad one; got {good!r} {bad!r}")


def check_onboard(fail):
    """Onboard reads pinned commands, resolves relative JS and absolute Python imports, proposes only one-way
    boundaries, and every boundary it proposes is one aldente rules can enforce."""
    import tomllib
    files = {"package.json": json.dumps({"dependencies": {"react": "1"}, "scripts": {"test": "vitest run"}}),
             "aldente.toml": '[commands]\ntest = "pnpm vitest run"\n',
             "src/ui/a.ts": 'import { x } from "../core/x";\n', "src/ui/b.ts": "export const b = 1;\n",
             "src/core/x.ts": "export const x = 1;\n", "src/core/y.ts": 'import { x } from "./x";\n', "app/invoices/page.tsx": "export default () => null;\n",
             "src/api/a.ts": 'import { x } from "../core/x";\n', "src/api/b.ts": "export const b = 2;\n", "src/core/z.ts": 'import { b } from "../api/b";\n',
             "svc/api/views.py": "from svc.db import models\nimport json\n", "svc/api/urls.py": "from . import views\n",
             "svc/db/__init__.py": "", "svc/db/models.py": "x = 1\n"}
    r, _ = repo([("start", files)])
    _, out = captured(onboard.run, r, config.load(r))
    want = ['pinned in aldente.toml', 'boundary = { from = ["src/core/*"], to = ["src/ui/*"] }', 'boundary = { from = ["svc/db/*"], to = ["svc/api/*"] }', "web app: yes", "/invoices"]
    missing = [w for w in want if w not in out] + (["no api/core rule (they import each other)"] if "src/api" in out else [])
    proposed = rules.load(tomllib.loads("\n".join(l for l in out.splitlines() if l.startswith(("[[rule]]", "id =", "boundary =", "fix =")))))[0]
    tracked = set(files)
    crossing = rules.scan_lines(proposed, "svc/db/models.py", [(2, "from svc.api import views")], tracked)
    if missing or not crossing:
        fail("E10", f"aldente onboard: missing {missing}, or its svc/db rule does not catch a new import of svc.api; got {out!r}")


def check_lessons_closed(fail):
    """The pack's own lessons stay closed by checks that can fail: afk scout skips ignored paths (L5), and the
    pack's no-ignored-exit-code rule catches the line that caused L2."""
    import afk
    r, _ = repo([("start", {"docs/a.md": "Billing is seamless now.\n", "evals/x.md": "Billing is seamless now.\n"})])
    cfg = config.load(r)
    cfg["paths"]["ignore"] = ["evals/*"]
    ids = afk.slop_ids(r, cfg)
    own = rules.load(config.load(PACK))[0]
    hits = rules.scan_lines(own, "scripts/aldente/afk_loop.py", [(1, '    _, machine = sh(TOOL + ["afk", "scout"], ctx.wt)')])
    import selfcheck
    names = [selfcheck.shadows_stdlib(p) for p in ("scripts/aldente/bisect.py", "scripts/aldente/debug_bisect.py", "skills/x/random.py")]
    if ids != ["Z-seamless"] or [h.rule for h in hits] != ["no-ignored-exit-code"] or names != [True, False, False]:
        fail("E10", f"lesson checks: want one slop id outside evals/, the exit-code rule to fire, bisect.py flagged; got {ids} {[h.rule for h in hits]} {names}")


def check_agent_commands(fail):
    """A project test command does not widen into every tool that shares its first words, and a test_cmd has to
    run the changed test itself: not a same-named file elsewhere, a filter value, or a folder that drops it."""
    import afk_agents as ag
    py, npm = {"commands": {"test": "python3 -m pytest -q"}}, {"commands": {"test": "pnpm run test"}}
    unit, uv = {"commands": {"test": "python3 -m unittest -q"}}, {"commands": {"test": "uv run pytest -q"}}
    allowed = lambda cmd, cfg: ag.safe_argv(cmd, cfg)[0] is not None
    cases = {
        "pytest file": (allowed("python3 -m pytest tests/test_cart.py", py), True),
        "http.server": (allowed("python3 -m http.server", py), False),
        "pnpm run deploy": (allowed("pnpm run deploy", npm), False),
        "pnpm run test file": (allowed("pnpm run test src/a.test.ts", npm), True),
        "unittest module": (allowed("python3 -m unittest -q test_add", unit), True),
        "uv run pytest without -q": (allowed("uv run pytest tests/test_cart.py", uv), True),
        "uv run python": (allowed("uv run python evil.py", uv), False),
        "bare module id": (ag.runs_test(["python3", "-m", "unittest", "-q", "test_add"], ["test_add.py"]), True),
        "dotted module id": (ag.runs_test(["python3", "-m", "unittest", "tests.test_add"], ["tests/test_add.py"]), True),
        "pytest node id": (ag.runs_test(["pytest", "./tests/test_add.py::test_x"], ["tests/test_add.py"]), True),
        "go package folder": (ag.runs_test(["go", "test", "./pkg/..."], ["pkg/cart_test.go"]), True),
        "runner name only": (ag.runs_test(["python3", "-m", "pytest", "other.py"], ["test.py"]), False),
        "same name, other folder": (ag.runs_test(["pytest", "tests/integration/test_api.py"], ["tests/unit/test_api.py"]), False),
        "-k value": (ag.runs_test(["pytest", "-k", "test_add", "other.py"], ["test_add.py"]), False),
        "--ignore=": (ag.runs_test(["pytest", "--ignore=tests/test_add.py", "tests"], ["tests/test_add.py"]), False),
        "--deselect": (ag.runs_test(["pytest", "--deselect", "tests/test_add.py::test_x", "tests"], ["tests/test_add.py"]), False),
        "--ignore-glob": (ag.runs_test(["pytest", "--ignore-glob=tests/test_*.py", "tests"], ["tests/test_add.py"]), False),
    }
    wrong = [f"{k}: got {got}" for k, (got, want) in cases.items() if bool(got) != want]
    if wrong:
        fail("E10", f"agent commands: {wrong}")


def check_ci_record(fail):
    """Only a full `aldente ci` run marks the tree as judged: --only and --fast do not, and a later edit unmarks it."""
    import ci
    r, _ = repo([("base", {"a.py": "x = 1\n"})])
    cfg = dict(config.load(r), commands={})
    (r / "a.py").write_text("x = 2\n")
    states = []
    for kw in ({"only": "guard"}, {"fast": True}, {}):
        captured(lambda: ci.run(r, cfg, "HEAD", **kw))
        states.append(ci.ran_on_this_tree(r, cfg))
    (r / "a.py").write_text("x = 3\n")
    states.append(ci.ran_on_this_tree(r, cfg))
    if states != [False, False, True, False]:
        fail("E10", f"ci record: want --only and --fast unrecorded, a full run recorded, a later edit stale; got {states}")


def check_parked(fail):
    """A candidate is parked with the reason that applies: a human call, no usable size, or a size over 400."""
    import afk_loop
    ev = {"evidence": "a.py:1"}
    build, park = afk_loop.rank([dict(ev, title="call", needs_human="true", size=10), dict(ev, title="vague", size="small"),
                                 dict(ev, title="big", size=500), dict(ev, title="small", size=40)])
    got = {c["title"]: why for c, why in park}
    if [c["title"] for c in build] != ["small"] or "A5" not in got.get("call", "") or "no usable size" not in got.get("vague", "") or "500" not in got.get("big", ""):
        fail("E10", f"parked reasons: want small built, call A5, vague no size, big 500; got build={[c['title'] for c in build]} park={got}")


def check_own_branch(fail):
    """The tamper check leaves live runs' branches to those runs, so runs work side by side, and still watches the
    branch of a run that has ended."""
    import afk
    r, shas = repo([("base", {"a.txt": "1"}), ("next", {"a.txt": "2"})])
    g = lambda *a: subprocess.run(["git", *a], cwd=r, capture_output=True, text=True, check=True)
    runs = r / ".git" / "aldente" / "afk"
    g("worktree", "add", "-q", "-b", "afk/today", str(runs / "wt-afk-today"), shas[0])
    g("worktree", "add", "-q", "-b", "loop/feat", str(runs / "wt-loop-feat"), shas[0])
    g("branch", "afk/old", shas[0])
    g("worktree", "add", "-q", str(Path(tempfile.mkdtemp()) / "review"), "afk/old")
    watch = afk.finished_runs(r)
    base = afk.user_state(r, watch)
    g("update-ref", "refs/heads/afk/today", shas[1])
    g("update-ref", "refs/heads/loop/feat", shas[1])
    g("branch", "loop/new", shas[0])
    side_by_side = afk.user_state(r, watch) == base
    g("update-ref", "refs/heads/afk/old", shas[1])
    caught = afk.user_state(r, watch) != base
    if watch != {"refs/heads/afk/old"} or not side_by_side or not caught:
        fail("E10", f"tamper check: want this run, a parallel loop and a new loop ignored and the ended afk/old watched; got watch={set(watch)} side_by_side={side_by_side} caught={caught}")


def check_afk_size(fail):
    """The unattended 200-line limit (R2) counts every file but lockfiles, including data in a folder named snapshots."""
    import types
    import afk_loop
    r, _ = repo([("base", {"a.txt": "1"})])
    (r / "src" / "snapshots").mkdir(parents=True)
    (r / "src" / "snapshots" / "rules.json").write_text("1\n" * 300)
    why = afk_loop.verify(types.SimpleNamespace(wt=r, cfg={"paths": {"protected": ["*"]}}), {}, {})
    if "300 lines" not in str(why):
        fail("E10", f"afk size limit: want 300 lines under src/snapshots/ counted against R2, got {why}")


def check_ui_serve_cwd(fail):
    """`aldente ui` starts [ui] serve in the repo root, including when the process was launched from a subdirectory."""
    import ui_audit
    import ui_monkey
    root = Path(tempfile.mkdtemp())
    seen = []
    real = ui_audit.serve

    def fake(cmd, url, wait=90, cwd=None):
        seen.append(Path(cwd).resolve() if cwd else cwd)
        return None

    ui_audit.serve = fake
    try:
        try:
            ui_audit._rendered(root, {"serve": "pnpm vite"}, ["http://127.0.0.1:9/"], "1440x900")
        except (RuntimeError, OSError, ValueError) as error:
            if not seen:
                raise error
        ui_monkey.run(root, {"ui": {"serve": "pnpm vite"}}, ["http://127.0.0.1:9/"], ui_audit.Request(monkey=1, seeds=[1]))
    finally:
        ui_audit.serve = real
    if seen != [root.resolve(), root.resolve()]:
        fail("E10", f"ui serve should start in the repo root for audit and monkey, got {seen}")


SKILL_LINE = "Skills stay global. The skill gate loads them. Do not copy skills into this repo."
GH = """#!/bin/sh
if [ "$1" = repo ]; then
  printf '%s\\n' '{"nameWithOwner":"example/example","defaultBranchRef":{"name":"main"}}'
  exit 0
fi
case "$2" in */rules/branches/*) printf '%s\\n' "$GH_RULES"; exit 0;; esac
printf '%s\\n' "$GH_BODY"
exit "$GH_CODE"
"""


def map_problems(root, out, rc, note, pause="(none)"):
    parts = out.split("\naldente ci\n", 1)
    body = "" if len(parts) != 2 else "aldente ci\n" + parts[1].split("\nbranch protection:", 1)[0]
    lines = body.splitlines()
    bad = {
        "exit": rc != 0,
        "first": not lines or lines[0] != "aldente ci",
        "length": len(lines) > 100 or len(lines) < 4,
        "shape": "boundaries:" not in lines or SKILL_LINE not in lines or f"pause: {pause}" not in lines,
        "protected": not any(l.startswith("protected: ") and "aldente.toml" in l for l in lines),
        "written": (root / "AGENTS.md").exists() or (root / "skills").exists(),
        "note": note not in out,
    }
    return [k for k, v in bad.items() if v]


def with_gh(root, body, code, rules="[]"):
    bin_dir = Path(tempfile.mkdtemp())
    (bin_dir / "gh").write_text(GH)
    (bin_dir / "gh").chmod(0o755)
    old = os.environ["PATH"]
    os.environ["PATH"] = str(bin_dir) + os.pathsep + old
    os.environ["GH_BODY"] = body
    os.environ["GH_CODE"] = code
    os.environ["GH_RULES"] = rules
    try:
        return captured(onboard.run, root, config.load(root))
    finally:
        os.environ["PATH"] = old
        os.environ.pop("GH_BODY", None)
        os.environ.pop("GH_CODE", None)
        os.environ.pop("GH_RULES", None)


def check_repo_map(fail):
    import shutil
    r, _ = repo([("start", {"a.py": "x = 1\n"})])
    rc, out = captured(onboard.run, r, config.load(r))
    problems = map_problems(r, out, rc, "branch protection: skipped (no origin remote)")
    (r / "aldente.toml").write_text('[pause]\nalways = ["deploy"]\n')
    rc, out = captured(onboard.run, r, config.load(r))
    problems += map_problems(r, out, rc, "branch protection: skipped (no origin remote)", "deploy")
    bare = Path(tempfile.mkdtemp())
    os.symlink(shutil.which("git"), bare / "git")
    old = os.environ["PATH"]
    os.environ["PATH"] = str(bare)
    try:
        rc, out = captured(onboard.run, r, config.load(r))
    finally:
        os.environ["PATH"] = old
    problems += map_problems(r, out, rc, "branch protection: skipped (gh not on PATH)", "deploy")
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/example/example"], cwd=r, check=True)
    unprotected, ruleset = '{"message":"Branch not protected","status":"404"}', '[{"type":"required_status_checks","parameters":{"required_status_checks":[{"context":"selfcheck"}]}}]'
    for body, code, note, rules in (
        (unprotected, "1", "WARN branch protection: main has no branch protection and no required status check.", "[]"),
        ('{"message":"Requires authentication","status":"401"}', "1", "branch protection: skipped (could not read branch protection)", "[]"),
        ('{"message":"Not Found","status":"404"}', "1", "branch protection: skipped (could not read branch protection)", "[]"),
        ('{"required_status_checks":{"contexts":[]}}', "0", "WARN branch protection: main has no required status check.", "[]"),
        ('{"required_status_checks":{"checks":[{"context":"selfcheck"}]}}', "0", "branch protection: main requires selfcheck", "[]"),
        (unprotected, "1", "branch protection: main requires selfcheck", ruleset),
    ):
        rc, out = with_gh(r, body, code, rules)
        problems += map_problems(r, out, rc, note, "deploy")
    if problems:
        fail("E10", f"aldente onboard map: {problems}; sample {out[:500]!r}")


def check_metrics(fail):
    r, shas = repo([("base", {"a.py": "x = 1\n"}), ("small", {"a.py": "x = 2\n"})])
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=r, check=True, capture_output=True, text=True)
    g("revert", "--no-edit", "HEAD")
    (r / "b.py").write_text("".join(f"v{i} = {i}\n" for i in range(25)))
    (r / "package.json").write_text('{"dependencies": {"left-pad": "1"}}\n')
    g("add", "-A")
    g("commit", "-qm", "add left-pad and a helper")
    (r / "c.py").write_text("".join(f"w{i} = {i}\n" for i in range(210)))
    (r / "package.json").write_text('{"dependencies": {"left-pad": "2"}}\n')
    g("add", "-A")
    g("commit", "-qm", "bump left-pad and add c")
    (r / "a.py").write_text("".join(f"n{i} = {i}\n" for i in range(250)))
    g("add", "-A")
    g("commit", "-qm", "rewrite a")
    (r / "yarn.lock").write_text("".join(f"pkg{i}:\n" for i in range(400)))
    g("add", "-A")
    g("commit", "-qm", "lock")
    (r / "snapshots").mkdir()
    (r / "snapshots" / "a.json").write_text("".join("1\n" for _ in range(300)))
    g("add", "-A")
    g("commit", "-qm", "snaps")
    g("commit", "--allow-empty", "-qm", "fix: note", "-m", "This reverts commit abcdef0")
    g("checkout", "-qb", "side")
    g("commit", "--allow-empty", "-qm", "side work")
    g("checkout", "-q", "main")
    g("merge", "-q", "--no-ff", "-m", "Revert-looking merge: Revert side", "side")
    span = f"{shas[0]}..HEAD"
    rc, out = captured(metrics.run, r, span)
    rc0, out0 = captured(metrics.run, r, "HEAD..HEAD")
    rc1, _ = captured(metrics.run, r, "no-such-rev")
    want = f"range: {span}\ncommits: 9\nreverts: 2/9\nover 200 lines: 2/9\nmixed dependency and code: 2/9\n"
    if rc or out != want or rc0 or "commits: 0\nreverts: 0/0\nover 200 lines: 0/0\nmixed dependency and code: 0/0\n" not in out0 or rc1 == 0:
        fail("E10", f"aldente metrics: want {want!r} and an empty range and a bad range; got {out!r} {out0!r} rc1={rc1}")


def check_all(fail):
    for check in (check_bisect, check_changelog, check_perf, check_security, check_eval, check_onboard, check_lessons_closed, check_agent_commands, check_parked, check_ci_record, check_own_branch, check_afk_size, check_ui_serve_cwd, check_repo_map, check_metrics):
        check(fail)
