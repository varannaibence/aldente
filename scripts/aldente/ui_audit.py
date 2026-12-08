"""`aldente ui`: render pages with ui_collect.mjs, run ui_rules over each render, print GATE lines."""
import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

import checks
from dataclasses import dataclass, field
from ui_rules import IGNORE, LIMITS, Page
from ui_tokens import RULES
import ui_monkey

HERE = Path(__file__).resolve().parent


def audit(snap, lim, ignore=()):
    """Returns [(rule id, sev, fix, [(sel, what)])] for one snapshot."""
    pg = Page(snap, lim, [*IGNORE, *ignore])
    found = []
    for rid, (sev, fix, fn) in RULES.items():
        pg.partial = False
        hits = fn(pg)
        if hits:
            found.append((rid, "warn" if pg.partial else sev, fix + (" (tokens cover too little of the page to fail)" if pg.partial else ""), [(e["sel"], what) for e, what in hits]))
    return found


def node(root, opts, timeout=600, script="ui_collect.mjs"):
    """Run a collector script with opts from the project root (its Playwright). Returns the parsed JSON."""
    r = subprocess.run(["node", str(HERE / script), json.dumps(opts)], cwd=root, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        lines = [l.strip() for l in r.stderr.splitlines() if l.strip()]
        raise RuntimeError(next((l for l in lines if "rror" in l or "aldente ui:" in l), lines[-1] if lines else f"collector exited {r.returncode}"))
    return json.loads(r.stdout)


def collect(root, urls, viewports, tabs=40):
    return node(root, {"urls": urls, "viewports": viewports, "tabs": tabs})["snapshots"]


def serve(cmd, url, wait=90, cwd=None):
    """Start the app in its own process group and wait until url answers. Returns the process."""
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            urllib.request.urlopen(url, timeout=2)
            return p
        except OSError:
            time.sleep(1)
    os.killpg(p.pid, signal.SIGKILL)
    raise RuntimeError(f"`{cmd}` did not answer at {url} within {wait}s")


def _render_lines(s, lim, ui, allow):
    """GATE lines for one render. Returns (lines, failing, advisory)."""
    if s.get("failed"):
        return [f"GATE ui/collect FAIL | WHAT could not render at {s['vw']}px: {s['failed'][:200]} | WHERE {s['url']} | FIX make the page load without errors, then rerun"], 1, 0
    page = s["url"].rsplit("/", 1)[-1] if s["url"].startswith("file:") else s["url"]
    lines, failed, warned = [], 0, 0
    for rid, sev, fix, hits in audit(s, lim, ui.get("ignore", [])):
        if rid.startswith("T-") and "token_coverage" not in ui:
            sev = "warn"
        ok = f"{rid}:{s['url']}" in allow
        failed += sev == "fail" and not ok
        warned += sev == "warn" and not ok
        where = "; ".join(f"{sel} ({what})" for sel, what in hits[:3]) + (f"; +{len(hits) - 3} more" if len(hits) > 3 else "")
        label = "ALLOWED" if ok else sev.upper()
        lines.append(f"GATE ui/{rid} {label} | WHAT {len(hits)}x at {s['vw']}px | WHERE {page} {where} | FIX {fix}")
    return lines, failed, warned


def report(snaps, cfg, strict):
    """GATE lines for every render. Returns (exit code, lines)."""
    ui = cfg.get("ui") or {}
    lim = {**LIMITS, **{k: v for k, v in ui.items() if k in LIMITS}}
    today = checks.datetime.date.today().isoformat()
    allow = {k for k, v in (cfg.get("allow") or {}).items() if str(v.get("until", "9999")) >= today}
    lines, failed, warned = [], 0, 0
    for s in snaps:
        more, f, w = _render_lines(s, lim, ui, allow)
        lines, failed, warned = lines + more, failed + f, warned + w
    lines.append(f"{'FAIL' if failed or (strict and warned) else 'PASS'} ui: {failed} failing, {warned} advisory across {len(snaps)} renders")
    return (1 if failed or (strict and warned) else 0), lines


def parse_viewports(text):
    return [[int(n) for n in v.lower().split("x")] for v in text.split(",") if v.strip()]


@dataclass
class Request:
    """What `aldente ui` was asked for; argparse's namespace has the same fields."""
    urls: list = field(default_factory=list)
    viewports: str = ""
    snapshot: list = field(default_factory=list)
    save: str = ""
    strict: bool = False
    monkey: int = 0
    seeds: list = field(default_factory=list)


def _rendered(root, ui, urls, viewports):
    server = serve(ui["serve"], urls[0], cwd=root) if ui.get("serve") else None
    try:
        return collect(root, urls, parse_viewports(viewports or ui.get("viewports", "1440x900,390x844")))
    finally:
        if server:
            os.killpg(server.pid, signal.SIGKILL)


def run(root, cfg, req=None):
    req, ui = req or Request(), cfg.get("ui") or {}
    urls = req.urls or ui.get("urls", [])
    if not urls and not req.snapshot:
        print("aldente ui: no URL. Pass one, or set [ui] urls (and serve) in aldente.toml.")
        return 2
    if req.monkey:
        return ui_monkey.run(root, cfg, urls, req)
    try:
        snaps = [s for f in req.snapshot for s in json.loads(Path(f).read_text())["snapshots"]] if req.snapshot else _rendered(root, ui, urls, req.viewports)
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        print(f"GATE ui/collect FAIL | WHAT {e} | FIX start the app or install Playwright (npm i -D playwright && npx playwright install chromium), then rerun")
        return 1
    if req.save:
        Path(req.save).write_text(json.dumps({"snapshots": snaps}))
    code, lines = report(snaps, cfg, req.strict)
    print("\n".join(lines))
    return code
