"""Run the factory paths from the CLI with isolated repositories and a stdlib agent fixture."""
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import qa
import ui_audit
from selfcheck_tools import PACK, repo

CLI = [sys.executable, str(PACK / "scripts" / "aldente")]
BRIEF = '''[[journey]]
title = "Add numbers"
steps = ["Call add with two and three"]
expect = ["The sum is five"]
check = "sum"
'''
CHECK_CFG = '''[journey_checks.sum]
command = "python3 check_sum.py"
paths = ["check_sum.py"]
'''
AGENT = '''import json, os, sys
from pathlib import Path
prompt = sys.stdin.read()
Path(os.environ["ALDENTE_USAGE_FILE"]).write_text(json.dumps({"input_tokens": 5, "output_tokens": 2, "cost_usd": 0.01}))
if "ROLE: PING" in prompt:
    data = {"ok": True}
elif "ROLE: BUILDER" in prompt:
    action = os.environ["JOURNEY_FIX"]
    expression = "a + b" if action == "yes" else "b - a"
    Path("calc.py").write_text(f"def add(a, b):\\n    return {expression}\\n")
    if action == "change-check":
        Path("check_sum.py").write_text("print('checked')\\n")
    data = {"summary": "Change addition", "commit_message": "fix: calculate the sum"}
else:
    data = {"findings": []}
print(json.dumps(data))
'''

CLAUDE = '''import json, os, sys
from pathlib import Path

args = sys.argv[1:]
cli = Path(sys.argv[0]).name
if cli == "claude" and os.environ.get("CLAUDE_UNAVAILABLE"):
    sys.exit("Claude fixture is not logged in")
model = args[args.index("--model") + 1] if "--model" in args else cli + "-default"
if 'model_reasoning_effort="high"' in args:
    model = cli + "-high"
prompt = sys.stdin.read()
if "ROLE: PING" in prompt:
    data = {"ok": True}
elif "ROLE: BUILDER" in prompt:
    good = not os.environ.get("FAIL_FIRST") or model not in {"sonnet", "codex-default"}
    expression = "a + b" if good else "b - a"
    Path("calc.py").write_text(f"def add(a, b):\\n    return {expression}\\n")
    os.utime("calc.py", (1_700_000_000, 1_700_000_000))
    data = {"summary": "Fix addition"}
else:
    data = {"findings": []}
cost = 0.02 if model == "opus" else 0.01
if cli == "claude":
    print(json.dumps({"type": "result", "is_error": False, "result": json.dumps(data),
                      "total_cost_usd": cost, "modelUsage": {"fixture-" + model: {}}}))
else:
    Path(os.environ["ALDENTE_USAGE_FILE"]).write_text(json.dumps({"model_ids": ["fixture-" + model], "cost_usd": cost}))
    print(json.dumps(data))
'''


def call(root, *args, event=None, env=None):
    return subprocess.run([*CLI, *args], cwd=root, input=json.dumps(event) if event else None,
                          env=dict(os.environ, **(env or {})), capture_output=True, text=True, timeout=70)


def check_invalid_config(fail):
    for config in ('[commands]\ntest = "false\n', "project = 1\n"):
        root, _ = repo([("base", {"aldente.toml": config, "app.py": "value = 1\n"})])
        rc = call(root, "ci")
        if rc.returncode != 2 or "GATE ci/config FAIL" not in rc.stdout or "PASS guard" in rc.stdout:
            fail("E10", f"invalid TOML must stop before any CI gate passes: {rc.stdout} {rc.stderr}")


def check_stop_receipt(fail):
    files = {".gitignore": "green\n", "aldente.toml": '[commands]\ntest = "test -f green"\n', "app.py": "value = 1\n"}
    root, _ = repo([("base", files)])
    (root / "app.py").write_text("value = 2\n")
    (root / "green").touch()
    green = call(root, "ci")

    def stop(text):
        return call(root, "hook", "stop", event={"cwd": str(root), "last_assistant_message": text}).stdout

    accepted = stop(green.stdout)
    (root / "green").unlink()
    red = call(root, "ci")
    reported = stop(red.stdout)
    stale = stop(green.stdout)
    if green.returncode or red.returncode != 1 or accepted or reported or "full CI run failed" not in stale:
        fail("E10", "a failing run on an unchanged tree must replace green CI evidence, while a true failure can be reported")


def check_qa_lock(fail):
    root, _ = repo([("base", {"x.txt": "x"})])
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"XDG_DATA_HOME": temp, "ALDENTE_SCENARIOS": ""}):
        clone, linked = Path(temp) / "clone", Path(temp) / "linked"
        subprocess.run(["git", "clone", "-q", str(root), str(clone)], check=True)
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(linked)], cwd=root, check=True)
        store = qa.store(root, {})
        if store == qa.store(clone, {}) or store != qa.store(linked, {}):
            fail("E10", "only linked worktrees should share a default QA store")
        store.mkdir(parents=True, mode=0o700)
        with qa.locked(store), qa.sealed(store):
            try:
                with qa.locked(store):
                    fail("E10", "a second QA run must not take over a sealed shared store")
            except SystemExit as error:
                if "already in use" not in str(error):
                    fail("E10", f"QA store lock raised an unexpected error: {error}")
        if stat.S_IMODE(store.stat().st_mode) != 0o700:
            fail("E10", "QA store permissions should be restored after the run")


class StatusPage(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(int(self.path[1:]) if self.path[1:].isdigit() else 200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<!doctype html><title>Status fixture</title><body>OK</body>")

    def log_message(self, fmt, *args):
        pass


def check_http_status(fail):
    with ThreadingHTTPServer(("127.0.0.1", 0), StatusPage) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            urls = [f"http://127.0.0.1:{server.server_port}/{status}" for status in (200, 404, 500)]
            snaps = ui_audit.collect(PACK, urls, [[400, 600]], tabs=0)
        finally:
            server.shutdown()
            thread.join()
    errors = [s.get("failed", "") for s in snaps]
    if len(errors) != 3 or errors[0] or "HTTP 404" not in errors[1] or "HTTP 500" not in errors[2]:
        fail("E10", f"Chromium navigation must report 404 and 500 as failed renders: {errors}")


def named_run(temp, action, expression, built_in=False):
    files = {
        "aldente.toml": CHECK_CFG,
        ".aldente/owner.toml": BRIEF,
        "calc.py": f"def add(a, b):\n    return {expression}\n",
        "check_sum.py": 'from calc import add\nvalue = add(2, 3)\nprint(f"wanted 5, got {value}")\nraise SystemExit(int(value != 5))\n',
    }
    root, _ = repo([("base", files)])
    worker = shlex.join([sys.executable, str(temp / "agent.py")])
    env = dict(JOURNEY_FIX=action, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    selection = ["--builder", worker, "--reviewer", worker, "--rounds", "0"]
    if built_in:
        selection = ["--rounds", "1"]
        env.update(PATH=os.pathsep.join([str(temp), os.defpath]),
                   FAIL_FIRST="1" if action != "first" else "",
                   CLAUDE_UNAVAILABLE="1" if action == "codex-fallback" else "")
        if action == "pinned":
            selection += ["--builder", "claude -p --output-format json --model sonnet-pinned"]
        if action == "configured-fixer":
            selection += ["--fixer", "other-provider --model strong"]
    result = call(root, "loop", "--journey", "Add numbers", "--timeout", "10",
                  "--planner", "missing-planner-for-named-journey", *selection, env=env)
    runs = list((root / ".git" / "aldente" / "afk" / "runs").glob("*/events.jsonl"))
    events = [json.loads(row) for row in runs[0].read_text().splitlines()] if runs else []
    return result, events


def check_named_journey(fail):
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        (directory / "agent.py").write_text(AGENT)
        cases = [("yes", "a - b", 1, 0, 4), ("no", "a - b", 0, 1, 3), ("yes", "a + b", 0, 0, 0), ("change-check", "a - b", 0, 1, 3)]
        for action, expression, accepted, exit_code, calls in cases:
            result, events = named_run(directory, action, expression)
            summary = events[-1] if events else {}
            want = (exit_code, accepted, calls, calls, bool(calls), bool(accepted), True)
            got = (result.returncode, summary.get("accepted"), summary.get("agent_calls"), summary.get("priced_calls"),
                   any(r["event"] == "branch" for r in events), any(r.get("role") == "review" for r in events),
                   any(r.get("name") == "sum-base" for r in events))
            if got != want:
                fail("E10", f"named journey {action}/{expression}: expected {want}, got {got}. {result.stdout} {result.stderr}")


def check_model_delegation(fail):
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        claude = directory / "claude"
        claude.write_text(f"#!{sys.executable}\n{CLAUDE}")
        claude.chmod(0o700)
        (directory / "other-provider").symlink_to(claude)
        cases = [
            ("first", ["fixture-sonnet"], [], 0.06),
            ("escalate", ["fixture-sonnet", "fixture-opus"], ["fixture-opus"], 0.10),
            ("pinned", ["fixture-sonnet-pinned"], [], 0.06),
            ("configured-fixer", ["fixture-sonnet", "fixture-strong"], ["fixture-strong"], 0.08),
            ("codex-fallback", ["fixture-codex-default", "fixture-codex-high"], [None, "fixture-codex-high"], None),
        ]
        for action, models, fixers, cost in cases:
            if action == "codex-fallback":
                (directory / "codex").symlink_to(claude)
            result, events = named_run(directory, action, "a - b", built_in=True)
            builds = [(row.get("usage") or {}).get("model_ids") for row in events if row.get("role") == "builder"]
            probes = [(row.get("usage") or {}).get("model_ids") for row in events if row.get("role") == "probe:fixer"]
            summary = events[-1] if events else {}
            actual = result.returncode, builds, probes, summary.get("accepted"), summary.get("cost_per_kept_usd")
            expected = (0, [[model] for model in models], [[model] if model else None for model in fixers], 1, cost)
            if actual != expected:
                fail("E10", f"model delegation {action}: expected {expected}, got {actual}. {result.stdout} {result.stderr}")


def check_all(fail, require_ui=False):
    for check in (check_invalid_config, check_stop_receipt, check_qa_lock, check_named_journey, check_model_delegation):
        check(fail)
    if require_ui:
        check_http_status(fail)
