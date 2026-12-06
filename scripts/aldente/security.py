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
        text = ",".join(str(x) for x in value)
    elif isinstance(value, str):
        text = value
    else:
        raise SystemExit("aldente security: [security].licenses must be a list or comma-separated string of SPDX license ids")
    if not text or not re.fullmatch(r"[A-Za-z0-9.+-]+(?:,[A-Za-z0-9.+-]+)*", text):
        raise SystemExit("aldente security: [security].licenses must be comma-separated SPDX license ids")
    if any(part.lower() in {"true", "false"} for part in text.split(",")):
        raise SystemExit("aldente security: true and false are OSV flag values, not SPDX license ids")
    return text


def tokens(cmd):
    try:
        return shlex.split(cmd)
    except ValueError:
        return []


def bool_flag(args, name):
    flag = f"--{name}"
    for arg in args:
        if arg == flag:
            return True
        if arg.startswith(flag + "="):
            return arg.split("=", 1)[1].lower() not in {"0", "f", "false", "no"}
    return False


def license_options(args):
    found = []
    for arg in args:
        if arg == "--licenses":
            found.append("")
        elif arg.startswith("--licenses="):
            found.append(arg.split("=", 1)[1])
    return found


def with_licenses(cmd, allowed):
    args = tokens(cmd)
    if bool_flag(args, "offline") or bool_flag(args, "offline-vulnerabilities"):
        raise SystemExit("aldente security: OSV offline scans cannot enforce [security].licenses")
    existing = license_options(args)
    if existing:
        if all(value == allowed for value in existing):
            return cmd
        raise SystemExit("aldente security: [security].licenses conflicts with --licenses in the osv override")
    scanner = r"\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*(?:\S*/)?osv-scanner"
    for pattern in (rf"^({scanner}\s+scan\s+(?:source|image))(?=\s|$)([\s\S]*)\Z", rf"^({scanner}\s+scan)(?=\s|$)([\s\S]*)\Z", rf"^({scanner})(?=\s|$)([\s\S]*)\Z"):
        match = re.match(pattern, cmd)
        if match:
            return f"{match.group(1)} --licenses={allowed}{match.group(2)}"
    raise SystemExit("aldente security: cannot add [security].licenses to this osv override; include the exact --licenses=<ids> flag")


def command(name, cfg, base):
    conf = cfg.get("security") or {}
    template = conf.get(name, TOOLS[name][0])
    if template is False:
        return None
    sha = gitdiff.resolve_base(cfg.get("_root", "."), base) if base else None
    cmd = template.format(range=f"{sha}..HEAD" if sha else "HEAD", baseline=f"--baseline-commit {sha}" if sha else "")
    allowed = licenses(conf.get("licenses")) if name == "osv" else ""
    return with_licenses(cmd, allowed) if allowed else cmd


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
