"""Lessons: every time a person corrects an agent, the mistake is logged, and it stays open until a mechanical check
closes it (a [[rule]], a test, a type or an API change). Prose closes it only as the last resort, and says so.
The log lives in the repo (.aldente/lessons.jsonl) so the whole team sees which mistakes are not yet impossible."""
import datetime
import json
from pathlib import Path

import rules

KINDS = {"rule": "a [[rule]] in aldente.toml", "test": "a test that fails on the mistake", "type": "a type that rejects it",
         "api": "an API that makes it impossible", "prose": "a written rule (last resort)"}


def path(root):
    return Path(root) / ".aldente" / "lessons.jsonl"


def read(root):
    f = path(root)
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


def write(root, items):
    f = path(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))


def add(root, what, where=""):
    if not what.strip():
        print("aldente lesson add: say what went wrong, in one sentence")
        return 2
    items = read(root)
    lid = f"L{max([int(i['id'][1:]) for i in items] or [0]) + 1}"
    items.append({"id": lid, "date": datetime.date.today().isoformat(), "what": what.strip(), "where": where, "status": "open"})
    write(root, items)
    print(f"{lid} logged. Close it with the cheapest check that makes the mistake fail:"
          f" aldente lesson close {lid} --by rule:<id>|test:<path>|type:<path>|api:<path>  (prose:<path> only when none fits)")
    return 0


def proven(root, cfg, by):
    """None when `by` points at something real, else why not."""
    kind, _, ref = by.partition(":")
    if kind not in KINDS or not ref:
        return f"--by must be one of {', '.join(k + ':<ref>' for k in KINDS)}"
    if kind == "rule":
        ids = {r["id"] for r in rules.load(cfg)[0]}
        return None if ref in ids else f"no [[rule]] with id '{ref}' in aldente.toml; a human adds it there first"
    return None if (Path(root) / ref).exists() else f"{ref} does not exist in the repo"


def close(root, cfg, lid, by):
    items = read(root)
    item = next((i for i in items if i["id"] == lid), None)
    if item is None:
        print(f"aldente lesson close: no lesson {lid}")
        return 2
    why = proven(root, cfg, by)
    if why:
        print(f"aldente lesson close: {why}")
        return 1
    item.update(status="closed", by=by, closed=datetime.date.today().isoformat())
    write(root, items)
    print(f"{lid} closed by {KINDS[by.split(':')[0]]}: {by}" + (". Prose is the weakest guard: look for a check again next time." if by.startswith("prose:") else ""))
    return 0


def listing(root, show_all=False):
    items = [i for i in read(root) if show_all or i["status"] == "open"]
    for i in items:
        state = f"closed by {i.get('by')}" if i["status"] == "closed" else "open"
        print(f"{i['id']}  {i['date']}  {state:24}  {i['what']}" + (f"  ({i['where']})" if i.get("where") else ""))
    print(f"{sum(1 for i in read(root) if i['status'] == 'open')} open lesson(s)")
    return 0
