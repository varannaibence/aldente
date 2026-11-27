import json
from pathlib import Path

WEIGHTS = {"fit": 3, "simplicity": 2, "extensibility": 2, "risk": 2, "effort": 1}


def tally(d):
    d = Path(d)
    labels = json.loads((d / "labels.json").read_text())
    judges = sorted(d.glob("judge-*.json"))
    errors, totals, per = [], {k: [] for k in labels}, {k: {c: [] for c in WEIGHTS} for k in labels}
    if not judges:
        errors.append(f"no judge-*.json files in {d}")
    for j in judges:
        data = json.loads(j.read_text())
        for label in labels:
            scores = data.get("scores", {}).get(label)
            if not scores:
                errors.append(f"{j.name}: no scores for {label}")
                continue
            total = 0
            for crit, w in WEIGHTS.items():
                v = scores.get(crit)
                if not (isinstance(v, list) and len(v) == 2 and isinstance(v[0], int) and 1 <= v[0] <= 5 and str(v[1]).strip()):
                    errors.append(f"{j.name}: {label}.{crit} needs [1-5, \"reason citing the entry\"], got {v!r}")
                    continue
                total += w * v[0]
                per[label][crit].append(v[0])
            totals[label].append(total)
    for e in errors:
        print(f"GATE arena/tally FAIL | WHAT {e} | FIX have the judge rescore with a reason for every criterion")
    if errors:
        return 1
    avg = lambda xs: sum(xs) / len(xs)
    rank = sorted(labels, key=lambda k: (avg(totals[k]), avg(per[k]["risk"]), avg(per[k]["simplicity"])), reverse=True)
    print(f"{len(judges)} judge(s), max 50")
    for i, k in enumerate(rank, 1):
        print(f"{i}. {labels[k]} ({k}): {avg(totals[k]):.1f}  " + "  ".join(f"{c} {avg(per[k][c]):.1f}" for c in WEIGHTS))
    return 0
