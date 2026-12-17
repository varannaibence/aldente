"""Run regression and review checks against isolated Git revisions."""
import json
import shutil

import gitdiff
import afk_agents as ag
import afk_workspace as ws
from config import match


def redgreen(ctx, cand, built, paths):
    """For a bug: a changed test file, run by a plain test-runner command, fails on the old code and passes on the new."""
    if str(cand.get("kind")) not in ("bug", "feature"):
        return None
    tests = [p for p in paths if match(p, ctx.cfg["paths"]["tests"])]
    argv, why = ag.safe_argv(built.get("test_cmd"), ctx.cfg)
    if not tests or argv is None:
        return f"a bug fix needs a changed test and test_cmd as a plain test-runner call that runs it (V5): {why or 'no test file changed'}"
    if not ag.runs_test(argv, tests):
        return f"test_cmd `{' '.join(argv)}` does not run any changed test ({', '.join(tests)}) (V5)"
    base = ws.detached(ctx.wt, "HEAD", ctx.scratch)
    try:
        for p in tests:
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ctx.wt / p, base / p)
        rc_base, _ = ag.run_boxed(argv, base)
    finally:
        ws.drop(ctx.wt, base)
    rc_head, out = ag.run_boxed(argv, ctx.wt)
    if rc_base == 0:
        return f"`{' '.join(argv)}` passes without the fix, so it does not prove the bug (V5)."
    return None if rc_head == 0 else f"`{' '.join(argv)}` still fails with the fix:\n{out[-2000:]}"


def reproduces(ctx, finding, base):
    """True when the repro fails on the change and passes on the comparison commit (W4)."""
    argv, _ = ag.safe_argv(finding.get("repro_cmd"), ctx.cfg)
    files = finding.get("repro_files") if isinstance(finding.get("repro_files"), dict) else {}
    if argv is None:
        return False
    results = []
    for rev in ("HEAD", base):
        box = ws.detached(ctx.wt, rev, ctx.scratch)
        try:
            for p, content in files.items():
                target = (box / str(p)).resolve()
                if box.resolve() in target.parents and isinstance(content, str):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content)
            results.append(ag.run_boxed(argv, box, 300)[0])
        finally:
            ws.drop(ctx.wt, box)
    return results[0] != 0 and results[1] == 0


def regressions(ctx, data, base):
    for finding in data["findings"]:
        if isinstance(finding, dict) and finding.get("severity") == "blocking" and reproduces(ctx, finding, base):
            yield f"{finding.get('where')}: {finding.get('problem')}"


def review_brief(ctx, template, cand, ci_out, base):
    contract = review_contract(cand)
    if base:
        patch = gitdiff.git(ctx.wt, "diff", "--stat", "--patch", base, ctx.head)
        contract = (f"FINAL FEATURE REVIEW. Inspect git diff {base} {ctx.head} in this checkout. "
                    "Check integration, omissions from the original request and regressions across steps. "
                    "Reject any missing outcome even if every planned check passes.\n" + contract)
        template = template.replace("the parent commit", f"the feature base {base}")
    else:
        patch = gitdiff.git(ctx.wt, "show", "--stat", "--patch", "HEAD")
    if len(patch) > 12000:
        patch = "Excerpt only. Read the complete diff with git.\n" + patch[-12000:]
    return template.format(title=cand.get("title"), contract=contract, ci=ci_out[-1500:], patch=patch)


def review_contract(cand):
    if "feature" not in cand:
        return ""
    return (f"Feature: {cand['feature']}\nStep checks: {json.dumps(cand['checks'], ensure_ascii=False)}\n"
            "Inspect each step check independently in the committed code and tests. Include an acceptance "
            'object alongside findings, keyed by every check ID, e.g. "acceptance": {"c1": {"pass": true, '
            '"evidence": "path:line and observed behavior"}}. Use false for missing behavior or insufficient proof.')


def acceptance_failures(cand, data):
    if "feature" not in cand:
        return []
    verdicts = data.get("acceptance")
    checks = {c["id"]: c["check"] for c in cand["checks"]}
    if not isinstance(verdicts, dict) or verdicts.keys() != checks.keys():
        return None
    failures = []
    for key, verdict in verdicts.items():
        if not isinstance(verdict, dict) or not isinstance(verdict.get("pass"), bool):
            return None
        evidence = verdict.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            return None
        if not verdict["pass"]:
            failures.append(f"{checks[key]}: {evidence}")
    return failures
