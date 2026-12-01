"""`aldente changelog`: the commits since the last tag, grouped for the reader, with the next semver version."""
import re

import gitdiff

SUBJECT = re.compile(r"^(\w+)(?:\([^)]*\))?(!)?:\s*(.+)$")
GROUPS = [("Breaking", None), ("Features", "feat"), ("Fixes", "fix"), ("Performance", "perf"), ("Other", "")]


def entries(root, since):
    rng = f"{since}..HEAD" if since else "HEAD"
    out = []
    for raw in gitdiff.git(root, "log", rng, "--no-merges", "--format=%h%x1f%s%x1f%b%x1e").split("\x1e"):
        parts = raw.strip("\n").split("\x1f")
        if len(parts) < 3:
            continue
        sha, subject, body = parts[0], parts[1], parts[2]
        m = SUBJECT.match(subject)
        kind, text = (m.group(1).lower(), m.group(3)) if m else ("", subject)
        breaking = bool(m and m.group(2)) or "BREAKING CHANGE" in body
        out.append({"sha": sha, "kind": kind, "text": text, "breaking": breaking})
    return out


def group_of(e):
    if e["breaking"]:
        return "Breaking"
    return next((name for name, kind in GROUPS[1:4] if e["kind"] == kind), "Other")


def next_version(tag, items):
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", tag or "")
    if not m:
        return "v0.1.0", "no earlier version tag"
    major, minor, patch = (int(x) for x in m.groups())
    if any(e["breaking"] for e in items):
        return (f"v{major + 1}.0.0" if major else f"v0.{minor + 1}.0"), "breaking change"
    if any(e["kind"] == "feat" for e in items):
        return f"v{major}.{minor + 1}.0", "new feature"
    return f"v{major}.{minor}.{patch + 1}", "fixes and other changes only"


def run(root, since=None):
    tag = since or gitdiff.git(root, "describe", "--tags", "--abbrev=0", check=False).strip()
    items = entries(root, tag)
    if not items:
        print(f"no commits since {tag or 'the start'}")
        return 0
    for name, _ in GROUPS:
        chosen = [e for e in items if group_of(e) == name]
        if chosen:
            print(f"## {name}")
            print("\n".join(f"- {e['sha']} {e['text']}" for e in chosen) + "\n")
    version, why = next_version(tag, items)
    print(f"next version: {version} (from {tag or 'nothing'}: {why})")
    return 0
