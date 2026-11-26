import hashlib
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field

QUOTED = re.compile(r'^"(.*)"$')


def unquote(path):
    m = QUOTED.match(path)
    if not m:
        return path
    raw = m.group(1).encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1", "ignore")
    return raw.decode("utf-8", "replace")


HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class FileDiff:
    path: str
    status: str = "modified"  # added | deleted | modified
    added: list = field(default_factory=list)  # (lineno, text)
    removed: list = field(default_factory=list)  # (lineno, text)
    old_path: str = None


def parse(text):
    files, cur, new_no, old_no, header = [], None, 0, 0, False
    for line in text.split("\n"):
        line = line[:-1] if line.endswith("\r") else line
        if line.startswith("diff --git "):
            m = re.match(r'diff --git "?a/(.*?)"? "?b/(.*?)"?$', line)
            cur = FileDiff(unquote(m.group(2)) if m else line.split()[-1])
            files.append(cur)
            header = True
        elif cur is None:
            continue
        elif (m := HUNK.match(line)):
            old_no, new_no, header = int(m.group(1)), int(m.group(2)), False
        elif header:
            if line.startswith("new file mode"):
                cur.status = "added"
            elif line.startswith("deleted file mode"):
                cur.status = "deleted"
            elif line.startswith("rename from "):
                cur.old_path, cur.status = unquote(line[len("rename from "):]), "renamed"
            elif line.startswith("rename to "):
                cur.path = unquote(line[len("rename to "):])
            elif line.startswith("+++ "):
                p = unquote(line[4:])
                cur.path = p[2:] if p.startswith("b/") else cur.path
        elif line.startswith("+"):
            cur.added.append((new_no, line[1:]))
            new_no += 1
        elif line.startswith("-"):
            cur.removed.append((old_no, line[1:]))
            old_no += 1
        elif line.startswith(" "):
            new_no += 1
            old_no += 1
    return files


def drop_moved(files):
    """An added line whose text also left somewhere in the diff is a move, not new code."""
    norm = lambda s: " ".join(s.split())
    pool = Counter(norm(t) for f in files for _, t in f.removed if norm(t))
    for f in files:
        kept = []
        for no, t in f.added:
            k = norm(t)
            if k and pool[k] > 0:
                pool[k] -= 1
                continue
            kept.append((no, t))
        f.new_lines = kept
    return files


def git(root, *args, check=True):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout.decode("utf-8", "replace")


def resolve_base(root, base):
    for cand in (base, "origin/main", "origin/master", "main", "master"):
        if cand and git(root, "rev-parse", "--verify", "--quiet", cand + "^{commit}", check=False).strip():
            return git(root, "merge-base", cand, "HEAD", check=False).strip() or cand
    return None


def collect(root, base):
    """Diff of base...working tree, including untracked files, as parsed FileDiffs."""
    b = resolve_base(root, base)
    has_head = bool(git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).strip())
    args = ["diff", "--no-color", "-M", "--no-ext-diff", "-U0"]
    text = git(root, *args, b) if b else (git(root, *args, "HEAD") if has_head else "")
    for path in git(root, "ls-files", "--others", "--exclude-standard").splitlines():
        text += "\n" + git(root, "diff", "--no-color", "-U0", "--no-index", "/dev/null", path, check=False)
    if not has_head:
        for path in git(root, "ls-files", "--cached").splitlines():
            text += "\n" + git(root, "diff", "--no-color", "-U0", "--no-index", "/dev/null", path, check=False)
    return drop_moved(parse(text)), b


def digest(root, base):
    files, b = collect(root, base)
    h = hashlib.sha1((b or "").encode())
    for f in files:
        h.update(f"{f.path}|{f.status}|{f.added}|{f.removed}".encode())
    return h.hexdigest(), files, b


def commit_messages(root, base):
    if not base:
        return ""
    return git(root, "log", "--format=%B", f"{base}..HEAD", check=False)
