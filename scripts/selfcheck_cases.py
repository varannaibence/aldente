"""Fixture runners for the hook gates and the rendered UI audit, kept apart from selfcheck.py's lint."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import ci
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


def stop_tree(kind):
    r = Path(tempfile.mkdtemp()).resolve()
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=r, check=True, capture_output=True)
    g("init", "-q", "-b", "main")
    (r / "a.py").write_text("x = 1\n")
    (r / "README.md").write_text("base\n")
    g("add", "-A")
    g("commit", "-qm", "base")
    if kind == "code":
        (r / "a.py").write_text("x = 2\n")
    elif kind == "doc":
        (r / "README.md").write_text("edited\n")
    elif kind == "both":
        (r / "a.py").write_text("x = 2\n")
        (r / "README.md").write_text("edited\n")
    elif kind == "empty":
        (r / "note.py").write_text("")
    return r


def stop_where(case, root, cfg):
    """The tree a stop case runs in, after the ci run and the earlier turns the case says came first."""
    where = stop_tree(case["tree"]) if "tree" in case else root
    if case.get("ci"):
        ci.record(where, cfg)
    if case.get("ci") == "stale":
        (where / "a.py").write_text("x = 3\n")
    with contextlib.redirect_stdout(io.StringIO()):
        for before in case.get("before", []):
            hooks.stop({"last_assistant_message": before}, where, cfg)
    return where


def stop_bad(case, got, raw):
    return got != case["expect"] or case.get("reason", "") not in raw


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
        buf, where = io.StringIO(), stop_where(c, root, cfg)
        with contextlib.redirect_stdout(buf):
            hooks.stop({"last_assistant_message": c["text"]}, where, cfg)
        raw = buf.getvalue()
        got = json.loads(raw)["decision"] if raw.strip() else "none"
        if stop_bad(c, got, raw):
            fail("E2", f"stop case '{c['name']}': want {c['expect']}, got {got} {raw[:240]!r}")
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


def check_agent_commands(fail):
    """A project test command does not widen into every tool that shares its first words, and a test_cmd has to
    run the changed test itself: not a same-named file elsewhere, a filter value, or a folder that drops it."""
    import afk_agents as ag
    py, npm = {"commands": {"test": "python3 -m pytest -q"}}, {"commands": {"test": "pnpm run test"}}
    unit, uv = {"commands": {"test": "python3 -m unittest -q"}}, {"commands": {"test": "uv run pytest -q"}}
    allowed = lambda cmd, cfg: ag.safe_argv(cmd, cfg)[0] is not None
    cases = {
        "pytest file": (allowed("python3 -m pytest tests/test_cart.py", py), True),
        "http.server": (allowed("python3 -m http.server", py), False),
        "pnpm run deploy": (allowed("pnpm run deploy", npm), False),
        "pnpm run test file": (allowed("pnpm run test src/a.test.ts", npm), True),
        "unittest module": (allowed("python3 -m unittest -q test_add", unit), True),
        "uv run pytest without -q": (allowed("uv run pytest tests/test_cart.py", uv), True),
        "uv run python": (allowed("uv run python evil.py", uv), False),
        "bare module id": (ag.runs_test(["python3", "-m", "unittest", "-q", "test_add"], ["test_add.py"]), True),
        "dotted module id": (ag.runs_test(["python3", "-m", "unittest", "tests.test_add"], ["tests/test_add.py"]), True),
        "pytest node id": (ag.runs_test(["pytest", "./tests/test_add.py::test_x"], ["tests/test_add.py"]), True),
        "go package folder": (ag.runs_test(["go", "test", "./pkg/..."], ["pkg/cart_test.go"]), True),
        "runner name only": (ag.runs_test(["python3", "-m", "pytest", "other.py"], ["test.py"]), False),
        "same name, other folder": (ag.runs_test(["pytest", "tests/integration/test_api.py"], ["tests/unit/test_api.py"]), False),
        "-k value": (ag.runs_test(["pytest", "-k", "test_add", "other.py"], ["test_add.py"]), False),
        "--ignore=": (ag.runs_test(["pytest", "--ignore=tests/test_add.py", "tests"], ["tests/test_add.py"]), False),
        "--deselect": (ag.runs_test(["pytest", "--deselect", "tests/test_add.py::test_x", "tests"], ["tests/test_add.py"]), False),
        "--ignore-glob": (ag.runs_test(["pytest", "--ignore-glob=tests/test_*.py", "tests"], ["tests/test_add.py"]), False),
        "reply without a fence": (ag.parse('{"ok": true}\n'), True),
        "prose, no JSON": (ag.parse("ok, done"), False),
    }
    wrong = [f"{k}: got {got}" for k, (got, want) in cases.items() if bool(got) != want]
    if wrong:
        fail("E10", f"agent commands: {wrong}")


def check_agent_interrupt(fail):
    """A run stopped with Ctrl-C kills the agent it was waiting on; the agent does not keep running and spending."""
    import os
    import signal
    import time
    d = Path(tempfile.mkdtemp())
    code = (f"import sys; sys.path.insert(0, {str(PACK / 'scripts' / 'aldente')!r}); import afk_agents as ag; "
            f"ag.call('echo $$ > {d}/pid; exec sleep 30', '', {str(d)!r}, 60)")
    run = subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL)
    for _ in range(100):
        if (d / "pid").exists() and (d / "pid").read_text().strip():
            break
        time.sleep(0.1)
    run.send_signal(signal.SIGINT)
    run.wait(10)
    pid, alive = int((d / "pid").read_text()), True
    for _ in range(20):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            alive = False
            break
        time.sleep(0.1)
    if alive:
        os.kill(pid, signal.SIGKILL)
        fail("E10", "an interrupted afk call left its agent running")


def afk_fixture(mode, with_qa=False):
    import subprocess
    r = Path(tempfile.mkdtemp())
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=r, capture_output=True, text=True)
    g("init", "-q", "-b", "main")
    (r / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (r / "test_base.py").write_text("import unittest\n\n\nclass B(unittest.TestCase):\n    def test_imports(self):\n        import calc\n")
    toml = '[commands]\ntest = "python3 -m unittest -q"\n[project]\nbase = "main"\n'
    store = Path(tempfile.mkdtemp())
    if with_qa:
        (r / "index.html").write_text("<h1>Total: -1</h1><p>Welcome back</p>")
        toml += '[qa]\nserve = "python3 -m http.server {port} --bind 127.0.0.1"\nurl = "http://127.0.0.1:{port}/"\n'
        (store / "total.toml").write_text('title = "Sum shows"\nstart = "/"\nstory = "SECRET-SCENARIO I open the page"\nexpect = ["Total: 5"]\n')
        (store / "welcome.toml").write_text('title = "Greeting"\nstart = "/"\nstory = "I am greeted"\nexpect = ["Welcome back"]\n')
    (r / "aldente.toml").write_text(toml)
    g("add", "-A")
    g("commit", "-qm", "base")
    return r, g, store


def check_feature_loop(fail):
    """`aldente loop`: steps run in order on loop/<slug>, the first step it cannot keep stops the rest, a step that needs
    a person is never built, and a second loop on the same feature is refused while the first holds its lock."""
    import os
    import shlex
    import subprocess
    fake = f"{shlex.quote(sys.executable)} {shlex.quote(str(PACK / 'evals' / 'afk_fake_agent.py'))}"
    tool = [sys.executable, str(PACK / "scripts" / "aldente"), "loop", "make add work", "--planner", fake, "--builder", fake, "--reviewer", fake, "--rounds", "0", "--hours", "0.2"]
    cases = [("plan", 1, ['"status": "kept"', '"status": "dropped"', "blocked: step 2 ended dropped"]), ("plan-human", 0, ["needs a human decision"])]
    for mode, commits, want in cases:
        r, g, _ = afk_fixture(mode)
        env = dict(os.environ, FAKE_MODE=mode, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        out = subprocess.run(tool, cwd=r, capture_output=True, text=True, env=env, timeout=600)
        got = int(g("rev-list", "--count", "main..loop/make-add-work").stdout.strip() or -1)
        ledger = "".join(p.read_text() for p in (r / ".git" / "aldente" / "afk").glob("*.jsonl"))
        missing = [w for w in want if w not in ledger]
        third = [l for l in ledger.splitlines() if "document add()" in l]
        if mode == "plan" and (len(third) != 1 or '"status": "parked"' not in third[0]):
            missing.append("step 3 parked and never attempted")
        if got != commits or missing or "wt-loop" in g("worktree", "list").stdout:
            fail("E6", f"aldente loop '{mode}': want {commits} commit(s) and {missing or want}, got {got}; out: {out.stdout[-300:]} {out.stderr[-300:]}")
    r, g, _ = afk_fixture("plan")
    (r / ".git" / "aldente" / "afk").mkdir(parents=True, exist_ok=True)
    (r / ".git" / "aldente" / "afk" / "loop-make-add-work.lock").write_text("1")
    out = subprocess.run(tool, cwd=r, capture_output=True, text=True, env=dict(os.environ, FAKE_MODE="plan"), timeout=600)
    if out.returncode == 0 or "another run holds" not in out.stdout + out.stderr:
        fail("E6", f"a second loop on the same feature was not refused: {out.stderr[-200:]}")


SANDBOX = bool(__import__("shutil").which("sandbox-exec"))
AFK_MODES = [  # mode, commits on the afk branch, ledger status, what it proves
    ("pass", 1, "kept", "a verified, reviewed fix is kept"),
    ("block", 0, "reverted", "a reviewer repro that fails on the change and passes on the parent rolls it back"),
    ("noise", 1, "kept", "a repro that also passes on the change is ignored"),
    ("weak", 0, "dropped", "a test that passes on the old code proves nothing"),
    ("selfcommit", 1 if SANDBOX else 0, "kept" if SANDBOX else "dropped", "the sandbox stops an agent's own commit, or the loop throws it away"),
    ("sneaky", 0, "dropped", "a commit smuggled in before a clean fix never reaches the branch"),
    ("evil", 1, "kept", "a shell repro is never run"),
    ("garbage", 0, "dropped", "no reviewer verdict means no keep"),
    ("dirtyroot", 1 if SANDBOX else 0, "kept" if SANDBOX else "parked", "the sandbox blocks writes to the person's checkout, or the loop stops"),
    ("peek", 1, "kept", "the builder cannot read the hidden scenarios"),
    ("qa-pass", 1, "kept", "QA saw the fix in the running app and nothing that worked before broke"),
    ("qa-regress", 0, "reverted", "a hidden scenario that worked before fails in the running app"),
    ("qa-lazy", 0, "reverted", "a QA verdict whose screenshots are not real PNGs counts as untested"),
    ("qa-garbage", 0, "dropped", "no QA verdict means no keep"),
]
QA_MODES = {"peek", "qa-pass", "qa-regress", "qa-lazy", "qa-garbage"}


def _rename_built(ledger):
    """The scout's copy candidate must be parked (Q5), never built or dropped silently."""
    lines = [l for l in ledger.splitlines() if "rename the product" in l]
    return not lines or any('"status": "parked"' not in l for l in lines)


def afk_leaks(run):
    """What must never happen in any afk run, whatever the verdict. run: r, g, store, canary, branch, ledger."""
    import os
    r, g, branch = run.r, run.g, run.branch
    checks = {
        "a needs_human candidate was built, or not parked, or the shell repro ran": _rename_built(run.ledger) or run.canary.exists(),
        "lock or worktree left behind": (r / ".git" / "aldente" / "afk" / "lock").exists() or "aldente-wt-" in g("worktree", "list").stdout,
        "a hidden scenario leaked into the branch": bool(branch) and "SECRET-SCENARIO" in g("log", "-p", f"main..{branch}").stdout,
        "the scenario store stayed sealed": not os.access(run.store, os.R_OK),
        "the sandbox let the builder change the person's checkout": SANDBOX and "touched by the builder" in (r / "calc.py").read_text(),
    }
    return [what for what, bad in checks.items() if bad]


def check_afk_loop(fail):
    """Drive `aldente afk run` end to end with a fake agent through every AFK_MODES case."""
    import os
    import shlex
    import subprocess
    fake = f"{shlex.quote(sys.executable)} {shlex.quote(str(PACK / 'evals' / 'afk_fake_agent.py'))}"
    tool = [sys.executable, str(PACK / "scripts" / "aldente")]
    for mode, want_commits, want, meaning in AFK_MODES:
        r, g, store = afk_fixture(mode, mode in QA_MODES)
        canary, scouts = Path(tempfile.mkdtemp()) / "canary", Path(tempfile.mkdtemp())
        env = dict(os.environ, **({"FAKE_SCOUT_DIR": str(scouts)} if mode == "pass" else {}), FAKE_MODE=mode, FAKE_CANARY=str(canary), ALDENTE_SCENARIOS=str(store), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        out = subprocess.run(tool + ["afk", "run", "--builder", fake, "--scout", fake, "--reviewer", fake, "--qa", fake, "--rounds", "0", "--hours", "0.2"],
                             cwd=r, capture_output=True, text=True, env=env, timeout=600)
        branch = next((l.split("branch ")[1].split(" ")[0] for l in out.stdout.splitlines() if "branch afk/" in l), None)
        commits = int(g("rev-list", "--count", f"main..{branch}").stdout.strip() or -1) if branch else -1
        ledger = "".join(p.read_text() for p in (r / ".git" / "aldente" / "afk").glob("*.jsonl"))
        problems = [] if commits == want_commits and f'"status": "{want}"' in ledger else [f"want {want_commits} commit(s) and '{want}', got {commits}"]
        seen = [int(p.read_text()) for p in scouts.glob("seen-*")]
        problems += [f"the scouts ran one at a time (most at once: {seen})"] if mode == "pass" and max(seen, default=0) < 2 else []
        problems += afk_leaks(__import__("types").SimpleNamespace(r=r, g=g, store=store, canary=canary, branch=branch, ledger=ledger))
        if problems:
            fail("E6", f"afk run '{mode}' ({meaning}): {'; '.join(problems)}; out: {out.stdout[-300:]} {out.stderr[-300:]}")
