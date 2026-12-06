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


def osv_run(root, cfg):
    path = root / "osv-args"
    path.unlink(missing_ok=True)
    rc, out = captured(security.run, root, cfg, None)
    try:
        return rc, out, path.read_text()
    except FileNotFoundError:
        return rc, out, ""


def osv_result(root, cfg):
    return osv_run(root, cfg)[2]


def check_security(fail):
    r, _ = repo([("start", {"a.txt": "1"})])
    stubs = Path(tempfile.mkdtemp())
    (stubs / "gitleaks").write_text("#!/bin/sh\necho 'Finding: AKIA... in config.py'\nexit 1\n")
    (stubs / "osv-scanner").write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > osv-args\nexit 0\n")
    for f in stubs.iterdir():
        f.chmod(0o755)
    bad_configs = [
        {"security": {"licenses": ["true"]}},
        {"security": {"licenses": []}},
        {"security": {"licenses": False}},
        {"security": {"licenses": [123]}},
        {"security": {"licenses": ["MIT"], "osv": "/usr/bin/osv-scanner scan source -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "env osv-scanner scan source -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "PATH=/bin osv-scanner scan source -r ."}},
    ]
    unsafe_configs = [
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --offline -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --licenses -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --licenses=Apache-2.0 -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --offline -r . | tee osv-scan.log"}},
    ]
    scan_cases = (
        ("osv-scanner scan -r .", ["scan", "--licenses=MIT", "-r", "."]),
        ("osv-scanner -r scan", ["--licenses=MIT", "-r", "scan"]),
        ("osv-scanner scan source -r . \\\n  --format=json", ["scan", "source", "--licenses=MIT", "-r", ".", "--format=json"]),
        ("osv-scanner scan \\\n  image img.tar", ["scan", "image", "--licenses=MIT", "img.tar"]),
        ("OSV_LOG=debug osv-scanner scan image img.tar", ["scan", "image", "--licenses=MIT", "img.tar"]),
        ("osv-scanner --licenses=MIT scan image img.tar", ["scan", "image", "--licenses=MIT", "img.tar"]),
    )
    old = os.environ["PATH"]
    os.environ["PATH"] = f"{stubs}:/usr/bin:/bin"
    try:
        rc, out = captured(security.run, r, {}, None)
        rc2, out2 = captured(security.run, r, {}, None, True)
        captured(security.run, r, {"security": {"licenses": ["MIT", "Apache-2.0"]}}, None)
        osv_args = (r / "osv-args").read_text()
        shorthand_args = osv_result(r, {"security": {"licenses": ["MIT"], "osv": "osv-scanner -r ."}})
        unsafe_results = [osv_run(r, cfg) for cfg in unsafe_configs]
        unsafe = sum(not text and "GATE security/osv FAIL" in out for _, out, text in unsafe_results)
        scans = [(osv_result(r, {"security": {"licenses": ["MIT"], "osv": override}}).splitlines(), want) for override, want in scan_cases]
    finally:
        os.environ["PATH"] = old
    rejected = sum(rejects_osv_config(cfg) for cfg in bad_configs)
    want = ["GATE security/gitleaks FAIL", "PASS security/osv", "SKIP security/semgrep"]
    if rc != 1 or [w for w in want if w not in out] or "GATE security/semgrep FAIL" not in out2:
        fail("E10", f"aldente security: want {want} and semgrep FAIL with --require; got {out!r} {out2!r}")
    if "--licenses=MIT,Apache-2.0" not in osv_args:
        fail("E10", f"aldente security: configured licenses did not reach osv-scanner: {osv_args!r}")
    if "--licenses=MIT" not in shorthand_args:
        fail("E10", f"aldente security: licenses did not reach a shorthand osv override: {shorthand_args!r}")
    if rejected != len(bad_configs):
        fail("E10", f"aldente security: invalid license configs were not rejected ({rejected}/{len(bad_configs)})")
    if unsafe != len(unsafe_configs):
        fail("E10", f"aldente security: unsafe license scans were not stopped ({unsafe}/{len(unsafe_configs)})")
    if any(got != expected for got, expected in scans):
        fail("E10", f"aldente security: licenses did not reach scan modes in the right place: {scans!r}")
