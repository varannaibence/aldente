import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import checks
import gitdiff
import quality
import rules
import ui_audit

WHERE = re.compile(r"(?<![\w/.:])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z]{1,5}):(\d+)")
FIX = {
    "lint": "fix the rule at WHERE; do not disable it",
    "typecheck": "fix the type at WHERE; no casts, ! or ignores",
    "test": "fix the code so the assertion holds; change the expectation only with Proof:",
    "mutation": "a surviving mutant means a missing assertion: add the exact assertion that kills it",
    "smoke": "run the built artifact the same way and read its first error",
}
FAST = ("lint", "typecheck")


def guard(root, cfg, base, proof_text=""):
    files, b = gitdiff.collect(root, base)
    proof_text = gitdiff.commit_messages(root, b) + "\n" + proof_text
    findings = checks.scan(files, cfg, proof_text, root) + checks.commit_sizes(root, b)
    order = {"allowed": 0, "block": 1, "warn": 2}
    lines = [checks.render(f) for f in sorted(findings, key=lambda f: order[f.sev])]
    blocked = any(f.sev == "block" for f in findings)
    return blocked, lines, files


def run_command(name, cmd, root, reports):
    t = time.monotonic()
    r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True)
    log = reports / f"{name}.log"
    log.write_text(r.stdout + r.stderr)
    return r.returncode, r.stdout + r.stderr, time.monotonic() - t, log


def gate_line(name, cmd, rc, output, log, extra=""):
    if rc == 127 or "command not found" in output[-500:]:
        return f"GATE ci/{name} FAIL | WHAT `{cmd}` not found | FIX install the tool or set [commands].{name} in aldente.toml | EVIDENCE {log}"
    m = WHERE.search(output)
    where = f"{m.group(1)}:{m.group(2)}" if m else "-"
    return (f"GATE ci/{name} FAIL | WHAT `{cmd}` exited {rc}{extra} | WHERE {where} | FIX {FIX.get(name, 'read EVIDENCE and fix the first error')}"
            f" | NOT editing the check, skipping, retrying | EVIDENCE {log}; reproduce: aldente ci --only {name}")


def _gates(root, cfg, base, proof_text):
    """Built-in gates in order. Each returns (blocked, lines)."""
    yield "guard", guard(root, cfg, base, proof_text)[:2]
    yield "quality", quality.check(root, cfg, base)[::-1]
    yield "rules", rules.check(root, cfg, base)


def _command(name, cmd, root, reports):
    """Run one project command; a test that fails then passes is FLAKY, still red. Returns 0 or 1."""
    rc, out, secs, log = run_command(name, cmd, root, reports)
    if rc and name == "test" and run_command(name + "-rerun", cmd, root, reports)[0] == 0:
        print(f"GATE ci/test FLAKY | WHAT `{cmd}` failed, then passed on rerun | FIX find the nondeterminism (time, order, shared state, network) and remove it"
              f" | NOT retries, sleeps, longer timeouts | EVIDENCE {log}")
        return 1
    if rc:
        print(gate_line(name, cmd, rc, out, log))
        print("\n".join(out.strip().splitlines()[-40:]))
        return 1
    print(f"PASS {name} ({secs:.0f}s)")
    return 0


def _run_gates(root, cfg, base, only, proof_text):
    """The built-in gates before any project command. Returns True when one blocked."""
    for name, (blocked, lines) in _gates(root, cfg, base, proof_text):
        if only not in (None, name):
            continue
        for line in lines:
            print(line)
        if blocked:
            return True
        print(f"PASS {name}")
    return False


def _run_commands(root, cfg, names, reports):
    for name in names:
        if not cfg["commands"].get(name):
            print(f"SKIP {name} (no command)")
        elif _command(name, cfg["commands"][name], root, reports):
            return 1
    return 0


def _plan(cfg, only, fast):
    """Project commands to run, and whether the rendered UI audit runs after them."""
    if only == "ui":
        return [], True
    if only:
        return [only], False
    return [n for n in cfg["commands"] if not fast or n in FAST], not fast and bool((cfg.get("ui") or {}).get("urls"))


def _tree_file(root):
    return Path(root) / gitdiff.git(root, "rev-parse", "--git-dir").strip() / "aldente" / "ci-tree"


def record(root, digest, status):
    """Store the checked tree and the actual exit status of the full run."""
    f = _tree_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=f.parent, delete=False) as receipt:
        receipt.write(f"{digest} {status}\n")
    Path(receipt.name).replace(f)


def result(root, digest):
    f = _tree_file(root)
    if not f.exists():
        return None
    stored, _, status = f.read_text().strip().partition(" ")
    return int(status) if stored == digest and status.isdecimal() else None


@dataclass(frozen=True)
class Selection:
    only: str | None
    fast: bool


def _run(root, cfg, base, selection, proof_text):
    if cfg.get("_error"):
        print(f"GATE ci/config FAIL | WHAT {cfg['_error']} | FIX correct the project configuration and rerun")
        return 2
    reports = Path(root) / gitdiff.git(root, "rev-parse", "--git-dir").strip() / "aldente"
    reports.mkdir(parents=True, exist_ok=True)
    print(f"aldente ci: base {gitdiff.resolve_base(root, base) or '(none, whole tree)'}"
          + ("; commands inferred, run `aldente init` to pin them" if cfg.get("_inferred") else ""))
    if _run_gates(root, cfg, base, selection.only, proof_text):
        return 1
    if selection.only in ("guard", "quality", "rules"):
        return 0
    names, ui_gate = _plan(cfg, selection.only, selection.fast)
    if _run_commands(root, cfg, names, reports):
        return 1
    return ui_audit.run(root, cfg) if ui_gate else 0


def run(root, cfg, base, selection, proof_text=""):
    if selection.only is not None or selection.fast:
        return _run(root, cfg, base, selection, proof_text)
    digest = gitdiff.digest(root, base)[0]
    status = 1
    try:
        status = _run(root, cfg, base, selection, proof_text)
        return status
    finally:
        record(root, digest, status)
