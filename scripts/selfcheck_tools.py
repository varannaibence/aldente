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
import debug_bisect
import llm_evals
import onboard
import perf
import release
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
    files = {"package.json": json.dumps({"dependencies": {"react": "1"}, "scripts": {"test": "vitest run"}}),
             "src/ui/a.ts": 'import { x } from "../core/x";\n', "src/ui/b.ts": "export const b = 1;\n",
             "src/core/x.ts": "export const x = 1;\n", "src/core/y.ts": 'import { x } from "./x";\n', "app/invoices/page.tsx": "export default () => null;\n",
             "src/api/a.ts": 'import { x } from "../core/x";\n', "src/api/b.ts": "export const b = 2;\n", "src/core/z.ts": 'import { b } from "../api/b";\n'}
    r, _ = repo([("start", files)])
    _, out = captured(onboard.run, r)
    if 'boundary = { from = ["src/core/*"], to = ["src/ui/*"] }' not in out or "web app: yes" not in out or "/invoices" not in out or 'from = ["src/ui/*"]' in out or "src/api" in out:
        fail("E10", f"aldente onboard: want the core-not-ui boundary only (api and core import each other), web app yes and /invoices; got {out!r}")


def check_all(fail):
    for check in (check_bisect, check_changelog, check_perf, check_security, check_eval, check_onboard):
        check(fail)
