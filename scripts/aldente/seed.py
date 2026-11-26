import json
import os
import random
import sys
import time
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data" / "seed-axes.json"
HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "aldente"
SEEDS, MOVES = HOME / "seeds.jsonl", HOME / "moves.jsonl"
RECENT = 40
rng = random.SystemRandom()


def _read(path, n):
    try:
        return [json.loads(l) for l in path.read_text().splitlines()[-n:] if l.strip()]
    except (OSError, ValueError):
        return []


def _append(path, obj):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"WARN could not save seed history to {path} ({e}); repeats are possible", file=sys.stderr)


def roll(kind, keep=None, only=None, log=True):
    axes = json.loads(DATA.read_text())["axes"]
    if kind not in axes:
        raise SystemExit(f"unknown seed kind '{kind}'. Kinds: {', '.join(axes)}")
    used = {}
    for s in _read(SEEDS, RECENT):
        for k, v in s.get("values", {}).items():
            used.setdefault(k, set()).add(v)
    keep = dict(keep or {})
    values = {}
    for axis, options in axes[kind].items():
        if axis in keep:
            values[axis] = keep[axis]
            continue
        if only and axis != only:
            continue
        fresh = [o for o in options if o not in used.get(axis, set())] or options
        values[axis] = rng.choice(fresh)
    if log:
        _append(SEEDS, {"t": int(time.time()), "kind": kind, "values": values})
    return values


def main(kind, keep, only, no_log, moves, record):
    if record:
        _append(MOVES, {"t": int(time.time()), "move": record})
        print(f"recorded move: {record}")
        return 0
    if moves:
        rows = _read(MOVES, 15)
        print("\n".join(f"{time.strftime('%Y-%m-%d', time.localtime(r['t']))}  {r['move']}" for r in rows) or "no moves recorded yet")
        return 0
    k = dict(x.split("=", 1) for x in keep or [])
    for axis, value in roll(kind, k, only, not no_log).items():
        print(f"{axis}: {value}")
    print("Locked constraints (design system, brand, user's words) win. Translate each value into the project's own vocabulary.")
    return 0
