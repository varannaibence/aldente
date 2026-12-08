"""Rendered UI audit and seeded interaction fixtures."""
import json
import sys
import tomllib
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import ui_audit
import ui_monkey

UI = PACK / "evals" / "ui"


def render(pages, fail, warn, require):
    """Render every fixture page with the real collector. Returns {file: snapshots}, or {} when it cannot run."""
    urls = [(UI / p["file"]).resolve().as_uri() for p in pages]
    try:
        snaps = ui_audit.collect(PACK, urls, [[1440, 900], [390, 844]])
    except (RuntimeError, OSError, ValueError) as e:
        (fail if require else warn)("E8", f"ui collector not exercised, stored snapshots only: {e}")
        return {}
    out = {}
    for s in snaps:
        name = s["url"].rsplit("/", 1)[-1]
        s["url"] = f"evals/ui/{name}"
        out.setdefault(name, []).append(s)
    return out


def check_ui_findings(fail, page, label, snaps):
    if "contrast" in page:
        for snap in snaps:
            hits = {sel for rid, _, _, rows in ui_audit.audit(snap, ui_audit.LIMITS) if rid == "U-contrast" for sel, _ in rows}
            if hits != set(page["contrast"]):
                fail("E8", f"ui page {page['file']} ({label}, {snap['vw']}px): unexpected contrast failures {sorted(hits)}")
            sampled = {e["sel"] for e in snap.get("elements", []) if e.get("ink")}
            missing = set(page.get("sampled_ink", [])) - sampled
            if missing:
                fail("E8", f"ui page {page['file']} ({label}, {snap['vw']}px): missing contrast samples {sorted(missing)}")
    audits = [({}, page.get("block", []))]
    if "token_block" in page:
        audits.append(({"ui": {"token_coverage": 0.8}}, page["token_block"]))
    for cfg, expected in audits:
        rc, lines = ui_audit.report(snaps, cfg, False)
        findings = {(rule.removeprefix("ui/"), sev) for tag, rule, sev, *_ in map(str.split, lines) if tag == "GATE"}
        if {rule for rule, _ in findings} != set(page["expect"]):
            fail("E8", f"ui page {page['file']} ({label}): want {page['expect']}, got {sorted(findings)}")
        blocked = {rule for rule, sev in findings if sev == "FAIL"}
        if blocked != set(expected) or bool(rc) != bool(expected):
            fail("E8", f"ui page {page['file']} ({label}, {cfg}): unexpected blockers {sorted(blocked)} (exit {rc})")


def with_legacy_ink(snap):
    elements = [{**e, "ink": [[*e["ink"], 1]]} if e.get("ink") else e for e in snap["elements"]]
    return {**snap, "elements": elements}


def check_ui(fail, warn, require=False, regen=False):
    pages = tomllib.loads((PACK / "evals" / "ui.toml").read_text()).get("page", [])
    fresh = render(pages, fail, warn, require or regen)
    fired, quiet = set(), 0
    for page in pages:
        stored_file = UI / page["file"].replace(".html", ".snap.json")
        if regen and page["file"] in fresh:
            stored_file.write_text(json.dumps({"snapshots": fresh[page["file"]]}, separators=(",", ":")))
        stored = json.loads(stored_file.read_text())["snapshots"] if stored_file.exists() else None
        if stored is None:
            fail("L11", f"{stored_file.name} is missing; run selfcheck with --regen-ui")
        elif "contrast" in page:
            check_ui_findings(fail, page, "legacy stored", [with_legacy_ink(s) for s in stored])
        for label, snaps in (("stored", stored), ("rendered", fresh.get(page["file"]))):
            if snaps is not None:
                check_ui_findings(fail, page, label, snaps)
        fired.update(page["expect"])
        quiet += not page["expect"]
    for rid in sorted(set(ui_audit.RULES) - fired):
        fail("L11", f"ui rule {rid} has no page in evals/ui.toml where it fires")
    if quiet < 2:
        fail("L11", f"evals/ui.toml needs at least 2 quiet pages of honest design, has {quiet}")
    return len(pages)


def check_monkey(fail, warn, require=False):
    """Seeded random use finds both planted bugs, replays identically from its seed, stays quiet on honest pages,
    and never runs against a remote site."""
    if ui_monkey.local("https://example.com") or not ui_monkey.local("http://127.0.0.1:5173/") or not ui_monkey.local("http://app.test/"):
        fail("E8", "monkey mode would run against a remote site, or refuses a local one")
    runs = [{"url": "u", "vw": 1440, "seed": 3, "actions": 2, "problem": "uncaught error: x", "trace": []}] * 2
    if len(ui_monkey.candidates(runs, 30)) != 1 or "--seed 3" not in ui_monkey.candidates(runs, 30)[0]["evidence"]:
        fail("E8", "monkey failures do not become one bug candidate each with a replay seed")
    page = lambda n: (UI / n).resolve().as_uri()
    try:
        bad = ui_monkey.explore(PACK, [page("monkey.html")], [[1440, 900]], 30, [1, 2, 2])
        good = ui_monkey.explore(PACK, [page("clean.html"), page("clean-dark.html")], [[1440, 900], [390, 844]], 40, [1, 2])
    except (RuntimeError, OSError, ValueError) as e:
        (fail if require else warn)("E8", f"monkey mode not exercised: {e}")
        return
    problems = [r["problem"] for r in bad]
    if "sideways" not in problems[0] or "uncaught error" not in problems[1] or bad[1]["trace"] != bad[2]["trace"]:
        fail("E8", f"monkey on evals/ui/monkey.html: want overflow (seed 1), an uncaught error (seed 2) and an identical replay, got {problems}")
    noisy = [f"{r['url'].rsplit('/', 1)[-1]} seed {r['seed']} @{r['vw']}: {r['problem']}" for r in good if r["problem"]]
    if noisy:
        fail("E8", f"monkey broke an honest page: {noisy}")
