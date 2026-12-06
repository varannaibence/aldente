"""`aldente security`: the installed scanners on what is new since the base. gitleaks for secrets in commits,
osv-scanner for vulnerable dependencies and configured license allowlists, semgrep for risky code. A missing scanner
is a visible SKIP, or a FAIL with --require. Each command can be replaced or turned off in [security]."""
import os
import re
import shlex
import shutil
import subprocess
import tempfile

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


def path_assignment(cmd):
    for token in shlex.split(cmd):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", token):
            return False
        if token.startswith("PATH="):
            return True
    return False


def command(name, cfg, base):
    conf = cfg.get("security") or {}
    template = conf.get(name, TOOLS[name][0])
    if template is False:
        return None
    sha = gitdiff.resolve_base(cfg.get("_root", "."), base) if base else None
    cmd = template.format(range=f"{sha}..HEAD" if sha else "HEAD", baseline=f"--baseline-commit {sha}" if sha else "")
    allowed = licenses(conf.get("licenses")) if name == "osv" else ""
    if allowed and (executable_token(cmd) != "osv-scanner" or path_assignment(cmd)):
        raise SystemExit("aldente security: license enforcement needs osv-scanner invoked directly through the inherited PATH")
    return cmd


def osv_env(executable, allowed):
    directory = tempfile.TemporaryDirectory()
    source = os.path.join(os.path.dirname(__file__), "osv_license_wrapper.py")
    shutil.copyfile(source, os.path.join(directory.name, "osv-scanner"))
    os.chmod(os.path.join(directory.name, "osv-scanner"), 0o755)
    env = dict(os.environ)
    env["PATH"] = directory.name + os.pathsep + env.get("PATH", "")
    env["ALDENTE_OSV_REAL"] = executable
    env["ALDENTE_OSV_LICENSES"] = allowed
    return directory, env


def execute(name, cmd, install, cfg, require):
    if cmd is None:
        print(f"SKIP security/{name} (turned off in [security])")
        return 0
    argv0 = executable_token(cmd)
    executable = shutil.which(argv0)
    if not executable:
        print(f"{'GATE security/' + name + ' FAIL | WHAT' if require else 'SKIP security/' + name + ' |'} `{argv0}` is not installed | FIX {install}")
        return bool(require)
    directory = None
    env = None
    allowed = licenses((cfg.get("security") or {}).get("licenses")) if name == "osv" else ""
    if allowed:
        directory, env = osv_env(executable, allowed)
    shell_cmd = "set -o pipefail 2>/dev/null || { echo 'aldente security: shell lacks pipefail' >&2; exit 125; }; " + cmd
    r = subprocess.run(shell_cmd, shell=True, cwd=cfg["_root"], capture_output=True, text=True, timeout=1800, env=env)
    if directory:
        directory.cleanup()
    license_error = bool(allowed) and "ALDENTE_OSV_LICENSE_ERROR" in r.stdout + r.stderr
    if not r.returncode and not license_error:
        print(f"PASS security/{name}")
        return 0
    tail = " ".join((r.stdout + r.stderr).strip().splitlines()[-6:])[:600]
    print(f"GATE security/{name} FAIL | WHAT `{cmd}` exited {r.returncode or 2} | FIX fix each finding at its root (SC1-SC10); never add an ignore without a human | EVIDENCE {tail}")
    return 1


def run(root, cfg, base, require=False):
    cfg = dict(cfg, _root=root)
    failed = 0
    for name, (_, install) in TOOLS.items():
        failed += execute(name, command(name, cfg, base), install, cfg, require)
    return 1 if failed else 0
