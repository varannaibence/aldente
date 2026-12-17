"""Fixtures for repo-specific session context and the owner workflow."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from selfcheck_tools import PACK, captured, repo

TOOL = [sys.executable, str(PACK / "scripts" / "aldente")]


def start(process_cwd, hook_cwd=None):
    event = json.dumps({"cwd": str(hook_cwd)}) if hook_cwd else ""
    return subprocess.run([*TOOL, "hook", "session-start"], cwd=process_cwd, input=event, capture_output=True, text=True, check=True).stdout


def check_session_start(fail):
    a, _ = repo([("a", {"aldente.toml": '[skills]\ngate = "ask"\n', "work/a.py": "x = 1\n", ".aldente/owner.toml": ""})])
    b, _ = repo([("b", {"aldente.toml": '[skills]\ngate = "off"\n'})])
    subprocess.run(["git", "switch", "-qc", "second"], cwd=b, check=True)
    out_a = start(b, a / "work")
    out_b = start(a, b)
    for root, branch, gate, output in [(a, "main", "ask", out_a), (b, "second", "off", out_b)]:
        expected = [f"Aldente repo: {root} [{branch}]", f"Config: {root / 'aldente.toml'}", f"Skill gate: {gate}"]
        if output.splitlines()[:3] != expected:
            fail("E10", f"session-start should report the repo, branch, path and gate for the event cwd: {expected}")
    if ".aldente/owner.toml" not in out_a or ".aldente/owner.toml" in out_b or start(b) != out_b:
        fail("E10", "session-start should point to an existing owner brief and use its process cwd when stdin is empty")
    (b / "aldente.toml").write_text("project = 1\n")
    if start(b, a / "work") != out_a:
        fail("E10", "a hook should use only the event's repo configuration")
    with tempfile.TemporaryDirectory() as outside:
        if start(a, Path(outside)).strip():
            fail("E10", "session-start should be silent when the event cwd is outside Git")


def check_session_config(fail):
    root, shas = repo([("start", {"app.py": "x = 1\n"})])
    subprocess.run(["git", "switch", "-q", "--detach"], cwd=root, check=True)
    defaults = start(root)
    (root / "aldente.toml").write_text("[skills\n")
    malformed = start(root)
    if f"[detached {shas[0][:7]}" not in defaults or "Config: defaults" not in defaults:
        fail("E10", "session-start should identify detached HEAD and report defaults for an absent config")
    if "aldente.toml unreadable" not in malformed or "defaults" not in malformed:
        fail("E10", "session-start should report the diagnostic when it falls back from an invalid config")


def check_context(fail):
    root, _ = repo([("start", {"aldente.toml": '[skills]\ngate = "ask"\n', ".aldente/owner.toml": "", "src/app.py": "x = 1\n"})])
    core = subprocess.check_output([*TOOL, "context"], cwd=root / "src", text=True)
    own = subprocess.check_output([*TOOL, "context", "aldente-own"], cwd=root, text=True)
    missing = subprocess.run([*TOOL, "context", "../own"], cwd=root, capture_output=True, text=True)
    header = [f"Aldente repo: {root} [main]", f"Config: {root / 'aldente.toml'}"]
    for output, skill in [(core, "aldente"), (own, "aldente-own")]:
        if output.splitlines()[:2] != header or f"\nname: {skill}\n" not in output or "Skill gate:" in output:
            fail("E10", f"context should show the same checkout and the packaged {skill} skill without hook policy")
    if ".aldente/owner.toml" not in own or missing.returncode != 2 or missing.stdout:
        fail("E10", "context should point to the owner brief and reject unknown skill names")


def check_owner_journeys(fail):
    import owner

    root, _ = repo([("base", {"app.py": "x = 1\n"})])
    path = root / owner.BRIEF
    path.parent.mkdir()
    sections = "".join(f'[{name}]\nsays = "Known {name}"\nevidence = ["app.py:1"]\n' for name in owner.SECTIONS)
    complete = '[[journey]]\ntitle = "Edit profile"\nsteps = ["Save a name", "Reload"]\nexpect = ["The new name remains"]\n'
    bad_cases = [
        (complete.replace('"Edit profile"', '"  "'), "journey 1: title"),
        (complete.replace('["Save a name", "Reload"]', '"Save a name"'), "journey 1: steps"),
        (complete + '[[journey]]\ntitle = "Invite"\nsteps = ["Request a new link"]\n', "journey 2: expect"),
        ('[journey]\ntitle = "Edit profile"\n', "use [[journey]]"),
    ]
    for data, want in [("", "ready"), (complete, "ready"), *bad_cases]:
        path.write_text(sections + data)
        rc, output = captured(owner.run, root)
        if (rc == 0) != (want == "ready") or want not in output:
            fail("E10", f"owner journey: wanted {want!r}, got {output!r}")


def check_committed_ci(fail):
    import afk_loop
    import config

    check = 'import subprocess\nassert subprocess.check_output(["git", "log", "-1", "--format=%s"], text=True).strip() == "base"\n'
    root, commits = repo([("base", {"aldente.toml": '[commands]\ntest = "python3 check_commit.py"\n', "check_commit.py": check})])
    ctx = SimpleNamespace(wt=root, kept_sha=commits[0], cfg=config.load(root), qa={}, evidence=None, a=SimpleNamespace())
    baseline, _ = afk_loop.ci_check(ctx)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-qm", "candidate"], cwd=root, check=True)
    with patch.object(afk_loop, "review", return_value=(1, [])) as review:
        feedback, rejected = afk_loop.judged(ctx, {}, [])
    if baseline or not rejected or not feedback or "GATE ci/test FAIL" not in feedback or review.called:
        fail("E10", "a commit that fails full CI should be rejected before review even when the base passed")


def check_review_budget(fail):
    import afk_loop
    import time

    root, commits = repo([("base", {"app.py": "x = 1\n"})])
    ctx = SimpleNamespace(wt=root, head=commits[0], kept_sha=commits[0], qa={},
                          deadline=time.time() + 60, a=SimpleNamespace(rounds=1))
    verdicts = [("incomplete", False), ("missing validation", True), (None, True)]
    with patch.object(afk_loop, "judged", side_effect=verdicts), patch.object(
            afk_loop, "build_once", return_value=({}, None)) as build:
        status, _, _ = afk_loop.attempt(ctx, {"title": "validate input"})
    if status != "kept" or build.call_count != 2 or build.call_args.args[2] != "missing validation":
        fail("E10", "an incomplete review used the only fix round")


def check_all(fail):
    for check in (check_session_start, check_session_config, check_context, check_owner_journeys, check_committed_ci, check_review_budget):
        check(fail)
