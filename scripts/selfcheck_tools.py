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
    span = f"{shas[0]}..HEAD"
    rc, out = captured(metrics.run, r, span)
    rc0, out0 = captured(metrics.run, r, "HEAD..HEAD")
    rc1, _ = captured(metrics.run, r, "no-such-rev")
    want = f"range: {span}\ncommits: 8\nreverts: 2/8\nover 200 lines: 2/8\nmixed dependency and code: 2/8\n"
    if rc or out != want or rc0 or "commits: 0\nreverts: 0/0\nover 200 lines: 0/0\nmixed dependency and code: 0/0\n" not in out0 or rc1 == 0:
        fail("E10", f"aldente metrics: want {want!r} and an empty range and a bad range; got {out!r} {out0!r} rc1={rc1}")


def check_all(fail):
    for check in (check_bisect, check_changelog, check_perf, check_security, check_eval, check_onboard, check_metrics, check_lessons_closed):
        check(fail)
