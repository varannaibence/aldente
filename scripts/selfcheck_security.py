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
        {"security": {"licenses": ["MIT"], "osv": "/usr/bin/osv-scanner scan source -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --offline -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --licenses=Apache-2.0 -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source -licenses=Apache-2.0 -r ."}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source -r . | tee osv.log"}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source -r .; osv-scanner scan image img.tar"}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source -r .\nosv-scanner scan image img.tar"}},
        {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source -r . # first scan\nosv-scanner scan image img.tar"}},
        {"security": {"licenses": ["MIT"], "osv": r"osv-scanner scan source -r \\" + "\nosv-scanner scan image img.tar"}},
    ]
    old = os.environ["PATH"]
    os.environ["PATH"] = f"{stubs}:/usr/bin:/bin"
    try:
        rc, out = captured(security.run, r, {}, None)
        rc2, out2 = captured(security.run, r, {}, None, True)
        plain = osv_sections(r, {})
        licensed = osv_sections(r, {"security": {"licenses": ["MIT", "Apache-2.0"]}})
        image = osv_sections(r, {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan \\\n  image img.tar"}})
        scoped = osv_sections(r, {"security": {"licenses": ["MIT"], "osv": "osv-scanner scan source --config osv.toml --x-exclude 'dist/**' -r packages/api#v2 # scan lockfile"}})
    finally:
        os.environ["PATH"] = old
    rejected = sum(rejects_osv_config(cfg) for cfg in bad_configs)
    license_scan = ["scan", "source", "--licenses=MIT,Apache-2.0", "-r", "."]
    want = ["GATE security/gitleaks FAIL", "PASS security/osv", "SKIP security/semgrep"]
    if rc != 1 or [w for w in want if w not in out] or "GATE security/semgrep FAIL" not in out2:
        fail("E10", f"aldente security: want {want} and semgrep FAIL with --require; got {out!r} {out2!r}")
    if plain != [["scan", "source", "-r", "."]]:
        fail("E10", f"aldente security: default osv scan changed: {plain!r}")
    if licensed != [license_scan]:
        fail("E10", f"aldente security: default scan did not become one license-aware OSV scan: {licensed!r}")
    if image != [["scan", "image", "--licenses=MIT", "img.tar"]]:
        fail("E10", f"aldente security: multiline image scan did not keep its mode: {image!r}")
    if scoped != [["scan", "source", "--licenses=MIT", "--config", "osv.toml", "--x-exclude", "dist/**", "-r", "packages/api#v2"]]:
        fail("E10", f"aldente security: scoped scan did not keep its config and target: {scoped!r}")
    if rejected != len(bad_configs):
        fail("E10", f"aldente security: invalid license configs were not rejected ({rejected}/{len(bad_configs)})")
