"""Checks for the agent processes and agent-supplied commands of the afk loop (afk_agents.py)."""
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import afk_agents as ag


def check_probe_retry(fail):
    """An agent that ignores the ping once is asked again, so one stray reply does not stop a run."""
    d = Path(tempfile.mkdtemp())
    (d / "agent.py").write_text("import pathlib, sys\nf = pathlib.Path(sys.argv[1])\n"
                                "print('```json\\n{\"ok\": true}\\n```' if f.exists() else 'What are you working on?')\nf.touch()\n")
    if not ag.works(shlex.join([sys.executable, str(d / "agent.py"), str(d / "asked")]), d)[0]:
        fail("E10", "an agent that ignored the ping once was not asked again")


def check_specialists(fail):
    import feature_loop
    from unittest.mock import Mock

    cfg = {"afk": {"specialists": {"backend": "custom", "frontend": "other"}}}
    ctx = SimpleNamespace(agents={"builder": "default"}, cfg=cfg, a=SimpleNamespace(builder=None),
                          root=PACK, profiles={"readonly": None}, evidence=Mock())
    step = {"title": "save", "specialty": "backend"}
    with patch.object(ag, "probe", return_value=([], [])) as probe, patch.object(feature_loop.L, "after_agent", return_value=None):
        choices = [feature_loop.assign(ctx, step) for _ in range(2)]
        ctx.a.builder = "default"
        choices.append(feature_loop.assign(ctx, dict(step, specialty="frontend")))
    if choices != ["default"] * 3 or probe.call_count != 1:
        fail("E10", "failed specialty probes must be cached and --builder must skip specialty probes")


def check_runner_selection(fail):
    check_specialists(fail)
    args = SimpleNamespace(builder=None, scout=None, reviewer=None, qa=None)
    with patch.object(ag.shutil, "which", side_effect=lambda name: "/bin/codex" if name == "codex" else None):
        codex = ag._wanted({}, args, False)
    expected = {
        "builder": ["codex exec --sandbox workspace-write -"],
        "fixer": ['codex exec --sandbox workspace-write -c \'model_reasoning_effort="high"\' -'],
        "scouts": ["codex exec --sandbox read-only -"],
        "reviewers": ["codex exec --sandbox read-only -"],
    }
    if codex != expected:
        fail("E10", f"a Codex-only installation needs defaults for every CLI role, got {codex}")
    config = {"afk": {"builder": "repo-builder", "scouts": ["custom-scout"], "reviewers": ["custom-reviewer"], "qa": "custom-browser"}}
    args.builder = "flag-builder"
    with patch.object(ag.shutil, "which", return_value=None):
        custom = ag._wanted(config, args, True)
    if custom != {"builder": ["flag-builder"], "scouts": ["custom-scout"], "reviewers": ["custom-reviewer"], "qa": ["custom-browser"]}:
        fail("E10", f"explicit CLI commands should work without any built-in agent installed, got {custom}")
    args.builder = None
    args.fixer = ["flag-fixer"]
    with patch.object(ag.shutil, "which", return_value=None):
        configured = ag._wanted({"afk": {"builder": ["first", "second"], "fixer": ["repo-fixer"]}}, args, False)
    if (configured["builder"], configured["fixer"]) != (["first", "second"], ["flag-fixer"]):
        fail("E10", f"ordered builder candidates and fixer flag precedence were lost: {configured}")
    args.planner = None
    with patch.object(ag.shutil, "which", return_value="/bin/claude"):
        planning = [
            ag._wanted({}, args, False)["planner"][0].split()[-4:],
            ag._wanted(config, args, False)["planner"],
            ag._wanted({"afk": {"planner": "repo-planner"}}, args, False)["planner"],
        ]
        args.planner = ["flag-planner"]
        planning.append(ag._wanted(config, args, False)["planner"])
    if planning != [["--model", "opus", "--effort", "medium"], ["custom-scout"], ["repo-planner"], ["flag-planner"]]:
        fail("E10", f"planner should use its own role and honor configured overrides, got {planning}")


def check_runner_output(fail):
    code = 'import json, sys; print("Starting agent", file=sys.stderr); print(json.dumps({"prompt": sys.stdin.read()}))'
    cmd = shlex.join([sys.executable, "-c", code])
    with tempfile.TemporaryDirectory() as cwd:
        verdict, output, rc = ag.call(cmd, "Inspect the app", cwd, 5)
    if rc or verdict != {"prompt": "Inspect the app"} or "Starting agent" not in output:
        fail("E10", "plain JSON on stdout should be accepted even when the CLI logs progress on stderr")


def check_agent_commands(fail):
    """A project test command does not widen into every tool that shares its first words, and a test_cmd has to
    run the changed test itself: not a same-named file elsewhere, a filter value, or a folder that drops it."""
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


def check_goals(fail):
    """Every --goal preset says what it aims at and gives the four scouts a lens each; the planner, scout and builder
    briefs carry the goal line, and the person's own words pass through as the goal."""
    import json
    import afk
    for name, g in afk.GOALS.items():
        if not (isinstance(g.get("says"), str) and len(g.get("lenses") or []) == 4 and all(isinstance(l, str) and l for l in g["lenses"])):
            fail("E6", f"data/goals.json '{name}': needs says and exactly 4 lenses")
    briefs = json.loads((PACK / "data" / "afk-briefs.json").read_text())
    for role in ("scout", "planner", "builder"):
        if "{goal}" not in briefs[role]:
            fail("E6", f"data/afk-briefs.json '{role}' has no {{goal}} line")
    if afk.goal("Hungarian copy")[0] != "Goal of this run: Hungarian copy. Leave out anything that does not serve it.\n" or afk.goal(None)[0]:
        fail("E6", "afk.goal: own words must become the goal line, and no goal must add no line")


def check_generated_header(fail):
    """Generated-file markers are whole words on a comment line. Splitting them (EDI[T], genera[t]ed) let quality.py dodge its own scan."""
    import quality
    src = (PACK / "scripts/aldente/quality.py").read_text()
    marker = next((line for line in src.splitlines() if "DO NOT EDIT" in line), "")
    planted = "\n".join([marker, *src.splitlines()[:19]])
    if not all(s in src for s in ("DO NOT EDIT", "@generated", "<auto-generated")):
        fail("E7", "write the generated-file markers whole. Splitting them (EDI[T], genera[t]ed) is how quality.py dodged its own scan.")
    elif quality.generated("scripts/aldente/quality.py", src) or quality.generated("scan.py", planted):
        fail("E7", "quality.py is classified as generated, so the ratchet skips its own detector. Match those markers only on a comment line.")
    header = "// Code generated by protoc-gen-go. DO NOT EDIT.\npackage pb\nfunc Reset() {}\n"
    for prefix in ("", "\ufeff"):
        if not quality.generated("b.go", prefix + header):
            fail("E7", f"a generated comment header with prefix {prefix!r} must skip the file")
