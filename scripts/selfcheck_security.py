"""Fixtures for aldente security."""
import os
import tempfile
from pathlib import Path

import security

from selfcheck_tools import captured, repo


def check_security(fail):
    r, _ = repo([("start", {"a.txt": "1"})])
    stubs = Path(tempfile.mkdtemp())
    (stubs / "gitleaks").write_text("#!/bin/sh\necho 'Finding: AKIA... in config.py'\nexit 1\n")
    (stubs / "osv-scanner").write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > osv-args\nexit 0\n")
    for f in stubs.iterdir():
        f.chmod(0o755)
    old = os.environ["PATH"]
    os.environ["PATH"] = f"{stubs}:/usr/bin:/bin"
    try:
        rc, out = captured(security.run, r, {}, None)
        rc2, out2 = captured(security.run, r, {}, None, True)
        captured(security.run, r, {"security": {"licenses": ["MIT", "Apache-2.0"]}}, None)
        osv_args = (r / "osv-args").read_text()
        captured(security.run, r, {"security": {"licenses": ["MIT"], "osv": "osv-scanner -r ."}}, None)
        shorthand_args = (r / "osv-args").read_text()
    finally:
        os.environ["PATH"] = old
    bad_configs = [
        {"security": {"licenses": ["true"]}},
        {"security": {"licenses": []}},
        {"security": {"licenses": False}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --offline -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --licenses -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --licenses=Apache-2.0 -r ."}},
    ]
    rejected = 0
    for cfg in bad_configs:
        try:
            security.command("osv", cfg, None)
        except SystemExit:
            rejected += 1
    want = ["GATE security/gitleaks FAIL", "PASS security/osv", "SKIP security/semgrep"]
    if rc != 1 or [w for w in want if w not in out] or "GATE security/semgrep FAIL" not in out2:
        fail("E10", f"aldente security: want {want} and semgrep FAIL with --require; got {out!r} {out2!r}")
    if "--licenses=MIT,Apache-2.0" not in osv_args:
        fail("E10", f"aldente security: configured licenses did not reach osv-scanner: {osv_args!r}")
    if "--licenses=MIT" not in shorthand_args:
        fail("E10", f"aldente security: licenses did not reach a shorthand osv override: {shorthand_args!r}")
    if rejected != len(bad_configs):
        fail("E10", f"aldente security: unsafe license configs were not rejected ({rejected}/{len(bad_configs)})")
    scan_commands = []
    overrides = (
        ("osv-scanner scan -r .", ""),
        ("osv-scanner -r scan", ""),
        ("osv-scanner scan source -r . \\\n  --format=json", "--format=json"),
    )
    for override, tail in overrides:
        try:
            scan_commands.append((security.command("osv", {"security": {"licenses": ["MIT"], "osv": override}}, None), tail))
        except SystemExit:
            scan_commands.append(("", tail))
    if any("--licenses=MIT" not in cmd or tail not in cmd for cmd, tail in scan_commands):
        fail("E10", f"aldente security: licenses did not reach valid scan shorthands intact: {scan_commands!r}")

