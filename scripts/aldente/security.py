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
    if value is None:
        return ""
    if isinstance(value, list):
        if any(not isinstance(x, str) for x in value):
            raise SystemExit("aldente security: [security].licenses must be a list or comma-separated string of SPDX license ids")
        text = ",".join(value)
    elif isinstance(value, str):
        text = value
    else:
        raise SystemExit("aldente security: [security].licenses must be a list or comma-separated string of SPDX license ids")
    if not text or not re.fullmatch(r"[A-Za-z0-9.+-]+(?:,[A-Za-z0-9.+-]+)*", text):
        raise SystemExit("aldente security: [security].licenses must be comma-separated SPDX license ids")
    if any(part.lower() in {"true", "false"} for part in text.split(",")):
        raise SystemExit("aldente security: true and false are OSV flag values, not SPDX license ids")
    return text


def executable_token(cmd):
    for token in shlex.split(cmd):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", token):
            return token
    return ""


def command(name, cfg, base):
    conf = cfg.get("security") or {}
    template = conf.get(name, TOOLS[name][0])
    allowed = licenses(conf.get("licenses")) if name == "osv" else ""
    if template is False:
        if allowed:
            raise SystemExit("aldente security: [security].licenses needs the osv scanner; do not disable osv")
        return None
    sha = gitdiff.resolve_base(cfg.get("_root", "."), base) if base else None
    return template.format(range=f"{sha}..HEAD" if sha else "HEAD", baseline=f"--baseline-commit {sha}" if sha else "")


def osv_outcome(cmd, root, allowed):
    r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=1800)
    if not allowed:
        return r.returncode, r.stdout + r.stderr
    license_cmd = ["osv-scanner", "scan", "source", f"--licenses={allowed}", "-r", "."]
    license_run = subprocess.run(license_cmd, cwd=root, capture_output=True, text=True, timeout=1800)
    output = r.stdout + r.stderr + "\nlicense scan:\n" + license_run.stdout + license_run.stderr
    return r.returncode or license_run.returncode, output


def execute(name, cmd, install, cfg, require):
    if cmd is None:
        print(f"SKIP security/{name} (turned off in [security])")
        return 0
    allowed = licenses((cfg.get("security") or {}).get("licenses")) if name == "osv" else ""
    argv0 = "osv-scanner" if allowed else executable_token(cmd)
    executable = shutil.which(argv0)
    if not executable:
        print(f"{'GATE security/' + name + ' FAIL | WHAT' if require else 'SKIP security/' + name + ' |'} `{argv0}` is not installed | FIX {install}")
        return bool(require)
    if name == "osv":
        rc, output = osv_outcome(cmd, cfg["_root"], allowed)
    else:
        r = subprocess.run(cmd, shell=True, cwd=cfg["_root"], capture_output=True, text=True, timeout=1800)
        rc, output = r.returncode, r.stdout + r.stderr
    if not rc:
        print(f"PASS security/{name}")
        return 0
    tail = " ".join(output.strip().splitlines()[-6:])[:600]
    print(f"GATE security/{name} FAIL | WHAT `{cmd}` exited {rc} | FIX fix each finding at its root (SC1-SC10); never add an ignore without a human | EVIDENCE {tail}")
    return 1


def run(root, cfg, base, require=False):
    cfg = dict(cfg, _root=root)
    failed = 0
    for name, (_, install) in TOOLS.items():
        failed += execute(name, command(name, cfg, base), install, cfg, require)
    return 1 if failed else 0
