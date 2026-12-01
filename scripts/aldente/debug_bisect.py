"""`aldente bisect "<command>"`: the first commit where a command fails, found in a throwaway worktree so the person's
checkout is never touched. Files given with --with (a new failing test) are copied into every commit it tries."""
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

import gitdiff


def wrapper(box, cmd, carried):
    """A script git bisect runs: copy the carried files in, run the command, clean up, map the exit code for bisect."""
    saved = box.parent / "carried"
    script = box.parent / "step.sh"
    copy = f"cp -R {shlex.quote(str(saved))}/. . && " if carried else ""
    script.write_text(f"#!/bin/sh\n{copy}( {cmd} )\nrc=$?\ngit checkout -q -- . && git clean -qfd\n"
                      "[ $rc -eq 0 ] && exit 0\n[ $rc -eq 125 ] && exit 125\nexit 1\n")
    script.chmod(0o755)
    return str(script)


def passes(box, step, rev):
    gitdiff.git(box, "checkout", "-q", "--detach", rev)
    return subprocess.run([step], cwd=box, capture_output=True, text=True, timeout=1800).returncode == 0


def find_good(box, step, bad):
    """Walk back 1, 2, 4, 8 ... commits until the command passes, then the root commit. Returns a sha or None."""
    depth, n = int(gitdiff.git(box, "rev-list", "--count", bad).strip()), 1
    while n < depth:
        if passes(box, step, f"{bad}~{n}"):
            return gitdiff.git(box, "rev-parse", f"{bad}~{n}").strip()
        n *= 2
    first = gitdiff.git(box, "rev-list", "--max-parents=0", bad).split()[-1]
    return first if passes(box, step, first) else None


def carry(root, box, paths):
    saved = box.parent / "carried"
    for p in paths:
        target = saved / p
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(root) / p, target)


def bisect(root, box, step, bad, good):
    """Returns (first bad sha or None, why)."""
    if passes(box, step, bad):
        return None, "the command passes at the bad commit, so there is nothing to bisect"
    good = gitdiff.git(root, "rev-parse", good).strip() if good else find_good(box, step, bad)
    if not good:
        return None, "the command fails at every commit tried back to the root: it never passed, so this is not a regression"
    if not passes(box, step, good):
        return None, f"the command also fails at --good {good[:10]}"
    gitdiff.git(box, "bisect", "start", bad, good)
    r = subprocess.run(["git", "bisect", "run", step], cwd=box, capture_output=True, text=True, timeout=7200)
    # The wording of git's final line changes between versions; the bisect ref does not.
    first = gitdiff.git(box, "rev-parse", "--verify", "--quiet", "refs/bisect/bad", check=False).strip()
    gitdiff.git(box, "bisect", "reset", check=False)
    if r.returncode or not first:
        return None, "git bisect did not converge: " + (r.stdout.strip().splitlines() or ["no output"])[-1]
    return first, ""


def run(root, cmd, good=None, bad="HEAD", carried=()):
    bad_sha = gitdiff.git(root, "rev-parse", bad).strip()
    box = Path(tempfile.mkdtemp(prefix="aldente-bisect-")).resolve() / "wt"
    gitdiff.git(root, "worktree", "add", "-q", "--detach", str(box), bad_sha)
    try:
        carry(root, box, carried)
        sha, why = bisect(root, box, wrapper(box, cmd, carried), bad_sha, good)
    finally:
        gitdiff.git(root, "worktree", "remove", "--force", str(box), check=False)
        shutil.rmtree(box.parent, ignore_errors=True)
    if not sha:
        print(f"GATE debug/bisect FAIL | WHAT {why} | FIX check the command fails for the bug's reason, or pass --good <rev> where it passed")
        return 1
    print(f"first bad commit {sha[:10]}")
    print(gitdiff.git(root, "show", "--stat", "--format=%h %s%n%an, %ad%n", sha).rstrip())
    print(f"next: read `git show {sha[:10]}`, then fix the cause it introduced (DB5, DB7)")
    return 0
