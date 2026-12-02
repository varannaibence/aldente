"""`aldente ui --monkey N`: seeded random clicks and nasty input on a local app, stopping at the first uncaught error,
console error, 5xx, sideways scroll or blank page. The seed replays the exact same actions, so every failure is a repro."""
import random
from urllib.parse import urlparse

import ui_audit

LOCAL = {"localhost", "127.0.0.1", "::1"}


def local(url):
    """Random actions may delete or submit things, so they only ever run against a local app."""
    u = urlparse(url)
    host = u.hostname or ""
    return u.scheme == "file" or host in LOCAL or host.endswith((".localhost", ".test"))


def seeds_for(cfg, req):
    return req.seeds or (cfg.get("ui") or {}).get("monkey_seeds") or [random.SystemRandom().randrange(1, 2**31)]


def explore(root, urls, viewports, steps, seeds):
    return ui_audit.node(root, {"urls": urls, "viewports": viewports, "monkey": {"steps": steps, "seeds": seeds}}, timeout=1800, script="ui_monkey.mjs")["monkey"]


def candidates(runs, steps):
    """Each distinct failure as an afk build candidate: a bug with its replay command as evidence."""
    seen, out = set(), []
    for r in runs:
        if not r["problem"] or r["problem"] in seen:
            continue
        seen.add(r["problem"])
        out.append({"title": f"random use breaks the app: {r['problem'][:70]}", "kind": "bug", "value": 4, "risk": 2, "size": 40, "lens": "monkey",
                    "evidence": f"monkey seed {r['seed']} at {r['vw']}px after {r['actions']} actions: {r['problem'][:160]}; replay: aldente ui <app url> --monkey {steps} --seed {r['seed']}"})
    return out


def gate_lines(runs, steps):
    """Returns (failing count, GATE lines)."""
    lines, failed = [], 0
    for r in runs:
        replay = f"aldente ui {r['url']} --monkey {steps} --seed {r['seed']}"
        if not r["problem"]:
            lines.append(f"PASS monkey {r['url']} @{r['vw']}px seed {r['seed']}: {r['actions']} actions, nothing broke")
            continue
        failed += 1
        last = "; ".join(f"{s['action']} '{s['target']}'" + (f" with '{s['value']}'" if s.get("value") is not None else "") for s in r["trace"])
        lines.append(f"GATE ui/monkey FAIL | WHAT {r['problem'][:200]} after {r['actions']} random actions | WHERE {r['url']} @{r['vw']}px"
                     f" | FIX reproduce with the replay command, write a failing test for that path, then fix the cause"
                     f" | EVIDENCE last steps: {last} | replay: {replay}")
    return failed, lines


def run(root, cfg, urls, req):
    far = [u for u in urls if not local(u)]
    if far:
        print(f"aldente ui --monkey: only a local app (localhost, *.test, file://) may get random actions; refusing {', '.join(far)}")
        return 2
    vps = ui_audit.parse_viewports(req.viewports or "1440x900")
    seeds = seeds_for(cfg, req)
    try:
        server = ui_audit.serve((cfg.get("ui") or {})["serve"], urls[0], cwd=root) if (cfg.get("ui") or {}).get("serve") else None
        try:
            runs = explore(root, urls, vps, req.monkey, seeds)
        finally:
            if server:
                ui_audit.os.killpg(server.pid, ui_audit.signal.SIGKILL)
    except (RuntimeError, OSError, ValueError, KeyError, ui_audit.subprocess.TimeoutExpired) as e:
        print(f"GATE ui/collect FAIL | WHAT {e} | FIX start the app or install Playwright, then rerun")
        return 1
    failed, lines = gate_lines(runs, req.monkey)
    print("\n".join(lines))
    return 1 if failed else 0
