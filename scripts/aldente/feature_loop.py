"""`aldente loop "<feature>"`: one feature built on its own, isolated on loop/<slug> in its own worktree and lock, so
several features run side by side. A fresh planner splits the feature into small ordered steps; every step goes
through the afk machinery (build, verify, commit, QA, review). The loop is code, not an agent: it never decides it is
done early, and it stops at the first step it cannot keep, because the later steps build on it."""
import sys
import time

import afk_agents as ag
import afk_loop as L
import gitdiff
import journey
import qa

SPECIALTIES = {
    "backend": "Check permissions, input validation, persistence and error responses.",
    "frontend": "Check accessibility, loading, empty and error states, and retry behavior.",
    "integration": "Exercise the real entry point and verify both sides of the shared contract.",
    "general": "Follow the existing module boundaries and verify the requested behavior.",
}

ARGS = [
    ("feature", {"nargs": "*", "help": "what to build, in the person's words"}),
    ("--journey", {"help": "verify and fix one named journey from the owner brief"}),
    ("--hours", {"type": float, "default": 2.0}),
    ("--rounds", {"type": int, "help": "fix attempts per step (default 2, or 1 for a named journey)"}),
    ("--max-steps", {"type": int, "default": 8}),
    ("--planner", {"action": "append", "help": "read-only planner agent command"}),
    ("--builder", {"help": "agent command that edits files"}),
    L.FIXER_ARG,
    ("--reviewer", {"action": "append", "help": "read-only reviewer agent command (repeatable)"}),
    ("--qa", {"help": "QA agent command for a web app"}),
    ("--timeout", {"type": int, "default": 1800, "help": "seconds per agent call (never past the deadline)"}),
    L.GOAL_ARG,
]


def slug(text):
    return "-".join("".join(c.lower() if c.isalnum() else " " for c in text).split())[:40] or "feature"


def steps(data, feature, limit):
    """The planner's steps as build candidates, each with its acceptance checks as the definition of done."""
    raw = (data or {}).get("steps")
    if not isinstance(raw, list):
        return []
    if len(raw) > limit:
        raise SystemExit(f"plan has {len(raw)} steps and exceeds --max-steps {limit}")
    out = []
    for i, step in enumerate(raw, 1):
        if not valid_step(step):
            raise SystemExit(f"invalid step {i}: check title, specialty, kind, needs_human and 1-4 acceptance checks")
        checks = [{"id": f"c{k}", "check": text.strip()} for k, text in enumerate(step["acceptance"], 1)]
        specialty = step.get("specialty", "general")
        out.append({"specialty": specialty, "focus": SPECIALTIES[specialty], "title": step["title"].strip(), "kind": step.get("kind", "feature"),
                    "needs_human": step.get("needs_human", False), "feature": feature,
                    "evidence": f"step {i} of the feature '{feature[:80]}': {str(step.get('why') or '')[:200]}",
                    "checks": checks, "size": step.get("size")})
    return out


def valid_step(step):
    if not isinstance(step, dict) or not isinstance(step.get("title"), str) or not step["title"].strip():
        return False
    if step.get("kind", "feature") not in ("feature", "test", "refactor", "bug"):
        return False
    if step.get("specialty", "general") not in tuple(SPECIALTIES):
        return False
    checks = step.get("acceptance")
    return (isinstance(step.get("needs_human", False), bool)
            and isinstance(checks, list) and 1 <= len(checks) <= 4
            and all(isinstance(text, str) and text.strip() for text in checks))


def plan(ctx, feature):
    """A fresh read-only planner splits the feature. Raises SystemExit when it gives no usable plan."""
    files = "\n".join(gitdiff.git(ctx.wt, "ls-files").splitlines()[:300])
    brief = L.BRIEFS["planner"].format(goal=ctx.goal, feature=feature, files=files, limit=ctx.a.max_steps)
    data, out = L.agent(ctx, ctx.agents["planner"][0], brief, ctx.wt, "plan")
    moved = L.after_agent(ctx)
    found = [] if moved else steps(data, feature, ctx.a.max_steps)
    if not found:
        raise SystemExit("the planner gave no usable steps: " + (moved or (out.strip().splitlines() or ["no output"])[-1][:200]))
    return found


def assign(ctx, step):
    """Select a trusted command only when a planned step needs its specialty."""
    role = step["specialty"]
    configured = (ctx.cfg.get("afk") or {}).get("specialists", {})
    if not isinstance(configured, dict):
        raise SystemExit("use an [afk.specialists] table")
    commands = [] if ctx.a.builder else ag.command_list(configured.get(role))
    cache = ctx.agents.setdefault("specialists", {})
    if commands and role not in cache:
        if not isinstance(commands, list) or not all(isinstance(c, str) and c.strip() for c in commands):
            raise SystemExit(f"invalid command list for [afk.specialists] {role}")
        working, errors = ag.probe(role, commands, ctx.root, ctx.profiles["readonly"], ctx.evidence)
        if moved := L.after_agent(ctx):
            raise SystemExit(moved)
        for error in errors:
            print(f"WARN skipping {error}", file=sys.stderr)
        cache[role] = working[0] if working else None
    ctx.evidence.event("assignment", title=step["title"], specialty=role, specialist=bool(cache.get(role)))
    return cache.get(role) or ctx.agents["builder"]


def build_step(ctx, step):
    if ctx.a.journey:
        return L.tried(ctx, step)
    default = ctx.agents["builder"]
    ctx.agents["builder"] = assign(ctx, step)
    try:
        return L.tried(ctx, step)
    finally:
        ctx.agents["builder"] = default


def final_check(ctx, feature, todo, base):
    if time.time() >= ctx.deadline:
        return "out of time before final review"
    rc, output = L.ci_check(ctx, label="ci-feature", base=base)
    if rc:
        return "feature CI failed: " + output[-1000:]
    checks = [{"id": "feature", "check": feature}]
    for i, step in enumerate(todo, 1):
        for check in step["checks"]:
            checks.append({"id": f"s{i}-{check['id']}", "check": f"{step['title']}: {check['check']}"})
    if ctx.qa:
        problems, verdict = qa.check(ctx, L.BRIEFS, checks)
        if problems or not verdict:
            return "feature QA failed: " + " ".join(problems)
    candidate = {"feature": feature, "title": feature, "checks": checks}
    for _ in range(2):
        valid, blocking = L.review(ctx, candidate, output, base)
        if blocking:
            return " | ".join(blocking)
        if valid:
            return None
    return "incomplete final review"


def body(ctx, log, feature):
    if L.prepare(ctx, log):
        return 1
    base = ctx.head
    todo = [ctx.a.journey.candidate(ctx.a.journey_failure)] if ctx.a.journey else plan(ctx, feature)
    print(f"aldente loop: {len(todo)} step(s) for '{feature[:60]}' on {ctx.branch}", file=sys.stderr)
    for i, step in enumerate(todo):
        if step["needs_human"] or time.time() > ctx.deadline:
            status, why, sha = "parked", "needs a human decision (A5)" if step["needs_human"] else "out of time", "-"
        else:
            status, why, sha = build_step(ctx, step)
        log(status, f"{ctx.branch}: {step['title']}", why, sha)
        if status != "kept":
            for rest in todo[i + 1:]:
                log("parked", f"{ctx.branch}: {rest['title']}", f"blocked: step {i + 1} ended {status}")
            return 1
    if not ctx.a.journey:
        failure = final_check(ctx, feature, todo, base)
        ctx.evidence.event("feature", base=base, sha=ctx.head, passed=failure is None, reason=failure)
        if failure is not None:
            log("parked", f"{ctx.branch}: final review", failure)
            return 1
        ctx.approved = True
        print(f"Feature verified: {ctx.head}")
    return 0


def run(root, cfg, a):
    feature = " ".join(a.feature).strip()
    if bool(feature) == bool(a.journey):
        print("aldente loop: pass a feature description or --journey TITLE", file=sys.stderr)
        return 2
    if not 1 <= a.max_steps <= 8:
        print("aldente loop: --max-steps must be between 1 and 8", file=sys.stderr)
        return 2
    if a.journey:
        a.journey = journey.select(root, cfg, a.journey)
        feature = a.journey.title
    if a.rounds is None:
        a.rounds = 1 if a.journey else 2
    a.max_commits = a.max_steps
    name = slug(feature)
    return L.start(root, cfg, a, lambda ctx, log: body(ctx, log, feature), name)
