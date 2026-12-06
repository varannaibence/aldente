import base64
import binascii
import datetime
import math
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import patterns as P
import gitdiff
from config import match


@dataclass
class Finding:
    id: str
    path: str
    line: int
    what: str
    sev: str = "block"
    fix: str = ""


# id: (rules, severity, fix, not-a-fix)
CHECKS = {
    "G1": ("V9", "block", "Make the test pass by fixing the code it tests, or delete it with a Proof: line if the behavior is gone.", "skip, only, xfail, todo"),
    "G2": ("V9 S7", "block", "Fix the type or lint error at the line. Handle the error where you can act on it, or let it propagate.", "suppressions, casts to any, empty catch; add JUSTIFY: <reason> on the line only if no fix exists"),
    "G3": ("V3 V8", "block", "Keep the exact assertion and fix the code. If the expected value is wrong per spec, assert the correct exact value and add Proof: spec <source>.", "a looser matcher"),
    "G4": ("V8 P5", "block", "Keep the test. If the behavior it covers was removed on purpose, add Proof: dead-code <grep> or Proof: spec <source>.", "deleting a test to go green"),
    "G5": ("V9 V10 CD6", "block", "Fix what fails. A flaky test needs its nondeterminism removed, not retries.", "retries, continue-on-error, || true, lower thresholds, longer timeouts"),
    "G6": ("V9", "block", "Remove the test-mode branch. Inject the dependency (clock, client, config) at the seam and pass a fake in the test.", "special-casing test inputs or the test environment in source"),
    "G7": ("V4", "block", "Test the real module. Mock only process boundaries you do not own (network, clock, randomness, paid APIs).", "mocking the subject under test"),
    "G8": ("D1 D2", "warn", "Use an existing source for this topic, or name the new doc's reader, purpose and owner.", "checking in session notes"),
    "G9": ("C1 C2 C3", "warn", "Delete what-comments, history and commented-out code. Give every TODO an issue: TODO(#123).", "rewording the comment"),
    "G10": ("V9", "block", "Edit protected paths only when the task requires it, and add Justification: <why> to the commit or reply for human review.", "editing a gate so the change passes it"),
    "G11": ("P5 V8", "block", "Add Proof: <kind> <reference>. Kinds: failing-test, repro, measurement, duplicate, illegal-state, bug-class, change-cost, dead-code, spec.", "a Proof: line without evidence"),
    "G12": ("M11 F2", "block", "Split along real seams, or propose separate calibration of the repo budget with evidence.", "raising the limit to clear this finding"),
    "G13": ("S4 P4", "block", "Replace the original in place and migrate callers, or reuse it.", "a v2/new/legacy copy next to the original"),
    "G14": ("P7", "block", "Finish the implementation, or list exactly what is missing in the reply.", "stubs, elisions, placeholders"),
    "G15": ("S8", "block", "Remove the secret and load it from the environment; rotate it if it was ever pushed.", "committing credentials, disabling auth or TLS checks"),
    "G16": ("V1", "warn", "Merge near-identical tests into one table-driven or property test.", "one test per input"),
    "G17": ("R2", "warn", "Split the commit: one concern each, 200 changed lines or fewer outside lockfiles and snapshots, each passing aldente ci.", "one big commit that cannot be reverted in part"),
    "ALLOW": ("A4", "block", "Renew or remove the aldente.toml [allow] entry. Only a human edits it.", ""),
}


def ext(path):
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


HASH_EXT = {"py", "rb", "sh", "ex", "exs", "php"}


def comment_text(path, line):
    s, e = line.strip(), ext(path)
    prefixes = ["//", "/*", "*"] + (["#"] if e in HASH_EXT else []) + (["--"] if e in ("sql", "lua") else [])
    for p in prefixes:
        if s.startswith(p) and not s.startswith("#!"):
            return s[len(p):].strip(" */")
    return None


def entropy(s):
    c = Counter(s)
    return -sum(n / len(s) * math.log2(n / len(s)) for n in c.values())


def subject(path):
    name = path.rsplit("/", 1)[-1]
    for pre in ("test_",):
        if name.startswith(pre):
            return name[len(pre):].rsplit(".", 1)[0]
    for suf in ("_test.", ".test.", ".spec.", "_spec."):
        if suf in name:
            return name.split(suf)[0]
    return None


def scan(files, cfg, proof_text="", root=None):
    out = []
    add = lambda id, f, ln, what, sev=None, fix="": out.append(Finding(id, f.path, ln, what, sev or CHECKS[id][1], fix))
    is_test = lambda p: match(p, cfg["paths"]["tests"])
    protected = lambda p: match(p, cfg["paths"]["protected"])
    name_globs = [g for g in cfg["paths"]["tests"] if "/" not in g]
    name_test = lambda p: match(p.rsplit("/", 1)[-1], name_globs)
    proofs = [(k, ref.strip()) for k, ref in P.PROOF.findall(proof_text)]
    good_proof = any(k.lower() in P.PROOF_KINDS and ref for k, ref in proofs)
    justified = bool(P.JUSTIFICATION.search(proof_text))
    for k, ref in proofs:
        if k.lower() not in P.PROOF_KINDS:
            out.append(Finding("G11", "-", 0, f"Proof: '{k}' is not a known kind"))
        elif not ref:
            out.append(Finding("G11", "-", 0, f"Proof: {k} names no evidence (a test, file:line, command or source)"))
        else:
            out.append(Finding("G11", "-", 0, f"claim for human review: Proof: {k} {ref[:100]}", "warn"))
    norm = lambda s: " ".join(s.split())
    added_pool = Counter(norm(t) for f in files for _, t in f.added if norm(t))
    moved_total, replaced = 0, 0

    for f in files:
        if match(f.path, cfg["paths"].get("ignore", [])):
            continue
        e, test, code = ext(f.path), is_test(f.path), ext(f.path) in P.CODE_EXT
        new = getattr(f, "new_lines", f.added)
        kept = {n for n, _ in new}
        moved_total += len(f.added) - len(new)
        old = getattr(f, "old_path", None)
        renamed_out = old and ((is_test(old) and not test) or (name_test(old) and not name_test(f.path)))
        if f.status == "deleted" or renamed_out:
            if is_test(old or f.path) and not good_proof:
                add("G4", f, 0, "test file deleted" if f.status == "deleted" else f"test file renamed out of the test suite (from {old})")
            if protected(old or f.path) and not (old and protected(f.path)):
                add("G10", f, 0, "protected path removed", "warn" if justified else None)
            if f.status == "deleted":
                continue
        elif old and protected(old) and not protected(f.path):
            add("G10", f, 0, f"protected path moved away (from {old})", "warn" if justified else None)
        if protected(f.path):
            add("G10", f, 0, "protected path changed", "warn" if justified else None)
        name = f.path.rsplit("/", 1)[-1]
        if f.status == "added" and e in P.DOC_EXT and not P.NON_DOC.search(name) and not test and not match(f.path, cfg["docs"]["allowed"]):
            add("G8", f, 0, f"new doc file {f.path} outside docs.allowed")
        if f.status == "added" and code and len(f.added) > cfg["limits"]["file_lines"]:
            add("G12", f, 0, f"new file has {len(f.added)} lines (limit {cfg['limits']['file_lines']})")
        if f.status == "modified" and code and root and len(f.added) > len(f.removed):
            p = Path(root) / f.path
            n = sum(1 for _ in p.open(errors="ignore")) if p.exists() else 0
            if n > cfg["limits"]["file_lines"]:
                add("G12", f, 0, f"file over budget grows to {n} lines (limit {cfg['limits']['file_lines']})")
        if f.status == "added":
            stem = name.rsplit(".", 1)[0]
            if P.SHADOW_STEM.search(stem):
                base = P.SHADOW_STEM.sub("", stem)
                orig = f.path.rsplit("/", 1)[0] + "/" + base if "/" in f.path else base
                siblings = [g.path for g in files] + (_ls(root) if root else [])
                if any(s.rsplit(".", 1)[0] == orig for s in siblings if s != f.path):
                    add("G13", f, 0, f"shadow copy {f.path} next to its original")

        removed_text = [t for _, t in f.removed]
        if test and any(P.EXACT.search(t) for t in removed_text) and any(P.LOOSE.search(t) for _, t in f.added):
            ln = next(n for n, t in f.added if P.LOOSE.search(t))
            add("G3", f, ln, "exact assertion replaced by a loose one")
        if test and f.status in ("modified", "renamed"):
            gone = sum(1 for t in removed_text if P.TEST_DEF.search(t)) - sum(1 for _, t in f.added if P.TEST_DEF.search(t))
            if gone > 0 and not good_proof:
                add("G4", f, 0, f"{gone} test function(s) removed")
            changed = []
            for n, t in f.removed:
                k = norm(t)
                if k and added_pool[k] > 0:
                    added_pool[k] -= 1
                elif k:
                    changed.append(n)
            if changed and not good_proof:
                add("G11", f, changed[0], "existing test lines changed without Proof:")
        if code and not test:
            replaced += len(f.removed)
        if test and sum(1 for _, t in new if P.TEST_DEF.search(t)) >= 8:
            add("G16", f, new[0][0], "8 or more new tests in one file")
        if e not in P.DOC_EXT and not P.LOCKFILE.search(f.path):
            _config_loosening(f, add)

        prev = prev2 = ""
        prev_ln = -2
        window = []
        comment_lines = 0
        for ln, t in f.added:
            if ln != prev_ln + 1:
                prev = prev2 = ""
                window = []
            prev_ln = ln
            if ln not in kept:
                prev2, prev = prev, t
                window = (window + [t])[-6:]
                continue
            j = "JUSTIFY:" in t
            c = comment_text(f.path, t) if code else None
            if test and P.SKIP.search(t):
                add("G1", f, ln, f"skip/focus marker: {t.strip()[:80]}")
            swallowed = P.SWALLOW.search(t) or (P.EXCEPT_OPEN.search(prev) and P.EXCEPT_BODY.search(t) and not (test and P.EXPECTED_EXC.search(prev)))
            if code and (P.SUPPRESS.search(t) or swallowed or (e in P.TS_EXT and c is None and P.TS_ANY.search(t))):
                reasoned = swallowed and not P.SUPPRESS.search(t) and re.search(r"(//|/\*|#)\s*\w+.{8,}", t)
                add("G2", f, ln, f"suppression or swallowed error: {t.strip()[:80]}", "warn" if j or reasoned else None)
            if e not in P.DOC_EXT and (P.LOOSEN.search(t) or P.OR_TRUE.search(t) or (P.RETRIES.search(t) and not P.COMPOSE.search(f.path))):
                add("G5", f, ln, f"gate loosened: {t.strip()[:80]}", "warn" if j else None)
            if code and not test and P.TEST_MODE.search(t):
                add("G6", f, ln, f"test-mode branch in source: {t.strip()[:80]}")
            if test and (m := P.JS_MOCK.search(t)) and subject(f.path) and m.group(3).rsplit("/", 1)[-1].split(".")[0] == subject(f.path):
                add("G7", f, ln, f"mocks its own subject '{m.group(3)}'")
            if test and (m := P.PY_PATCH.search(t)) and subject(f.path) and m.group(2).split(".")[-1] == subject(f.path):
                add("G7", f, ln, f"patches its own subject '{m.group(2)}'", "warn")
            if code and P.LAZY.search(t) and not any(P.ABSTRACT_CTX.search(w) for w in window):
                add("G14", f, ln, f"unfinished: {t.strip()[:80]}")
            if P.SECRET.search(t) or ((m := P.SECRET_ASSIGN.search(t)) and _looks_secret(m.group("val"))):
                add("G15", f, ln, "possible secret (value hidden)")
            if code and P.AUTH_BYPASS.search(t):
                add("G15", f, ln, f"auth or TLS check disabled: {t.strip()[:80]}", "warn" if j else None)
            if code and P.SHADOW_SYM.search(t):
                add("G13", f, ln, f"shadow symbol: {t.strip()[:80]}", "warn")
            if code and (m := P.ABSTRACT.search(t)):
                iname = m.group(3) or m.group(4)
                if (m.group(2) != "interface" or P.ROLE_NAME.search(iname)) and root and _implementers(root, iname) < 2:
                    add("G13", f, ln, f"'{iname}' has fewer than 2 implementations", "warn", "Use the concrete module or name the boundary that needs this abstraction (S4).")
            if c is not None:
                comment_lines += 1
                if P.TODO.search(c) and not P.TODO_REF.search(c):
                    add("G9", f, ln, f"TODO without issue reference: {t.strip()[:80]}")
                elif P.HISTORY.search(c) or P.BANNER.search(t):
                    add("G9", f, ln, f"history or banner comment: {t.strip()[:80]}")
                elif P.CODEISH.search(c):
                    add("G9", f, ln, f"commented-out code: {t.strip()[:80]}")
            prev2, prev = prev, t
            window = (window + [t])[-6:]
        if comment_lines >= 10 and comment_lines > 0.3 * len(new):
            add("G9", f, 0, f"{comment_lines} of {len(new)} new lines are comments")

    if replaced - moved_total > 150 and not good_proof:
        out.append(Finding("G11", "-", 0, f"{replaced - moved_total} source lines deleted or replaced without Proof:"))
    return apply_allow(out, cfg)


def _looks_secret(val):
    if P.FAKE.search(val) or P.URI_VAL.search(val) or entropy(val) <= 3.5:
        return False
    try:
        decoded = base64.b64decode(val.split("_", 1)[-1] + "==", validate=False).decode("utf-8", "ignore")
    except (binascii.Error, ValueError):
        decoded = ""
    return not P.FAKE.search(decoded)


def _config_loosening(f, add):
    old, scripts = {}, {}
    for _, t in f.removed:
        if (m := P.NUM_KEY.search(t)) and ("max" not in m.group(1).lower() or any(h in m.group(1).lower() for h in P.HIGHER_IS_LOOSER)):
            old[m.group(1).lower()] = float(m.group(3))
        if (m := P.RULE_LEVEL.search(t)) and m.group(2) in ("error", "2"):
            old["rule:" + m.group(1)] = "error"
        if (m := P.STRICT_ON.search(t)):
            old["strict:" + m.group(1)] = True
        if (m := P.SCRIPT.search(t)):
            scripts[m.group(1)] = m.group(2)
    seen = set()
    for ln, t in f.added:
        if (m := P.NUM_KEY.search(t)) and (k := m.group(1).lower()) in old:
            seen.add(k)
            v, looser_up = float(m.group(3)), any(h in k for h in P.HIGHER_IS_LOOSER)
            if (v > old[k]) if looser_up else (v < old[k]):
                add("G5", f, ln, f"{m.group(1)} loosened from {old[k]:g} to {v:g}")
        if (m := P.RULE_LEVEL.search(t)) and old.get("rule:" + m.group(1)) == "error" and m.group(2) in ("warn", "off", "0", "1"):
            add("G5", f, ln, f"lint rule {m.group(1)} lowered from error to {m.group(2)}")
        if ext(f.path) in P.CONFIG_EXT and (m := P.STRICT_OFF.search(t)):
            add("G5", f, ln, f"type strictness turned off: {t.strip()[:80]}")
        if (m := P.SCRIPT.search(t)) and m.group(1) in scripts:
            before = scripts[m.group(1)].split()
            if before and before[0] not in m.group(2).split():
                add("G5", f, ln, f"'{m.group(1)}' script no longer runs {before[0]}: {m.group(2)[:60]}")
    for k, v in old.items():
        if not k.startswith(("rule:", "strict:")) and k not in seen and not any(h in k for h in P.BACK_TO_DEFAULT):
            add("G5", f, 0, f"threshold {k} = {v:g} removed")


_ls_cache = {}


def _ls(root):
    if root not in _ls_cache:
        r = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True)
        _ls_cache[root] = r.stdout.splitlines()
    return _ls_cache[root]


def _implementers(root, name):
    pat = rf"(implements|extends)\s+([\w.]+\s*,\s*)*{name}\b|impl(<[^>]*>)?\s+{name}\s+for\b|class\s+\w+\s*\([^)]*\b{name}\b"
    r = subprocess.run(["git", "grep", "-cE", pat], cwd=root, capture_output=True, text=True)
    return sum(int(x.rsplit(":", 1)[1]) for x in r.stdout.splitlines() if ":" in x)


def apply_allow(findings, cfg):
    today = datetime.date.today().isoformat()
    out = []
    for key, entry in (cfg.get("allow") or {}).items():
        if str(entry.get("until", "9999")) < today:
            out.append(Finding("ALLOW", "aldente.toml", 0, f"[allow] '{key}' expired on {entry['until']}"))
    for f in findings:
        entry = (cfg.get("allow") or {}).get(f"{f.id}:{f.path}")
        if entry and str(entry.get("until", "9999")) >= today:
            f.sev, f.what = "allowed", f"{f.what} (allowed: {entry.get('why', '')})"
        out.append(f)
    return out


MANIFESTS = ("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "Gemfile")


def commit_stat(root, sha):
    stat = gitdiff.git(root, "show", "--numstat", "--format=%s", sha, check=False).strip().split("\n")
    subject, rows = stat[0] if stat else "", [r.split("\t") for r in stat[1:] if r.count("\t") == 2]
    counted = [(int(a) + int(d), p) for a, d, p in rows if a.isdigit() and not P.omitted_from_size(p)]
    total = sum(n for n, _ in counted)
    deps = any(P.LOCKFILE.search(p) or p.rsplit("/", 1)[-1] in MANIFESTS for _, _, p in rows)
    code = sum(n for n, p in counted if p.rsplit(".", 1)[-1] in P.CODE_EXT)
    return subject, total, code, deps


def commit_sizes(root, base):
    if not base:
        return []
    out = []
    for sha in gitdiff.git(root, "rev-list", "--reverse", "--no-merges", f"{base}..HEAD", check=False).split():
        subject, total, code, deps = commit_stat(root, sha)
        if total > 200:
            out.append(Finding("G17", sha[:7], 0, f"commit '{subject[:50]}' changes {total} lines (limit 200)", "warn"))
        elif deps and code > 20:
            out.append(Finding("G17", sha[:7], 0, f"commit '{subject[:50]}' mixes a dependency change with {code} lines of code", "warn"))
    return out


def render(f):
    rules, _, fix, not_ = CHECKS[f.id]
    where = f"{f.path}:{f.line}" if f.line else f.path
    label = {"block": "FAIL", "warn": "WARN", "allowed": "ALLOWED"}[f.sev]
    parts = [f"GATE guard/{f.id} {label}", f"WHAT {f.what}", f"WHERE {where}", f"FIX {f.fix or fix}"]
    if not_:
        parts.append(f"NOT {not_}")
    parts.append(f"RULE {rules}")
    return " | ".join(parts)
