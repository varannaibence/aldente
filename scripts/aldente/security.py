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


def strip_shell_trivia(cmd):
    out = []
    quote = ""
    escaped = False
    word_start = True
    i = 0
    while i < len(cmd):
        ch = cmd[i]
        i += 1
        if escaped:
            if ch == "\n":
                out.pop()
            else:
                out.append(ch)
                word_start = False
            escaped = False
            continue
        if ch == "\\" and quote != "'":
            out.append(ch)
            escaped = True
            continue
        if quote:
            out.append(ch)
            quote = "" if ch == quote else quote
            continue
        if ch in "'\"":
            out.append(ch)
            quote = ch
            word_start = False
            continue
        if ch == "#" and word_start:
            while i < len(cmd) and cmd[i] != "\n":
                i += 1
            continue
        out.append(ch)
        word_start = ch.isspace()
    return "".join(out)


def simple_args(cmd):
    operators = "()|;&<>\n"
    lexer = shlex.shlex(strip_shell_trivia(cmd).strip(), posix=True, punctuation_chars=operators)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        args = list(lexer)
    except ValueError as e:
        raise SystemExit(f"aldente security: OSV override with licenses must be a simple argv command: {e}") from e
    if not args or args[0] != "osv-scanner" or any(set(arg) <= set(operators) for arg in args):
        raise SystemExit("aldente security: OSV override with licenses must be a simple osv-scanner argv command without shell operators")
    if any(ch in arg for arg in args for ch in "$`"):
        raise SystemExit("aldente security: OSV override with licenses cannot use shell expansion")
    return args


def bool_flag(args, name):
    for flag in ("--" + name, "-" + name):
        for arg in args:
            if arg == flag:
                return True
            if arg.startswith(flag + "="):
                return arg.split("=", 1)[1].lower() not in {"0", "f", "false", "no"}
    return False


def license_value(arg):
    for prefix in ("--licenses", "-licenses"):
        if arg == prefix:
            return ""
        if arg.startswith(prefix + "="):
            return arg.split("=", 1)[1]
    return None


def license_values(args):
    values = []
    for arg in args:
        value = license_value(arg)
        if value is not None:
            values.append(value)
    return values


def insertion_index(args):
    if args[1:2] == ["scan"] and len(args) > 2 and args[2] in {"source", "image"}:
        return 3
    if args[1:2] == ["scan"]:
        return 2
    return 1


def license_args(cmd, allowed):
    args = simple_args(cmd)
    if bool_flag(args, "offline") or bool_flag(args, "offline-vulnerabilities"):
        raise SystemExit("aldente security: OSV offline scans cannot enforce [security].licenses")
    existing = license_values(args)
    if existing and any(value != allowed for value in existing):
        raise SystemExit("aldente security: [security].licenses conflicts with --licenses in the osv override")
    args = [arg for arg in args if license_value(arg) is None]
    place = insertion_index(args)
    return args[:place] + ["--licenses=" + allowed] + args[place:]


def command(name, cfg, base):
    conf = cfg.get("security") or {}
    template = conf.get(name, TOOLS[name][0])
    allowed = licenses(conf.get("licenses")) if name == "osv" else ""
    if template is False:
        if allowed:
            raise SystemExit("aldente security: [security].licenses needs the osv scanner; do not disable osv")
        return None
    sha = gitdiff.resolve_base(cfg.get("_root", "."), base) if base else None
    cmd = template.format(range=f"{sha}..HEAD" if sha else "HEAD", baseline=f"--baseline-commit {sha}" if sha else "")
    if allowed:
        license_args(cmd, allowed)
    return cmd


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
    if allowed:
        r = subprocess.run(license_args(cmd, allowed), cwd=cfg["_root"], capture_output=True, text=True, timeout=1800)
    else:
        r = subprocess.run(cmd, shell=True, cwd=cfg["_root"], capture_output=True, text=True, timeout=1800)
    output = r.stdout + r.stderr
    if not r.returncode:
        print(f"PASS security/{name}")
        return 0
    tail = " ".join(output.strip().splitlines()[-6:])[:600]
    print(f"GATE security/{name} FAIL | WHAT `{cmd}` exited {r.returncode} | FIX fix each finding at its root (SC1-SC10); never add an ignore without a human | EVIDENCE {tail}")
    return 1


def run(root, cfg, base, require=False):
    cfg = dict(cfg, _root=root)
    failed = 0
    for name, (_, install) in TOOLS.items():
        failed += execute(name, command(name, cfg, base), install, cfg, require)
    return 1 if failed else 0
