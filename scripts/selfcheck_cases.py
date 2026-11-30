"""Fixture runners for the hook gates and the rendered UI audit, kept apart from selfcheck.py's lint."""
import contextlib
import io
import json
import sys
import tempfile
import tomllib
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import config
import gitdiff
import hooks
import lessons
import rules
import ui_audit
import ui_monkey

UI = PACK / "evals" / "ui"


def transcript(root, case):
    """A session transcript where the case's skills were loaded the way case['via'] says."""
    names = case.get("skills", [d.name for d in (PACK / "skills").iterdir() if (d / "SKILL.md").exists()])
    via = case.get("via", "tool")
    main = root / "session.jsonl"
    tool = lambda s: {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": s}}]}}
    lines = {
        "tool": [tool(s) for s in names],
        "command": [{"type": "user", "message": {"content": f"<command-name>/{s}</command-name>"}} for s in names],
        "mention": [{"type": "assistant", "message": {"content": [{"type": "text", "text": f'Typing <command-name>/{s}</command-name> loads it; I will call Skill(skill="{s}") later'}]}} for s in names],
        "subagent": [],
    }[via]
    main.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
    sub = root / "session" / "subagents"
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "agent-1.jsonl").write_text("\n".join(json.dumps(tool(s)) for s in names) if via == "subagent" else "")
    return str(main)


def run_hook_cases(fail):
    data = tomllib.loads((PACK / "evals" / "hooks.toml").read_text())
    root, store = Path(tempfile.mkdtemp()).resolve(), Path(tempfile.mkdtemp()).resolve()
    (store / "total.toml").write_text('title = "t"\n')
    fill = lambda s: s.replace("{store}", str(store)).replace("{root}", str(root))
    n = 0
    for c in data.get("pre", []):
        cfg = json.loads(json.dumps(config.DEFAULTS))
        cfg["skills"].update(dirs=[str(PACK / "skills")], gate=c.get("gate", "deny"))
        cfg["qa"] = {"scenarios": str(store)}
        if "tool" in c:
            key = {"Bash": "command", "Grep": "path", "Glob": "path"}.get(c["tool"], "file_path")
            event = {"tool_name": c["tool"], "tool_input": {key: fill(c["target"])}}
        else:
            event = {"tool_name": "Bash", "tool_input": {"command": c["command"]}} if "command" in c else {"tool_name": "Write", "tool_input": {"file_path": str(root / c["write"])}}
        event["transcript_path"] = transcript(root, c)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks.pre_tool(event, root, cfg)
        got = json.loads(buf.getvalue())["hookSpecificOutput"]["permissionDecision"] if buf.getvalue().strip() else "none"
        if got != c["expect"]:
            fail("E2", f"pre-tool case '{c['name']}': want {c['expect']}, got {got}")
        n += 1
    for c in data.get("stop", []):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks.stop({"last_assistant_message": c["text"]}, root, cfg)
        got = json.loads(buf.getvalue())["decision"] if buf.getvalue().strip() else "none"
        if got != c["expect"]:
            fail("E2", f"stop case '{c['name']}': want {c['expect']}, got {got}")
        n += 1
    for c in data.get("prompt", []):
        cfg = json.loads(json.dumps(config.DEFAULTS))
        cfg["skills"]["dirs"] = [str(PACK / "skills")]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks.prompt({"transcript_path": transcript(root, c)}, root, cfg, PACK / "skills" / "aldente" / "SKILL.md")
        got = json.loads(buf.getvalue())["hookSpecificOutput"]["additionalContext"] if buf.getvalue().strip() else ""
        bad = [w for w in c.get("has", []) if w not in got] + [w for w in c.get("lacks", []) if w in got]
        if bad:
            fail("E2", f"prompt case '{c['name']}': context wrong about {bad}: {got[:200]!r}")
        n += 1
    return n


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


def check_ui(fail, warn, require=False, regen=False):
    """Each page's rule set must match evals/ui.toml, from the stored snapshot and from a fresh render."""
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
        want = sorted(set(page["expect"]))
        for label, snaps in (("stored", stored), ("rendered", fresh.get(page["file"]))):
            got = sorted({rid for s in snaps or [] for rid, *_ in ui_audit.audit(s, ui_audit.LIMITS)})
            if snaps is not None and got != want:
                fail("E8", f"ui page {page['file']} ({label}): want {want}, got {got}")
        fired |= set(want)
        quiet += not want
    for rid in sorted(set(ui_audit.RULES) - fired):
        fail("L11", f"ui rule {rid} has no page in evals/ui.toml where it fires")
    if quiet < 2:
        fail("L11", f"evals/ui.toml needs at least 2 quiet pages of honest design, has {quiet}")
    return len(pages)


def check_rules(fail):
    """Each [[rule]] case fires exactly its expected ids; each rule kind fires somewhere and stays quiet somewhere."""
    seen = {}
    data = tomllib.loads((PACK / "evals" / "rules.toml").read_text()).get("case", [])
    for c in data:
        rs, bad = rules.load({"rule": c["rules"]})
        files = gitdiff.drop_moved(gitdiff.parse(c["diff"]))
        hits = [h for f in files if f.status != "deleted" for h in rules.scan_lines(rs, f.path, getattr(f, "new_lines", f.added))]
        got, want = sorted({h.rule for h in hits}), sorted(set(c["expect"]))
        if bad or got != want or ("hits" in c and len(hits) != c["hits"]):
            fail("E9", f"rule case '{c['name']}': want {want} ({c.get('hits', 'any')} hits), got {got} ({len(hits)} hits) {bad}")
        seen.setdefault(c["kind"], set()).add(bool(want))
    for kind in ("ban", "boundary"):
        if seen.get(kind) != {True, False}:
            fail("L11", f"evals/rules.toml needs a {kind} case that fires and one that stays quiet")
    if rules.load({"rule": [{"id": "x", "ban": "(", "fix": "f"}, {"id": "y", "ban": "a"}]})[1] == []:
        fail("E9", "a rule with a broken regex or no fix was accepted")
    return len(data)


def check_lessons(fail):
    """A lesson closes only on something real, and prose is accepted but named as the weakest guard."""
    root = Path(tempfile.mkdtemp())
    (root / "tests").mkdir()
    (root / "tests" / "test_cart.py").write_text("")
    cfg = {"rule": [{"id": "no-useeffect", "ban": "useEffect", "fix": "derive it"}]}
    with contextlib.redirect_stdout(io.StringIO()):
        lessons.add(root, "synced state with useEffect", "src/Cart.tsx:12")
        lessons.add(root, "retried with setTimeout")
        results = [lessons.close(root, cfg, "L1", "rule:no-such-rule"), lessons.close(root, cfg, "L1", "test:tests/missing.py"),
                   lessons.close(root, cfg, "L1", "rule:no-useeffect"), lessons.close(root, cfg, "L2", "test:tests/test_cart.py")]
    states = [i["status"] for i in lessons.read(root)]
    if results != [1, 1, 0, 0] or states != ["closed", "closed"]:
        fail("E9", f"lesson close accepted a missing rule or test, or refused a real one: {results} {states}")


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
