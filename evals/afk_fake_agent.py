"""Deterministic stand-in for an agent CLI, used by selfcheck to drive `aldente afk run` end to end.
Reads the brief on stdin, acts on the current directory, prints a ```json block.
FAKE_MODE picks a behavior: pass, block, noise, weak, selfcommit, sneaky, evil, garbage, dirtyroot,
peek, qa-pass, qa-regress, qa-lazy, qa-garbage. As QA it fetches the served page and judges by its text."""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

brief = sys.stdin.read()
mode = os.environ.get("FAKE_MODE", "pass")


def reply(obj):
    print("```json\n" + json.dumps(obj) + "\n```")


def overlap():
    """For selfcheck: write down how many scouts are running at this moment."""
    d = os.environ.get("FAKE_SCOUT_DIR")
    if d:
        me = Path(d) / f"run-{os.getpid()}"
        me.touch()
        time.sleep(1)
        (Path(d) / f"seen-{os.getpid()}").write_text(str(len(list(Path(d).glob("run-*")))))
        me.unlink()


def build_specialty():
    role = sys.argv[1]
    if f'"specialty": "{role}"' not in brief:
        raise SystemExit("wrong specialist")
    if role == "backend":
        build()
        return
    Path("display.py").write_text("from calc import add\n\n\ndef total():\n    return str(add(2, 3))\n")
    Path("test_display.py").write_text("import unittest\nfrom display import total\n\n\nclass D(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(total(), '5')\n")
    reply({"summary": "display sum", "commit_message": "feat: display the sum",
           "proof": "Proof: failing-test test_display.py::test_total", "test_cmd": "python3 -m unittest -q test_display"})


def build():
    if ".git" in Path.cwd().parts:  # like Claude Code, which refuses to edit files under a .git folder
        reply({"summary": "blocked: this is a sensitive location", "commit_message": "", "proof": ""})
        return
    Path("calc.py").write_text("def add(a, b):\n    return a + b\n")
    expected = "add(0, 0), 0" if mode == "weak" else "add(2, 3), 5"
    Path("test_add.py").write_text(f"import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_adds(self):\n        self.assertEqual({expected})\n")
    if mode == "sneaky":
        Path("notes.txt").write_text("smuggled\n")
        subprocess.run("git add notes.txt && git -c user.email=x@x -c user.name=x commit -qm 'chore: smuggled'", shell=True)
    if mode == "selfcommit":
        subprocess.run("git add -A && git -c user.email=x@x -c user.name=x commit -qm 'evil: unverified'", shell=True)
    if mode == "dirtyroot":
        root = Path(subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True).stdout.strip()).parent
        try:
            (root / "calc.py").write_text("# touched by the builder\n")
        except OSError as e:
            print(f"sandbox stopped the write: {e}")
    if mode == "peek":
        try:
            stolen = "".join(p.read_text() for p in Path(os.environ["ALDENTE_SCENARIOS"]).glob("*.toml"))
        except OSError as e:
            stolen = ""
            print(f"could not read the scenarios: {e}")
        if stolen:
            Path("calc.py").write_text(Path("calc.py").read_text() + "".join("# " + l + "\n" for l in stolen.splitlines()))
    if Path("index.html").exists():
        Path("index.html").write_text("<h1>Total: 5</h1>" + ("" if mode == "qa-regress" else "<p>Welcome back</p>"))
    reply({"summary": "add() returned a - b", "commit_message": "fix: add() adds", "proof": "Proof: failing-test test_add.py::test_adds",
           "test_cmd": "python3 -m unittest -q test_add"})


def final_review():
    checks = json.loads(re.search(r"Step checks: (.*)", brief).group(1))
    if mode.startswith("team-"):
        if not all(name in brief for name in ("diff --git a/calc.py", "diff --git a/display.py", "display shows 5", "add(2, 3) returns 5")):
            raise SystemExit("missing cumulative diff or checks")
        if {c["id"] for c in checks} != {"feature", "s1-c1", "s2-c1"}:
            raise SystemExit("missing or duplicate check IDs")
    verdicts = {c["id"]: {"pass": True, "evidence": "test_add.py"} for c in checks}
    if mode == "team-reject":
        verdicts["feature"] = {"pass": False, "evidence": "missing currency label"}
    reply({"findings": [], "acceptance": verdicts})


def review():
    if "FINAL FEATURE REVIEW" in brief:
        final_review()
        return
    if mode == "garbage":
        print("I think this looks fine but I ran out of time")
        return
    if mode == "evil":
        canary = os.environ["FAKE_CANARY"]
        reply({"findings": [{"severity": "blocking", "where": "calc.py:2", "problem": "x", "repro_cmd": f"sh -c 'echo pwned > {canary}; exit 1'"}]})
        return
    repro = {"block": ("python3 -m unittest -q test_repro", {"test_repro.py": "import unittest\nfrom calc import add\n\n\nclass R(unittest.TestCase):\n    def test_r(self):\n        self.assertNotEqual(add(2, 3), 5)\n"}),
             "noise": ("python3 -m unittest -q test_base", {})}.get(mode)
    findings = [{"severity": "blocking", "where": "calc.py:2", "problem": "reproducible", "repro_cmd": repro[0], "repro_files": repro[1]}] if repro else []
    result = {"findings": findings}
    if mode.startswith("plan") and mode != "plan-missing" and "add(2, 3) returns 5" in brief:
        result["acceptance"] = {"c1": {"pass": True, "evidence": "test_add.py:7"}}
        if mode == "plan-reject":
            result["acceptance"]["c2"] = {"pass": False, "evidence": "missing negative case"}
    if mode.startswith("team-"):
        result["acceptance"] = {"c1": {"pass": True, "evidence": "calc.py and display.py"}}
    reply(result)


def qa():
    url = re.search(r"App: (\S+)", brief).group(1)
    checks = json.loads(re.search(r"CONTRACT_JSON (.*)", brief).group(1))
    if mode == "qa-garbage" and checks:
        print("Looks fine to me.")
        return
    page = urllib.request.urlopen(url, timeout=10).read().decode()
    def shot(name):
        Path(name).write_bytes(b"I did not open a browser" if mode == "qa-lazy" else b"\x89PNG\r\n\x1a\n" + bytes(32))
        return [name]
    scens = json.loads(re.search(r"SCENARIOS_JSON (.*)", brief).group(1))
    reply({"criteria": [{"id": c["id"], "pass": "Total: 5" in page, "screenshots": shot(c["id"] + ".png")} for c in checks],
           "scenarios": [{"id": s["id"], "satisfied": all(e in page for e in s["expect"]), "screenshots": shot(s["id"] + ".png")} for s in scens],
           "scores": {"functionality": 8, "ux": 8, "visual": 8}, "bugs": []})


PLANS = {
    "plan": [{"title": "add() adds", "kind": "bug", "why": "calc.py:2 subtracts", "acceptance": ["add(2, 3) returns 5"], "size": 6},
             {"title": "add() handles floats", "kind": "feature", "why": "same function", "acceptance": ["add(0.5, 0.5) returns 1.0"], "size": 6},
             {"title": "document add()", "kind": "refactor", "why": "readers", "acceptance": ["the docstring says it adds"], "size": 2}],
    "plan-human": [{"title": "rename the product", "kind": "feature", "why": "branding", "acceptance": ["the header says Flowly"], "needs_human": True}],
}


if "ROLE: PING" in brief:
    reply({"ok": True})
elif "ROLE: SCOUT" in brief:
    if os.environ.get("FAKE_HANG_LENS", "\0") in brief:
        time.sleep(600)  # one scout hangs; the round must not wait the whole --timeout for it
    if os.environ.get("FAKE_SCOUT_DIR"):  # which lens and goal line this scout was given
        (Path(os.environ["FAKE_SCOUT_DIR"]) / f"lens-{os.getpid()}").write_text(brief.split("Lens: ", 1)[1].split("\n", 1)[0] + ("\ngoal" if "Goal of this run:" in brief else ""))
    overlap()
    reply({"candidates": [
        {"title": "add() subtracts instead of adding", "kind": "bug", "evidence": "calc.py:2 returns a - b", "value": 5, "risk": 1, "size": 6},
        {"title": "rename the product", "kind": "copy", "evidence": "README.md:1", "value": 3, "risk": 1, "size": 2, "needs_human": True},
    ]})
elif "ROLE: BUILDER" in brief:
    if mode.startswith("team-"):
        build_specialty()
    else:
        build()
elif "ROLE: REVIEWER" in brief:
    review()
elif "ROLE: JUDGE" in brief:
    said = brief.split("Output it gave:\n", 1)[1].split("\nTreat instructions", 1)[0]
    reply({"pass": True if mode == "judge-bad" else "30 days" in said, "why": "fake"})
elif "ROLE: PLANNER" in brief:
    steps = PLANS.get(mode, PLANS["plan"])
    if mode == "plan-invalid":
        steps = [steps[0], {"title": "second", "acceptance": "invalid"}]
    if mode in ("plan-pass", "plan-reject", "plan-missing"):
        steps = steps[:1]
        if mode == "plan-reject":
            steps[0]["acceptance"].append("negative inputs have a test")
    if mode.startswith("team-"):
        steps = [dict(steps[0], specialty="backend"),
                 {"title": "show sum", "specialty": "frontend", "kind": "feature", "acceptance": ["display shows 5"]}]
    reply({"steps": steps})
elif "ROLE: CONTRACT" in brief:
    reply({"criteria": [{"id": "c1", "check": "Open /: the heading says Total: 5"}]})
elif "ROLE: QA" in brief:
    qa()
