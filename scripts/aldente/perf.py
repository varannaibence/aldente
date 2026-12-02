"""`aldente perf`: every [perf.<name>] metric measured by its command and held to a hard budget and to the recorded
baseline in .aldente/perf.json (a protected file only a human updates with --record)."""
import json
import re
import statistics
import subprocess
from pathlib import Path

NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def baseline_file(root):
    return Path(root) / ".aldente" / "perf.json"


def measure(root, m):
    """Median of the metric command's last printed number over its runs. Raises ValueError without a number."""
    values = []
    for _ in range(int(m.get("runs", 1))):
        r = subprocess.run(m["cmd"], shell=True, cwd=root, capture_output=True, text=True, timeout=1800)
        found = NUMBER.findall(r.stdout)
        if r.returncode or not found:
            why = " and ".join(p for p in (f"exited {r.returncode}" if r.returncode else "", "printed no number" if not found else "") if p)
            raise ValueError(f"`{m['cmd']}` {why}: {(r.stdout + r.stderr).strip()[-160:]}")
        values.append(float(found[-1]))
    return statistics.median(values)


def verdict(name, m, now, base):
    """None when the metric holds, else what broke."""
    up = bool(m.get("higher_is_better"))
    budget = m.get("max") if not up else m.get("min")
    if budget is not None and (now < budget if up else now > budget):
        return f"{now:g} is past the budget {budget:g}"
    tol = float(m.get("tolerance", 0.1))
    if base is not None and base > 0:
        change = (now - base) / base * (-1 if up else 1)
        if change > tol:
            return f"{now:g} is {change:.0%} worse than the baseline {base:g} (tolerance {tol:.0%})"
    return None


def run(root, cfg, record=False):
    metrics = {k: v for k, v in (cfg.get("perf") or {}).items() if isinstance(v, dict) and v.get("cmd")}
    if not metrics:
        print("aldente perf: no [perf.<name>] metric with a cmd in aldente.toml")
        return 2
    f = baseline_file(root)
    base = json.loads(f.read_text()) if f.exists() else {}
    now, failed = {}, 0
    for name, m in metrics.items():
        try:
            now[name] = measure(root, m)
        except (ValueError, subprocess.TimeoutExpired) as e:
            failed += 1
            print(f"GATE perf/{name} FAIL | WHAT {e} | FIX make the metric command print one number")
            continue
        bad = verdict(name, m, now[name], base.get(name))
        failed += bool(bad)
        print(f"GATE perf/{name} FAIL | WHAT {bad} | FIX find the cause with a profiler or the bundle diff; the budget and baseline are human-only | EVIDENCE {m['cmd']}"
              if bad else f"PASS perf/{name}  {now[name]:g} (baseline {base.get(name, '-')}, budget {m.get('max', m.get('min', '-'))})")
    if record and not failed:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(now, indent=1) + "\n")
        print(f"recorded {f}")
    return 1 if failed else 0
