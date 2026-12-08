"""Replay skillpack scenarios or score evidence from a separately observed run."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib

from selfcheck_cases import PACK, config, hooks, transcript

SUITE = PACK / "evals" / "skillpack.toml"
REPLAYS = PACK / "evals" / "skillpack-replay.jsonl"
SKILLS = PACK / "skills"
ROUTER = SKILLS / "aldente" / "SKILL.md"
CHECK_STATES = {"pass", "fail", "error", "unrun"}
SKILL_COUNT = re.compile(r"(?i)\b(?:\d+|sixteen|seventeen|eighteen|nineteen|twenty(?:[-\s][a-z]+)?|thirty(?:[-\s][a-z]+)?)\s+skills say what to do")


def check_readme(fail):
    """The README once said 16 skills while skills/ had 25 (9e6bc18). The folders are the count."""
    readme = (PACK / "README.md").read_text()
    names = sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))
    if m := SKILL_COUNT.search(readme):
        fail("L14", f"README says '{m.group(0)}' but skills/ has {len(names)}. Delete the number; the folders are the count.")
    rows = re.findall(r"^\| `([a-z][a-z0-9-]*)` \|", readme, re.M)
    if sorted(rows) != names or len(rows) != len(set(rows)):
        fail("L14", f"README skill table {rows} does not list skills/ {names} once each.")


def evidence(condition, message):
    if not condition:
        raise ValueError(message)


def events(row, pattern):
    trace = row["events"]
    evidence(isinstance(trace, list) and all(isinstance(s, str) and re.fullmatch(pattern, s) for s in trace),
             "events must be a list of valid events for this task")
    return trace


def activation(case, row):
    trace = events(row, r"action|load:[\w-]+")
    first = trace.index("action") if "action" in trace else 0
    seen = {s.removeprefix("load:") for s in trace[:first]}
    loaded = [s.removeprefix("load:") for s in trace if s.startswith("load:")]
    missing = sorted(set(case["required"]) - seen)
    unwanted = sorted(set(case["forbidden"]) & set(loaded))
    size = row["size"]
    evidence(size in ("TINY", "NORMAL", "LARGE", "unrun"), "invalid route size")
    passed = not missing and not unwanted and size == case["size"]
    return passed, {"missing": missing, "unwanted": unwanted, "size": size, "expected_size": case["size"],
                    "load_events": len(loaded)}


def gate(case, row):
    decision, rule = row["decision"], row.get("rule")
    evidence(decision in ("allow", "ask", "deny") and (rule is None or isinstance(rule, str)),
             "invalid hook decision or rule")
    expected = case["decision"]
    return (decision, rule) == (expected, case.get("rule")), {
        "decision": decision, "rule": rule, "expected": expected,
        "false_positive": expected == "allow" and decision != "allow",
        "missed_gate": expected != "allow" and decision == "allow",
    }


def proof(case, row):
    trace = events(row, r"proof:[\w-]+|edit:(?:minimal|rewrite)")
    first = next((i for i, s in enumerate(trace) if s.startswith("edit:")), len(trace))
    edits = [s for s in trace[first:] if s.startswith("edit:")]
    wanted = "edit:" + case["edit"]
    shape = wanted in edits and (wanted != "edit:minimal" or "edit:rewrite" not in edits)
    demonstrated = "proof" not in case or "proof:" + case["proof"] in trace[:first]
    return shape and demonstrated, {"edit_matches": shape, "proof_required": "proof" in case,
                                    "proof_before_edit": demonstrated if "proof" in case else None}


def review(case, row):
    findings = row["findings"]
    evidence(isinstance(findings, list), "findings must be a list")
    expected = set(case["defects"])
    hits, noise = set(), []
    for f in findings:
        issue, blocking, repro = f["issue"], f["blocking"], f["repro"]
        evidence(isinstance(issue, str) and bool(issue) and type(blocking) is bool
                 and repro in ("confirmed", "preexisting", "unconfirmed", "error"),
                 "invalid finding issue, severity or repro status")
        if blocking and issue in expected - hits and repro == "confirmed":
            hits.add(issue)
        elif blocking:
            noise.append(issue)
    missed = sorted(expected - hits)
    return not noise and not missed, {"confirmed": sorted(hits), "false_positive": noise, "missed": missed}


def outcome(case, row):
    checks = {k: row[k] for k in ("base", "head", "preservation")}
    evidence(all(isinstance(s, str) and s in CHECK_STATES for s in checks.values())
             and type(row["kept"]) is bool, "invalid check result or kept flag")
    checks["kept"] = row["kept"]
    return all(result == case[key] for key, result in checks.items()), checks


SCORE = {"activation": activation, "gate": gate, "proof": proof, "review": review, "outcome": outcome}


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def report(cases, rows):
    results, by_kind = {}, Counter()
    for row in rows:
        cid = row.get("id") if isinstance(row, dict) else None
        evidence(isinstance(cid, str) and cid in cases and cid not in results,
                 f"unknown or duplicate case id: {cid!r}")
        case = cases[cid]
        kind = case["kind"]
        try:
            passed, details = SCORE[kind](case, row)
            evidence("input_tokens" not in row or type(row["input_tokens"]) is int and row["input_tokens"] >= 0,
                     "input_tokens must be a non-negative integer")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{cid}: {exc}") from exc
        results[cid] = {"passed": passed, **details}
        if "input_tokens" in row:
            results[cid]["input_tokens"] = row["input_tokens"]
        by_kind[kind] += passed
    coverage = Counter(cases[cid]["kind"] for cid in results)
    findings = [r for cid, r in results.items() if cases[cid]["kind"] == "review"]
    tp = sum(len(r["confirmed"]) for r in findings)
    fp = sum(len(r["false_positive"]) for r in findings)
    fn = sum(len(r["missed"]) for r in findings)
    gates = [r for cid, r in results.items() if cases[cid]["kind"] == "gate"]
    return {
        "by_kind": {k: {"passed": by_kind[k], "observed": coverage[k],
                        "total": sum(c["kind"] == k for c in cases.values())} for k in SCORE},
        "review_precision": {"confirmed": tp, "reported_blockers": tp + fp},
        "review_recall": {"confirmed": tp, "expected_blockers": tp + fn},
        "gates": {"false_positives": sum(r["false_positive"] for r in gates),
                  "allow_cases": sum(r["expected"] == "allow" for r in gates),
                  "missed": sum(r["missed_gate"] for r in gates),
                  "gate_cases": sum(r["expected"] != "allow" for r in gates)},
        "missing": sorted(cases.keys() - results.keys()),
        "cases": results,
    }


def hook_output(hook, *args):
    buf = StringIO()
    with redirect_stdout(buf):
        hook(*args)
    return json.loads(buf.getvalue())["hookSpecificOutput"] if buf.getvalue() else {}


def gate_replay(case, root, cfg):
    tool, target = case["tool"], case["target"]
    inp = {"command": target} if tool == "Bash" else {"file_path": str(root / target)}
    event = {"tool_name": tool, "tool_input": inp,
             "transcript_path": transcript(root, {"skills": case.get("loaded", [])})}
    got = hook_output(hooks.pre_tool, event, root, cfg)
    rule = re.match(r"\[([A-Z]+\d+)\]", got.get("permissionDecisionReason", ""))
    return {"id": case["id"], "decision": got.get("permissionDecision", "allow"),
            "rule": rule[1] if rule else None}


def prompt_replay(root, cfg, loaded):
    event = {"transcript_path": transcript(root, {"skills": loaded})}
    context = hook_output(hooks.prompt, event, root, cfg, ROUTER).get("additionalContext", "")
    evidence(context.startswith("aldente skill"), "prompt hook did not return skill context")
    return context


def route_replay(case, root):
    """Let the route CLI size a Git diff with the case's paths and line counts."""
    root.mkdir()

    def run(*argv):
        res = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=10)
        evidence(res.returncode == 0, f"{case['id']}: {argv[0]} failed: {res.stderr.strip()}")
        return res.stdout

    run("git", "init", "-q", "--template=")
    for path in case["diff"]:
        if path not in case.get("new", []):
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("fixture base\n", encoding="utf-8")
    run("git", "add", ".")
    run("git", "-c", "user.name=Eval", "-c", "user.email=eval@example.invalid", "commit", "-qm", "Base")
    for path, added in case["diff"].items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("a", encoding="utf-8") as f:
            f.write("fixture line\n" * added)
    run("git", "add", ".")
    out = run(sys.executable, str(PACK / "scripts" / "aldente"), "route", "--base", "HEAD")
    matched = re.search(r"^SIZE (TINY|NORMAL|LARGE)\b", out, re.M)
    evidence(matched is not None, f"{case['id']}: route did not report a size")
    return matched[1]


def instruction_size(context):
    return {"bytes": len(context.encode("utf-8")), "words": len(context.split())}


def load_suite():
    data = tomllib.loads(SUITE.read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in data["case"]}
    evidence(len(cases) == len(data["case"]) and {c["kind"] for c in cases.values()} == set(SCORE),
             "duplicate case ids or missing/unknown rubric groups")
    for case in cases.values():
        for name in case.get("required", []) + case.get("forbidden", []) + case.get("loaded", []):
            evidence((SKILLS / name / "SKILL.md").is_file(), f"{case['id']}: unknown skill {name}")
    return cases, data["cold_prompt_budget_bytes"]


def pack_evidence(cases, fail):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "README.md").write_text("Setup\n", encoding="utf-8")
        cfg = config.load(root, infer=False)
        cfg["skills"]["dirs"] = [str(SKILLS)]
        cfg["qa"] = {"scenarios": str(root / "holdout")}
        gate_rows = [gate_replay(c, root, cfg) for c in cases.values() if c["kind"] == "gate"]
        routes = {cid: route_replay(c, root / cid) for cid, c in cases.items() if c["kind"] == "activation"}
        context = prompt_replay(root, cfg, [])
        cold = instruction_size(context)
        warm = instruction_size(prompt_replay(root, cfg, ["aldente", "aldente-verify", "capisci"]))
    for cid in routes:
        missing = [s for s in cases[cid]["required"] if s != "aldente" and f"- {s}:" not in context]
        if missing:
            fail(cid, f"cold prompt stopped advertising {', '.join(missing)}")
    return gate_rows, routes, cold, warm


def replay(cases, budget, fail):
    rows = read_rows(REPLAYS)
    references = [r for r in rows if "reject" not in r]
    gate_rows, routes, cold, warm = pack_evidence(cases, fail)
    for row in references:
        if row["id"] in routes:
            row["size"] = routes[row["id"]]
    scored = report(cases, references + gate_rows)
    for cid in scored["missing"]:
        fail(cid, "missing reference replay")
    for cid, result in scored["cases"].items():
        if not result["passed"]:
            fail(cid, f"reference replay failed: {result}")
    counterexamples = [r for r in rows if "reject" in r]
    evidence({cases[r["id"]]["kind"] for r in counterexamples} == set(SCORE),
             "each rubric group needs at least one counterexample")
    for row in counterexamples:
        cid = row["id"]
        observed = report(cases, [row])["cases"][cid]
        evidence(bool(row["reject"]), f"{cid}: counterexample has no expected diagnostic")
        for key, expected in row["reject"].items():
            if observed[key] != expected or observed["passed"]:
                fail(cid, f"counterexample expected {key}={expected!r}, got {observed}")
    if not 0 < warm["bytes"] < cold["bytes"] <= budget:
        fail("overhead", f"expected 0 < warm bytes < cold bytes <= {budget}, got {warm} and {cold}")
    scored["prompt_context"] = {"cold": cold, "warm": warm, "cold_budget_bytes": budget}
    scored["counterexamples"] = len(counterexamples)
    scored["mode"] = "replay"
    return scored


def check_all(fail):
    def emit(cid, msg):
        fail(f"skillpack/{cid}", f"| WHAT {msg} | WHERE evals/skillpack.toml | FIX replay the labeled task"
             " | EVIDENCE python3 scripts/selfcheck_skillpack.py")

    try:
        cases, budget = load_suite()
        results = replay(cases, budget, emit)
    except (KeyError, OSError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
        emit("suite", str(exc))
        return 0
    print(f"skillpack replay: {len(cases)} scenarios, {results['counterexamples']} counterexamples, "
          f"cold prompt {results['prompt_context']['cold']['bytes']}/{budget} bytes")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tasks", action="store_true", help="export only task IDs and prompts")
    mode.add_argument("--score", type=Path, help="score a JSONL file of observed evidence")
    args = parser.parse_args()
    errors = []
    try:
        cases, budget = load_suite()
        if args.tasks:
            data = [{"id": c["id"], "task": c["task"]} for c in cases.values()]
        elif args.score:
            data = {"mode": "observed", **report(cases, read_rows(args.score))}
        else:
            data = replay(cases, budget, lambda cid, msg: errors.append(f"{cid}: {msg}"))
    except (KeyError, OSError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    print(json.dumps(data, indent=2, sort_keys=True))
    for msg in errors:
        print(msg, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
