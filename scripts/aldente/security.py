"""`aldente security`: the installed scanners on what is new since the base. gitleaks for secrets in commits,
osv-scanner for vulnerable dependencies and configured license allowlists, semgrep for risky code. A missing scanner
is a visible SKIP, or a FAIL with --require. Each command can be replaced or turned off in [security]."""
import re
import shlex
import shutil
import subprocess

import gitdiff

TOOLS = {
    "gitleaks": ("gitleaks detect --no-banner --redact --log-opts={range}", "brew install gitleaks"),
    "osv": ("osv-scanner scan source -r .", "brew install osv-scanner"),
    "semgrep": ("semgrep scan --config p/default --error --metrics=off --quiet {baseline}", "pipx install semgrep"),
}


def licenses(value):
    text = ",".join(str(x) for x in value) if isinstance(value, list) else str(value or "")
    if text and not re.fullmatch(r"[A-Za-z0-9.+-]+(?:,[A-Za-z0-9.+-]+)*", text):
        raise SystemExit("aldente security: [security].licenses must be comma-separated SPDX license ids")
    return text


def command(name, cfg, base):
    conf = cfg.get("security") or {}
    template = conf.get(name, TOOLS[name][0])
    if template is False:
        return None
    sha = gitdiff.resolve_base(cfg.get("_root", "."), base) if base else None
    cmd = template.format(range=f"{sha}..HEAD" if sha else "HEAD", baseline=f"--baseline-commit {sha}" if sha else "")
    allowed = licenses(conf.get("licenses")) if name == "osv" else ""
    if allowed and "--licenses" not in cmd:
        cmd = cmd.replace("scan source", f"scan source --licenses={allowed}", 1)
    return cmd


def run(root, cfg, base, require=False):
    cfg = dict(cfg, _root=root)
    failed = 0
    for name, (_, install) in TOOLS.items():
        cmd = command(name, cfg, base)
        if cmd is None:
            print(f"SKIP security/{name} (turned off in [security])")
            continue
        if not shutil.which(shlex.split(cmd)[0]):
            failed += require
            print(f"{'GATE security/' + name + ' FAIL | WHAT' if require else 'SKIP security/' + name + ' |'} `{shlex.split(cmd)[0]}` is not installed | FIX {install}")
            continue
        r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=1800)
        if r.returncode:
            failed += 1
            tail = " ".join((r.stdout + r.stderr).strip().splitlines()[-6:])[:600]
            print(f"GATE security/{name} FAIL | WHAT `{cmd}` exited {r.returncode} | FIX fix each finding at its root (SC1-SC10); never add an ignore without a human | EVIDENCE {tail}")
        else:
            print(f"PASS security/{name}")
    return 1 if failed else 0
