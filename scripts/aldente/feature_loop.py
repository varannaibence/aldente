"""`aldente loop "<feature>"`: one feature built on its own, isolated on loop/<slug> in its own worktree and lock, so
several features run side by side. A fresh planner splits the feature into small ordered steps; every step goes
through the afk machinery (build, verify, commit, QA, review). The loop is code, not an agent: it never decides it is
done early, and it stops at the first step it cannot keep, because the later steps build on it."""
import sys
import time

import afk_loop as L
import gitdiff
import journey

ARGS = [
    ("feature", {"nargs": "*", "help": "what to build, in the person's words"}),
    ("--journey", {"help": "verify and fix one named journey from the owner brief"}),
    ("--hours", {"type": float, "default": 2.0}),
    ("--rounds", {"type": int, "help": "fix attempts per step (default 2, or 1 for a named journey)"}),
    ("--max-steps", {"type": int, "default": 8}),
    ("--planner", {"action": "append", "help": "read-only planner agent command"}),
    ("--builder", {"help": "agent command that edits files"}),
    ("--reviewer", {"action": "append", "help": "read-only reviewer agent command (repeatable)"}),
    ("--qa", {"help": "QA agent command for a web app"}),
    ("--timeout", {"type": int, "default": 1800, "help": "seconds per agent call (never past the deadline)"}),
    L.GOAL_ARG,
]


def slug(text):
    return "-".join("".join(c.lower() if c.isalnum() else " " for c in text).split())[:40] or "feature"


def steps(data, feature, limit):
    """The planner's steps as build candidates, each with its acceptance checks as the definition of done."""
    out = []
    for i, s in enumerate((data or {}).get("steps") or []):
        if not isinstance(s, dict) or not s.get("title"):
            continue
        checks = [{"id": f"c{k + 1}", "check": str(a)} for k, a in enumerate(s.get("acceptance") or []) if str(a).strip()][:4]
        out.append({"title": str(s["title"])[:100], "kind": str(s.get("kind") or "feature"), "needs_human": s.get("needs_human") is True,
                    "evidence": f"step {i + 1} of the feature '{feature[:80]}': {str(s.get('why') or '')[:200]}", "checks": checks, "size": s.get("size")})
    return out[:limit]


def plan(ctx, feature):
    """A fresh read-only planner splits the feature. Raises SystemExit when it gives no usable plan."""
    files = "\n".join(gitdiff.git(ctx.wt, "ls-files").splitlines()[:300])
    brief = L.BRIEFS["planner"].format(goal=ctx.goal, feature=feature, files=files)
    data, out = L.agent(ctx, ctx.agents["scouts"][0], brief, ctx.wt, "plan")
    moved = L.after_agent(ctx)
    found = [] if moved else steps(data, feature, ctx.a.max_steps)
    if not found:
        raise SystemExit("the planner gave no usable steps: " + (moved or (out.strip().splitlines() or ["no output"])[-1][:200]))
    return found


def body(ctx, log, feature):
    if L.prepare(ctx, log):
        return 1
    todo = [ctx.a.journey.candidate(ctx.a.journey_failure)] if ctx.a.journey else plan(ctx, feature)
    print(f"aldente loop: {len(todo)} step(s) for '{feature[:60]}' on {ctx.branch}", file=sys.stderr)
    for i, step in enumerate(todo):
        if step["needs_human"] or time.time() > ctx.deadline:
            status, why, sha = "parked", "needs a human decision (A5)" if step["needs_human"] else "out of time", "-"
        else:
            status, why, sha = L.tried(ctx, step)
        log(status, f"{ctx.branch}: {step['title']}", why, sha)
        if status != "kept":
            for rest in todo[i + 1:]:
                log("parked", f"{ctx.branch}: {rest['title']}", f"blocked: step {i + 1} ended {status}")
            return 1
    return 0


def run(root, cfg, a):
    feature = " ".join(a.feature).strip()
    if bool(feature) == bool(a.journey):
        print("aldente loop: pass a feature description or --journey TITLE", file=sys.stderr)
        return 2
    if a.journey:
        a.journey = journey.select(root, cfg, a.journey)
        feature = a.journey.title
    if a.rounds is None:
        a.rounds = 1 if a.journey else 2
    a.scout, a.max_commits = a.planner, a.max_steps
    name = slug(feature)
    return L.start(root, cfg, a, lambda ctx, log: body(ctx, log, feature), name)

