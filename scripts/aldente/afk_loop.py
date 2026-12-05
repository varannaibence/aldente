"""Self-managed AFK loop. It trusts no agent: it checks HEAD, the branch and the person's checkout, verifies with its own code, and keeps a review finding only when its repro fails on the change and passes on the parent."""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import afk
import afk_agents as ag
import gitdiff
import patterns as P
import qa
from config import match

PACK = Path(__file__).resolve().parents[2]
TOOL = [sys.executable, str(PACK / "scripts" / "aldente")]
MANIFESTS = ("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "Gemfile", "pom.xml", "build.gradle", "requirements.txt")
GOAL_ARG = ("--goal", {"help": f"what the run aims at: {', '.join(g for g in afk.GOALS if g != 'any')}, or your own words"})
ARGS = [
    GOAL_ARG,
    ("--hours", {"type": float, "default": 2.0}),
    ("--max-commits", {"type": int, "default": 10}),
    ("--rounds", {"type": int, "default": 2, "help": "fix attempts per candidate after a failed check or review"}),
    ("--builder", {"help": "agent command that edits files; prompt on stdin, or {prompt_file}"}),
    ("--scout", {"action": "append", "help": "read-only scout agent command (repeatable)"}),
    ("--reviewer", {"action": "append", "help": "read-only reviewer agent command, ideally another model family (repeatable)"}),
    ("--qa", {"help": "QA agent command that drives the running app with playwright-cli"}),
    ("--timeout", {"type": int, "default": 1800, "help": "seconds per agent call (never past the deadline)"}),
]
SCOUT_SHARE = 3  # a scout only reads, so it gets a third of --timeout: one hung scout held a real round for 30 minutes
BRIEFS = json.loads((PACK / "data" / "afk-briefs.json").read_text())


class Tampered(Exception):
    """An agent changed the person's own checkout or refs. The run stops."""


@dataclass
class Ctx:
    root: Path
    wt: Path
    cfg: dict
    a: object
    agents: dict
    branch: str = ""
    kept_sha: str = ""
    head: str = ""
    snapshot: str = ""
    deadline: float = 0.0
    scratch: Path = field(default_factory=lambda: Path(tempfile.mkdtemp(prefix="aldente-afk-")).resolve())
    profiles: dict = field(default_factory=dict)
    qa: dict = field(default_factory=dict)
    watch: frozenset = frozenset()
    goal: str = ""
    lenses: list = field(default_factory=list)

    def left(self):
        return max(1, min(self.a.timeout, self.deadline - time.time()))

    def ask(self, cmd, brief, cwd, profile=None):
        """One agent call followed by the HEAD and checkout checks. Returns (verdict or None, output)."""
        data, out, rc = ag.call(cmd, brief, cwd, self.left(), profile)
        moved = after_agent(self)
        return (data if rc == 0 and not moved else None), out


def after_agent(ctx):
    """Returns a reason when the agent moved HEAD or the branch (and undoes it). Raises Tampered for the person's checkout."""
    if afk.user_state(ctx.root, ctx.watch) != ctx.snapshot:
        raise Tampered("an agent changed the person's checkout or refs")
    head = gitdiff.git(ctx.wt, "rev-parse", "HEAD").strip()
    on = gitdiff.git(ctx.wt, "symbolic-ref", "-q", "HEAD", check=False).strip()
    if head != ctx.head or on != f"refs/heads/{ctx.branch}":
        gitdiff.git(ctx.wt, "checkout", "-q", "-B", ctx.branch, ctx.head)
        return "the agent committed or switched branches itself; that work was thrown away"
    return None


def agent(ctx, cmd, brief, cwd, role="readonly"):
    data, out, rc = ag.call(cmd, brief, cwd, ctx.left(), ctx.profiles.get(role))
    return (data if rc == 0 else None), out


def ci_check(ctx, proof=""):
    return sh(TOOL + ["ci", "--base", "HEAD", "--proof", proof], ctx.wt)


def sh(argv, cwd):
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return r.returncode, r.stdout + r.stderr


def worktree(ctx, rev):
    box = Path(tempfile.mkdtemp(dir=ctx.scratch)) / "box"
    gitdiff.git(ctx.wt, "worktree", "add", "-q", "--detach", str(box), rev)
    return box


def drop_worktree(ctx, box):
    gitdiff.git(ctx.wt, "worktree", "remove", "--force", str(box), check=False)


def scout(ctx):
    """Returns (buildable, [(parked, why)]) candidates. Raises SystemExit when no scout gave a usable answer.
    The lenses run at once: one after another, four real scouts took most of an hour before anything was built."""
    rc, machine = sh(TOOL + ["afk", "scout", "--base", "HEAD"], ctx.wt)
    if rc:
        raise SystemExit("aldente afk scout failed: " + (machine.strip().splitlines() or ["no output"])[-1][:200])

    def ask(i):
        cmd = ctx.agents["scouts"][i % len(ctx.agents["scouts"])]
        brief = BRIEFS["scout"].format(goal=ctx.goal, lens=ctx.lenses[i], machine=machine[-4000:])
        data, out, rc = ag.call(cmd, brief, ctx.wt, min(ctx.left(), ctx.a.timeout / SCOUT_SHARE), ctx.profiles.get("readonly"))
        return (data if rc == 0 else None), out

    with ThreadPoolExecutor(len(ctx.lenses)) as pool:
        replies = list(pool.map(ask, range(len(ctx.lenses))))
    moved = after_agent(ctx)
    found, answered, errors = [], 0, []
    for lens, (data, out) in zip(ctx.lenses, replies):
        if data is None or not isinstance(data.get("candidates"), list) or moved:
            errors.append(moved or (out.strip().splitlines() or ["no output"])[-1][:160])
            continue
        answered += 1
        found += [dict(c, lens=lens) for c in data["candidates"] if isinstance(c, dict)]
    if not answered:
        raise SystemExit("no scout gave a usable answer: " + "; ".join(errors[:2]))
    for e in errors:
        print(f"WARN a scout gave no usable answer: {e}", file=sys.stderr)
    return afk.rank((qa.monkey_candidates(ctx) if ctx.qa else []) + found)


def changed(ctx):
    gitdiff.git(ctx.wt, "add", "-A")
    rows = [r.split("\t") for r in gitdiff.git(ctx.wt, "diff", "--cached", "--numstat", "HEAD").splitlines() if r.count("\t") == 2]
    return [(afk.as_int(a, 0) + afk.as_int(d, 0), p) for a, d, p in rows]


def verify(ctx, cand, built):
    """None when the change passes, else the reason, fed back to the builder."""
    rows = changed(ctx)
    if not rows:
        return "no change was made"
    # snapshots count here: real baselines are protected (Q2), so skipping them would only let other files dodge R2
    size = sum(n for n, p in rows if not P.LOCKFILE.search(p))
    if size > 200:
        return f"change is {size} lines; the limit is 200 (R2). Make it smaller or drop the extra concern."
    banned = [p for _, p in rows if match(p, ctx.cfg["paths"]["protected"]) or p.rsplit("/", 1)[-1] in MANIFESTS or P.LOCKFILE.search(p)]
    if banned:
        return f"touches paths an unattended run may not change: {', '.join(banned)} (Q2)"
    rc, out = ci_check(ctx, str(built.get("proof") or ""))
    if rc:
        return "aldente ci failed:\n" + out[-3000:]
    return redgreen(ctx, cand, built, [p for _, p in rows])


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
    base = worktree(ctx, "HEAD")
    try:
        for p in tests:
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ctx.wt / p, base / p)
        rc_base, _ = ag.run_boxed(argv, base)
    finally:
        drop_worktree(ctx, base)
    rc_head, out = ag.run_boxed(argv, ctx.wt)
    if rc_base == 0:
        return f"`{' '.join(argv)}` passes without the fix, so it does not prove the bug (V5)."
    return None if rc_head == 0 else f"`{' '.join(argv)}` still fails with the fix:\n{out[-2000:]}"


def review(ctx, cand, ci_out):
    """Returns (valid reviewer count, confirmed blocking findings). Every reviewer works in its own throwaway worktree."""
    patch = gitdiff.git(ctx.wt, "show", "--stat", "--patch", "HEAD")[-12000:]
    valid, confirmed = 0, []
    for cmd in ctx.agents["reviewers"]:
        box = worktree(ctx, "HEAD")
        try:
            data, _ = agent(ctx, cmd, BRIEFS["reviewer"].format(title=cand.get("title"), ci=ci_out[-1500:], patch=patch), box)
        finally:
            drop_worktree(ctx, box)
        after_agent(ctx)
        if data is None or not isinstance(data.get("findings"), list):
            continue
        valid += 1
        confirmed += [f"{f.get('where')}: {f.get('problem')}" for f in data["findings"] if isinstance(f, dict) and f.get("severity") == "blocking" and reproduces(ctx, f)]
    return valid, confirmed


def reproduces(ctx, finding):
    """True when the repro fails on the change and passes on its parent (W4)."""
    argv, _ = ag.safe_argv(finding.get("repro_cmd"), ctx.cfg)
    files = finding.get("repro_files") if isinstance(finding.get("repro_files"), dict) else {}
    if argv is None:
        return False
    results = []
    for rev in ("HEAD", "HEAD~1"):
        box = worktree(ctx, rev)
        try:
            for p, content in files.items():
                target = (box / str(p)).resolve()
                if box.resolve() in target.parents and isinstance(content, str):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content)
            results.append(ag.run_boxed(argv, box, 300)[0])
        finally:
            drop_worktree(ctx, box)
    return results[0] != 0 and results[1] == 0


def commit(ctx, cand, built):
    msg = str(built.get("commit_message") or f"fix: {cand.get('title', 'afk change')}")[:72]
    body = "\n".join(t for t in (str(built.get("summary") or ""), "", str(built.get("proof") or ""), f"AFK-Evidence: {cand.get('evidence')}") if t is not None)
    r = subprocess.run(["git", "commit", "-q", "-m", f"{msg}\n\n{body}"], cwd=ctx.wt, capture_output=True, text=True)
    if r.returncode == 0:
        ctx.head = gitdiff.git(ctx.wt, "rev-parse", "HEAD").strip()
        return None
    return "git commit failed (a hook rejected it?):\n" + (r.stdout + r.stderr)[-2000:]


def build_once(ctx, cand, feedback, checks):
    """One builder round. Returns (built dict, failure or None)."""
    done = "\n".join(f"- {c['check']}" for c in checks) or "(no web app configured: aldente ci and review decide)"
    brief = BRIEFS["builder"].format(goal=ctx.goal, candidate=json.dumps(cand, ensure_ascii=False), feedback=feedback, contract=done)
    built, raw = agent(ctx, ctx.agents["builder"], brief, ctx.wt, "builder")
    moved = after_agent(ctx)
    if moved or built is None:
        return {}, moved or "builder gave no ```json block:\n" + raw[-1500:]
    failure = verify(ctx, cand, built) or commit(ctx, cand, built)
    return built, failure


def judged(ctx, cand, checks):
    """CI, QA, and review of the committed change. Returns (feedback or None, rejected)."""
    rc, ci_out = ci_check(ctx)
    if rc:
        return "aldente ci failed after commit:\n" + ci_out[-3000:], True
    problems, verdict = qa.check(ctx, BRIEFS, checks) if ctx.qa else ([], True)
    if problems:
        return "Independent QA in the running app found problems. Fix them:\n" + "\n".join(problems), verdict
    valid, blocking = review(ctx, cand, ci_out)
    if not valid:
        return "no reviewer gave a verdict", False
    return ("Independent review found reproducible problems. Fix them:\n" + "\n".join(blocking)) if blocking else None, True


def attempt(ctx, cand):
    """Build, verify, commit, QA, review, with fix rounds. Returns (status, why, sha)."""
    feedback, rejected = "", False
    checks = cand.get("checks") or (qa.contract(ctx, BRIEFS, cand) if ctx.qa else [])
    for _ in range(ctx.a.rounds + 1):
        if time.time() > ctx.deadline:
            break
        built, failure = build_once(ctx, cand, feedback, checks)
        if failure:
            feedback, rejected = "Previous attempt failed. Fix the cause, not the check:\n" + failure, False
            continue
        feedback, rejected = judged(ctx, cand, checks)
        if feedback is None:
            ctx.kept_sha = gitdiff.git(ctx.wt, "rev-parse", "HEAD").strip()
            why = str(built.get("summary") or cand.get("title")) + (f" ({ctx.qa['last']})" if ctx.qa else "")
            return "kept", why, ctx.kept_sha
        gitdiff.git(ctx.wt, "reset", "-q", "--soft", ctx.kept_sha)
        ctx.head = ctx.kept_sha
    reset(ctx)
    return ("reverted" if rejected else "dropped"), feedback.splitlines()[-1][:200] if feedback else "out of time", "-"


def reset(ctx):
    ctx.head = ctx.kept_sha
    gitdiff.git(ctx.wt, "reset", "-q", "--hard", ctx.kept_sha)
    gitdiff.git(ctx.wt, "clean", "-qfd")


def setup(root, lock="lock"):
    """The run's folder under .git, holding its lock. One lock per afk run or per feature loop, so they run side by side."""
    if not gitdiff.git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", check=False).strip():
        raise SystemExit("aldente afk: the repo needs at least one commit")
    d = Path(root) / gitdiff.git(root, "rev-parse", "--git-dir").strip() / "aldente" / "afk"
    d.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(d / lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f"aldente afk: another run holds {d / lock}; remove it if that run is gone")
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return d


def new_branch(root, stem=None):
    """The run's branch, checked out outside .git: Claude Code refuses to edit files under any .git folder."""
    stem, n = stem or f"afk/{datetime.date.today().isoformat()}", 1
    branch = stem
    while gitdiff.git(root, "rev-parse", "--verify", "--quiet", branch, check=False).strip():
        n += 1
        branch = f"{stem}-{n}"
    wt = Path(tempfile.mkdtemp(prefix=afk.RUN_WT + branch.replace("/", "-") + "-")).resolve()
    gitdiff.git(root, "worktree", "add", "-q", "-b", branch, str(wt), "HEAD")
    return branch, wt


def run(root, cfg, a):
    return start(root, cfg, a, loop)


def start(root, cfg, a, body, name=None):
    """Everything an unattended run needs around body(ctx, log): agents, lock, branch, worktree, sandbox, sealed scenarios.
    name None is the afk run (afk/<date>, one lock); a feature loop gets loop/<name> and a lock of its own."""
    stem, lock = (f"loop/{name}", f"loop-{name}.lock") if name else (None, "lock")
    root = Path(root).resolve()
    scens, qa_on = qa.holdout(root, cfg)
    hold = qa.store(root, cfg)
    readonly = ag.confine(read_deny=[hold], write_deny=[root])
    agents = ag.choose(cfg, a, root, readonly, qa_on)
    d = setup(root, lock)
    ctx = None
    log = lambda status, what, why, sha="-": afk.log(root, [f"status={status}", f"what={what}", f"why={why}", f"sha={sha}"])
    try:
        branch, wt = new_branch(root, stem)
        start = gitdiff.git(wt, "rev-parse", "HEAD").strip()
        watch = afk.finished_runs(root)
        ctx = Ctx(root, wt, cfg, a, agents, branch, start, start, afk.user_state(root, watch), time.time() + a.hours * 3600, watch=watch)
        ctx.goal, ctx.lenses = afk.goal(a.goal)
        ctx.profiles = {"readonly": readonly, "qa": readonly, "builder": ag.confine([hold], [root], [wt])}
        ctx.qa = {"scenarios": scens, "baseline": set()} if qa_on else {}
        with qa.sealed(hold):
            return body(ctx, log)
    except (Tampered, SystemExit) as e:
        log("parked", "run stopped", str(e)[:200])
        print(f"aldente afk: stopped: {e}", file=sys.stderr)
        return 1
    finally:
        (d / lock).unlink(missing_ok=True)
        if ctx:
            finish(ctx)


def prepare(ctx, log):
    """Base checks must be green, and QA learns which hidden scenarios already work. Returns True to stop."""
    rc, out = ci_check(ctx)
    if rc:
        log("parked", "base checks are red", (out.strip().splitlines() or ["aldente ci failed"])[-1][:200])
        return True
    if ctx.qa:
        ctx.qa["baseline"] = qa.baseline(ctx, BRIEFS)
    return False


def tried(ctx, cand):
    """attempt(), with an unexpected error turned into a dropped candidate. Returns (status, why, sha)."""
    try:
        return attempt(ctx, cand)
    except (RuntimeError, OSError, ValueError, TypeError, KeyError) as e:
        reset(ctx)
        return "dropped", f"{type(e).__name__}: {e}"[:200], "-"


def loop(ctx, log):
    if prepare(ctx, log):
        return 1
    build, parked = scout(ctx)
    for cand, why in parked:
        log("parked", cand.get("title", "?"), why)
    kept = misses = 0
    for cand in build:
        if time.time() > ctx.deadline or kept >= ctx.a.max_commits or misses >= 3:
            break
        status, why, sha = tried(ctx, cand)
        log(status, cand.get("title", "?"), why, sha)
        kept += status == "kept"
        misses = 0 if status == "kept" else misses + 1
    return 0


def finish(ctx):
    gitdiff.git(ctx.root, "worktree", "remove", "--force", str(ctx.wt), check=False)
    shutil.rmtree(ctx.scratch, ignore_errors=True)
    gitdiff.git(ctx.root, "worktree", "prune", check=False)
    print(f"aldente afk: branch {ctx.branch} (never pushed).")
    afk.report(ctx.root)
    print(f"take it: git merge --ff-only {ctx.branch}    drop it: git branch -D {ctx.branch}")

