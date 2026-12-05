"""Git branches, worktrees, and locks owned by an unattended run."""
import datetime
import os
import tempfile
from pathlib import Path

import afk
import gitdiff


def lock(root, name):
    d = Path(root) / gitdiff.git(root, "rev-parse", "--git-dir").strip() / "aldente" / "afk"
    d.mkdir(parents=True, exist_ok=True)
    path = d / name
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f"aldente afk: another run holds {path}; remove it if that run is gone") from None
    with os.fdopen(fd, "w") as handle:
        handle.write(str(os.getpid()))
    return path


def branch(root, base, stem=None):
    stem, n = stem or f"afk/{datetime.date.today().isoformat()}", 1
    name = stem
    while gitdiff.git(root, "rev-parse", "--verify", "--quiet", name, check=False).strip():
        n += 1
        name = f"{stem}-{n}"
    wt = Path(tempfile.mkdtemp(prefix=afk.RUN_WT + name.replace("/", "-") + "-")).resolve()
    gitdiff.git(root, "worktree", "add", "-q", "-b", name, str(wt), base)
    return name, wt


def detached(root, rev, scratch):
    box = Path(tempfile.mkdtemp(dir=scratch)) / "box"
    gitdiff.git(root, "worktree", "add", "-q", "--detach", str(box), rev)
    return box


def drop(root, box):
    gitdiff.git(root, "worktree", "remove", "--force", str(box), check=False)
