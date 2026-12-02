import subprocess

import checks
import gitdiff


def _revert(root, sha, subject):
    if subject.startswith("Revert "):
        return True
    body = gitdiff.git(root, "log", "-1", "--format=%B", sha, check=False)
    return "This reverts commit " in body


def run(root, rev_range):
    listed = subprocess.run(["git", "-c", "core.quotePath=false", "rev-list", "--reverse", "--no-merges", rev_range], cwd=root, capture_output=True, text=True)
    if listed.returncode != 0:
        print((listed.stderr or listed.stdout).strip())
        return 1
    shas = listed.stdout.split()
    reverts = over = mixed = 0
    for sha in shas:
        subject, total, code, deps = checks.commit_stat(root, sha)
        reverts += _revert(root, sha, subject)
        over += total > 200
        mixed += bool(deps and code > 20)
    n = len(shas)
    print(f"range: {rev_range}")
    print(f"commits: {n}")
    print(f"reverts: {reverts}/{n}")
    print(f"over 200 lines: {over}/{n}")
    print(f"mixed dependency and code: {mixed}/{n}")
    return 0
