"""Fixtures for aldente security."""
import os
import tempfile
from pathlib import Path

import security

from selfcheck_tools import captured, repo


def rejects_osv_config(cfg):
    try:
        security.command("osv", cfg, None)
    except SystemExit:
        return True
    return False


def osv_sections(root, cfg):
    path = root / "osv-args"
    path.unlink(missing_ok=True)
    captured(security.run, root, cfg, None)
    try:
        text = path.read_text()
    except FileNotFoundError:
        return []
    return [section.splitlines() for section in text.split("--\n") if section]


def check_security(fail):
    r, _ = repo([("start", {"a.txt": "1"})])
    stubs = Path(tempfile.mkdtemp())
    (stubs / "gitleaks").write_text("#!/bin/sh\necho 'Finding: AKIA... in config.py'\nexit 1\n")
    (stubs / "osv-scanner").write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" >> osv-args\nprintf '%s\\n' -- >> osv-args\nexit 0\n")
    for f in stubs.iterdir():
        f.chmod(0o755)
    bad_configs = [
        {"security": {"licenses": ["true"]}},
        {"security": {"licenses": []}},
        {"security": {"licenses": False}},
        {"security": {"licenses": [123]}},
        {"security": {"licenses": ["MIT"], "osv": False}},
    ]
    old = os.environ["PATH"]
    os.environ["PATH"] = f"{stubs}:/usr/bin:/bin"
    try:
        rc, out = captured(security.run, r, {}, None)
        rc2, out2 = captured(security.run, r, {}, None, True)
        plain = osv_sections(r, {})
        licensed = osv_sections(r, {"security": {"licenses": ["MIT", "Apache-2.0"]}})
        override = "osv-scanner scan \\\n  image --offline img.tar"
        custom = osv_sections(r, {"security": {"licenses": ["MIT"], "osv": override}})
    finally:
        os.environ["PATH"] = old
    rejected = sum(rejects_osv_config(cfg) for cfg in bad_configs)
    license_scan = ["scan", "source", "--licenses=MIT,Apache-2.0", "-r", "."]
    mit_scan = ["scan", "source", "--licenses=MIT", "-r", "."]
    want = ["GATE security/gitleaks FAIL", "PASS security/osv", "SKIP security/semgrep"]
    if rc != 1 or [w for w in want if w not in out] or "GATE security/semgrep FAIL" not in out2:
        fail("E10", f"aldente security: want {want} and semgrep FAIL with --require; got {out!r} {out2!r}")
    if plain != [["scan", "source", "-r", "."]]:
        fail("E10", f"aldente security: default osv scan changed: {plain!r}")
    if len(licensed) != 2 or licensed[1] != license_scan:
        fail("E10", f"aldente security: license scan did not run as a separate fixed OSV scan: {licensed!r}")
    if len(custom) != 2 or custom[0] != ["scan", "image", "--offline", "img.tar"] or custom[1] != mit_scan:
        fail("E10", f"aldente security: custom OSV override was not preserved beside the license scan: {custom!r}")
    if rejected != len(bad_configs):
        fail("E10", f"aldente security: invalid license configs were not rejected ({rejected}/{len(bad_configs)})")
