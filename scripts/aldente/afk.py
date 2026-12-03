import datetime
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import ci
import gitdiff
import lessons
from config import match
import slop

STATUSES = ("kept", "reverted", "parked", "dropped")
TODO_REF = re.compile(r"\b(TODO|FIXME)\s*\((#\d+|[A-Z][A-Z0-9]+-\d+)\)")
RUN_REFS = ("refs/heads/afk/", "refs/heads/loop/")
RUN_WT = "aldente-wt-"
GOALS = json.loads((Path(__file__).resolve().parents[2] / "data" / "goals.json").read_text())


def goal(name):
    """(the brief line, the four scout lenses) for a preset in data/goals.json, or for the person's own words."""
    preset = GOALS.get(str(name or "any").strip().lower())
    says = preset["says"] if preset else str(name).strip()
    line = f"Goal of this run: {says}. Leave out anything that does not serve it.\n" if says else ""
    return line, (preset or GOALS["any"])["lenses"]


def finished_runs(root):
    """afk/ and loop/ branches that no live run has checked out in an aldente-wt-* folder: runs that ended and wait for the
    person. A live run's branch is left to that run, which resets it after any agent call that moved it, so runs can
    work side by side."""
    # ponytail: once a parallel run ends, its branch is not watched by runs that were already going; sandbox-exec covers that on macOS
    blocks = [b.splitlines() for b in gitdiff.git(root, "worktree", "list", "--porcelain").split("\n\n")]
    live = {line[len("branch "):] for b in blocks if b and "/" + RUN_WT in b[0] for line in b if line.startswith("branch ")}
    refs = gitdiff.git(root, "for-each-ref", "--format=%(refname)").split()
    return frozenset(r for r in refs if r.startswith(RUN_REFS) and r not in live)


def user_state(root, watch):
    """What no agent may change: the person's checkout and refs. afk/ and loop/ refs count only when in watch."""
    refs = gitdiff.git(root, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
    return gitdiff.git(root, "status", "--porcelain=v1") + "\n".join(r for r in refs if not r.startswith(RUN_REFS) or r.split(" ")[0] in watch)


def parked_because(cand):
    """Why an afk candidate waits for a person (A5, Q5), or None when the loop may build it."""
    if str(cand.get("needs_human")).strip().lower() in ("true", "yes"):
        return "needs a human decision (A5)"
    try:
        size = int(cand.get("size"))
    except (TypeError, ValueError):
        return f"no usable size estimate ({str(cand.get('size'))[:20]}), so it may be over 400 changed lines (Q5)"
    return f"estimated {size} changed lines, over 400 (Q5)" if size > 400 else None


def as_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def rank(cands):
    seen, build, park = set(), [], []
    for c in cands:
        c = {k: (v if k in ("needs_human",) else str(v) if k in ("title", "evidence", "kind") else v) for k, v in c.items()}
        key = (c.get("title", "").lower()[:60], c.get("evidence", "").split(" ")[0])
        if key not in seen and c.get("evidence"):
            seen.add(key)
            why = parked_because(c)
            park.append((c, why)) if why else build.append(c)
    build.sort(key=lambda c: (as_int(c.get("risk"), 5) - as_int(c.get("value"), 1), as_int(c.get("size"), 999)))
    return build, park


def ledger(root, date=None):
    d = Path(root) / gitdiff.git(root, "rev-parse", "--git-dir").strip() / "aldente" / "afk"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{date or datetime.date.today().isoformat()}.jsonl"


def slop_ids(root, cfg):
    """Text slop pattern ids found across every tracked prose or code file outside [paths] ignore."""
    patterns, ids = slop.load("text"), []
    for p in gitdiff.git(root, "ls-files").splitlines():
        if slop.ext(p) not in slop.EXT["text"] | slop.CODE_TEXT_EXT or match(p, cfg["paths"].get("ignore", [])):
            continue
        try:
            text = (Path(root) / p).read_text(errors="ignore")
        except OSError:
            continue
        ids += [f[0] for f in slop.scan("text", p, list(enumerate(text.split("\n"), 1)), patterns)]
    return ids


def scout(root, cfg, base):
    print("candidates (evidence first; scouts add more):")
    blocked, lines, _ = ci.guard(root, cfg, base)
    for l in lines:
        print(f"  guard   {l[:180]}")
    for name in ("lint", "typecheck", "test"):
        cmd = cfg["commands"].get(name)
        if cmd:
            rc, out, _, log = ci.run_command(f"afk-{name}", cmd, root, ledger(root).parent)
            print(f"  {name:7} {'red: ' + ci.gate_line(name, cmd, rc, out, log)[:160] if rc else 'green'}")
    for pid, n in Counter(slop_ids(root, cfg)).most_common(8):
        print(f"  slop    {pid} x{n}")
    for item in [i for i in lessons.read(root) if i["status"] == "open"][:10]:
        print(f"  lesson  {item['id']} open since {item['date']}: {item['what'][:140]} -> make it fail mechanically (test, type, API; a [[rule]] needs_human)")
    r = subprocess.run(["git", "grep", "-nE", TODO_REF.pattern], cwd=root, capture_output=True, text=True)
    for line in r.stdout.splitlines()[:10]:
        print(f"  todo    {line[:160]}")
    churn = Counter(p for p in gitdiff.git(root, "log", "--since=30.days", "--name-only", "--format=").splitlines() if p.strip())
    for p, n in churn.most_common(5):
        print(f"  churn   {p} ({n} commits in 30 days): nitpick target")
    return 0


def log(root, fields):
    entry = dict(f.split("=", 1) for f in fields)
    if entry.get("status") not in STATUSES:
        print(f"aldente afk log: status must be one of {', '.join(STATUSES)}")
        return 2
    if not entry.get("what") or not entry.get("why"):
        print("aldente afk log: what=... and why=... are required (why carries the evidence)")
        return 2
    entry["t"] = datetime.datetime.now().strftime("%H:%M")
    with ledger(root).open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"logged {entry['status']}: {entry['what']}")
    return 0


def report(root, date=None):
    path = ledger(root, date)
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []
    if not rows:
        print(f"no afk ledger at {path}")
        return 1
    count = Counter(r["status"] for r in rows)
    print(f"{path.stem}  {rows[0]['t']} -> {rows[-1]['t']}  " + ", ".join(f"{s} {count[s]}" for s in STATUSES if count[s]))
    for r in sorted(rows, key=lambda r: STATUSES.index(r["status"])):
        sha = r.get("sha", "-")
        undo = f"git revert {sha}" if r["status"] == "kept" and sha != "-" else ""
        print(f"{r['status']:8} {sha[:7]:7}  {r['what'][:48]:48}  {r['why'][:60]:60}  {undo}")
    return 0
