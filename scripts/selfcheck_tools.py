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
import release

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


def check_all(fail):
    for check in (check_bisect, check_changelog):
        check(fail)
