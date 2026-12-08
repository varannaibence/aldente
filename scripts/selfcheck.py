"""Lint the aldente pack and run its fixtures. Usage: python3 scripts/selfcheck.py [--installed DIR ...] [--require-ui] [--regen-ui]"""
import fnmatch
import json
import os
import re
import sys
import tempfile
import tomllib
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
checks, config, gitdiff, hooks, slop, seed, quality = (__import__(m) for m in ("checks", "config", "gitdiff", "hooks", "slop", "seed", "quality"))
import selfcheck_cases as cases
import selfcheck_ui
import selfcheck_skillpack

ALLOWED_FILES = [
    "README.md", "LICENSE", "aldente.toml", "install.sh", ".gitignore", ".github/workflows/selfcheck.yml",
    "skills/*/SKILL.md", "skills/aldente-verify/reference.md", "skills/aldente-ui-tester/fixture.ts",
    "scripts/selfcheck.py", "scripts/selfcheck_cases.py", "scripts/selfcheck_tools.py", "scripts/selfcheck_security.py", "scripts/selfcheck_toolchain.py", "scripts/selfcheck_agents.py", "scripts/selfcheck_sessions.py", "scripts/selfcheck_factory.py", "scripts/aldente/*.py", "scripts/aldente/ui_collect.mjs", "scripts/aldente/ui_monkey.mjs", "evals/*.toml", "evals/*.py", "data/*.json",
    "scripts/selfcheck_skillpack.py", "scripts/selfcheck_ui.py", "scripts/aldente/ui_text_pixels.mjs", "evals/skillpack-replay.jsonl", "evals/ui/*.html", "evals/ui/*.snap.json", ".aldente/lessons.jsonl",
]
# Goal -> rule IDs that carry it. 8 (self-check) is this script; 12 (any project) is config.py inference.
REQUIREMENTS = {
    "autonomy": ["A1", "A3", "A6", "N1"], "no overengineering": ["S2", "S4", "G13"], "no sacred code": ["P1", "P2", "P4", "G11"],
    "no comment bloat": ["C1", "C2", "G9"], "human explanations": ["H1", "H4", "H5"], "no doc sprawl": ["D1", "G8"],
    "extensible design": ["M2", "M5", "M12"], "honest CI": ["V1", "V5", "V6", "CD1", "CD6", "G3", "G5"], "domain expert": ["E1", "E4", "E6"],
    "low-effort UX": ["U1", "U2", "U3"], "factory stages": ["R1", "W1", "W4"], "UI as a human": ["I1", "I5", "I10"],
    "tests, formal, runtime, CI authoring": ["V1", "V5", "CD1", "CD5"], "skills actually used": ["N7"], "mistakes become checks": ["P9"],
    "UI and UX measured on the rendered page": ["Y2", "Y10", "Y12"],
}
HEDGES = re.compile(r"\b(consider|try to|where appropriate|as needed|if possible|generally|ideally|make sure to|it is important|best practices|various|etc\.)", re.I)
DESC_BANNED = re.compile(r"\b(this skill|helps|various|etc\.|best practices|I |my )", re.I)
STOP = set("a an and the or of to in on for with when use is are be by as it its any that this from at into each your you not".split())
PREFIX2 = "LP|DB|EV|SC|PF|OB|RL|OW|TM|CD"   # two-letter rule prefixes
RULE_ID = re.compile(rf"^\s*(?:-|\d+\.)\s+(?:\*\*)?((?:{PREFIX2}|[A-Z])\d{{1,2}})\b")
CITED = re.compile(rf"(?<![\w-])((?:{PREFIX2}|[A-Z])\d{{1,2}})(?![\w.])")
LEAF_SECTIONS = ["## Rules", "## Don't", "## Example", "## Done when"]
SKILL_COUNT = re.compile(r"(?i)\b(?:\d+|sixteen|seventeen|eighteen|nineteen|twenty(?:[-\s][a-z]+)?|thirty(?:[-\s][a-z]+)?)\s+skills say what to do")
LEAVES = {"aldente-cicd", "aldente-design", "aldente-product", "aldente-verify", "aldente-ui-tester", "nonna", "capisci", "aldente-map", "piano", "aldente-creative", "aldente-unslop-ui", "aldente-unslop-text", "aldente-arena", "aldente-nitpick", "aldente-afk", "aldente-maintain",
          "aldente-loop", "aldente-debug", "aldente-evals", "aldente-security", "aldente-perf", "aldente-onboard", "aldente-release", "aldente-own", "aldente-team"}
USER_ONLY = {"piano"}
COMMIT_CHECKS = {"G17"}
ROUTER_SECTIONS = ["## Non-negotiables", "## Startup", "## Size routing", "## Stages", "## Playbooks", "## Rule precedence", "## Done"]

errors, warnings = [], []
fail = lambda code, msg: errors.append(f"FAIL {code} {msg}")
warn = lambda code, msg: warnings.append(f"WARN {code} {msg}")


def pack_files():
    """What the pack ships: git's tracked and not-ignored files, or a plain walk of an installed copy."""
    import subprocess
    r = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=PACK, capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        return [f for f in r.stdout.splitlines() if (PACK / f).is_file()]
    skip = (".git/", "evals/out/", "node_modules/")
    return [p.relative_to(PACK).as_posix() for p in PACK.rglob("*") if p.is_file() and not p.relative_to(PACK).as_posix().startswith(skip) and "__pycache__" not in p.parts]


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None, text
    meta = dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)
    return meta, text[m.end():]


def strip_code(text):
    return re.sub(r"```.*?```", "", text, flags=re.S)


def tokens(desc):
    return {w for w in re.findall(r"[a-z]+", desc.lower()) if w not in STOP and len(w) > 2}


def read_skills():
    """Every skill's description, body and line count, after the frontmatter checks (L1, L2)."""
    skills = {}
    for d in sorted((PACK / "skills").iterdir()):
        f = d / "SKILL.md"
        if not f.exists():
            fail("L1", f"{d.name} has no SKILL.md")
            continue
        meta, body = frontmatter(f.read_text())
        allowed_keys = {"name", "description"} | ({"disable-model-invocation"} if d.name in USER_ONLY else set())
        if meta is None or not {"name", "description"} <= set(meta) <= allowed_keys:
            fail("L1", f"{d.name}: frontmatter must hold name and description (and disable-model-invocation only for user-invoked skills)")
            continue
        if meta["name"] != d.name or d.name not in LEAVES | {"aldente"}:
            fail("L1", f"{d.name}: name '{meta['name']}' must equal the dir and be listed in selfcheck LEAVES")
        lint_description(d.name, meta["description"])
        skills[d.name] = (meta["description"], body, f.read_text().count("\n"))
    return skills


def lint_description(name, desc):
    if not 80 <= len(desc) <= 400:
        fail("L2", f"{name}: description is {len(desc)} chars (80-400)")
    if "Use when" not in desc:
        fail("L2", f"{name}: description needs a 'Use when' clause")
    if DESC_BANNED.search(desc):
        fail("L2", f"{name}: description uses '{DESC_BANNED.search(desc).group(0)}'")


def lint_shape(name, body, n):
    """Size, line length and section order of one skill (L3, L5)."""
    limit = 170 if name == "aldente" else 90
    if n > limit:
        fail("L3", f"{name}: {n} lines (limit {limit}). Move or delete a rule before adding one.")
    long = [i for i, l in enumerate(body.splitlines(), 1) if len(l) > 400]
    if long:
        fail("L3", f"{name}: line {long[0]} is over 400 chars")
    sections = ROUTER_SECTIONS if name == "aldente" else LEAF_SECTIONS
    pos = [body.find(s + "\n") for s in sections]
    if -1 in pos or pos != sorted(pos):
        fail("L5", f"{name}: sections must be {sections} in order")
    for ref in re.findall(r"`(reference\.md|fixture\.ts)`", body):
        if not (PACK / "skills" / name / ref).exists():
            fail("L6", f"{name} refers to {ref}, which does not exist next to it")


def lint_rule_ids(name, body, defined):
    """Each rule id defined once, stated without a hedge, 12 or fewer per leaf (L3, L4, L8)."""
    rules_part = body if name == "aldente" else body.split("## Don't")[0]
    count = 0
    for line in strip_code(rules_part).splitlines():
        m = RULE_ID.match(line)
        if not m:
            continue
        count += 1
        rid = m.group(1)
        if rid in defined:
            fail("L4", f"rule {rid} defined in {defined[rid]} and {name}")
        defined[rid] = name
        if HEDGES.search(line):
            fail("L8", f"{name} {rid}: hedge '{HEDGES.search(line).group(0)}'. State the rule.")
    if name != "aldente" and count > 12:
        fail("L3", f"{name}: more than 12 rules")


def lint_citations(skills, defined, cited):
    """Every cited rule exists, and LEAVES matches the skill folders (L4, L6)."""
    for leaf in LEAVES - set(skills):
        fail("L6", f"skill {leaf} is listed in LEAVES but has no SKILL.md")
    for cid in checks.CHECKS:
        defined.setdefault(cid, "checks.py")
    for rid in {r for v in checks.CHECKS.values() for r in v[0].split()}:
        if rid not in defined:
            fail("L4", f"checks.py cites {rid}, which no skill defines")
    for where, c in cited:
        if c not in defined:
            fail("L4", f"{where} cites {c}, which is not defined")
    for req, ids in REQUIREMENTS.items():
        for rid in ids:
            if rid not in defined:
                fail("L12", f"requirement {req} maps to {rid}, which does not exist")


def lint_routing(skills):
    """The router's load table lists each leaf once, and no two descriptions compete for one moment (L6, L7)."""
    router = skills.get("aldente", ("", "", 0))[1]
    table = re.findall(r"\|\s*([a-z][a-z-]*)\s*\|\s*$", router, re.M)
    for leaf in skills:
        if leaf != "aldente" and leaf not in USER_ONLY and table.count(leaf) != 1:
            fail("L6", f"load table lists {leaf} {table.count(leaf)} times (needs exactly 1)")
    names = list(skills)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ta, tb = tokens(skills[a][0]), tokens(skills[b][0])
            j = len(ta & tb) / len(ta | tb)
            if j > 0.35:
                fail("L7", f"{a} vs {b}: descriptions overlap {j:.2f} (max 0.35). Give each skill its own moment.")


def shadows_stdlib(rel):
    """A script under scripts/ named like a stdlib module would replace it for every import (lesson L1)."""
    return rel.startswith("scripts/") and rel.endswith(".py") and Path(rel).stem in sys.stdlib_module_names


def lint_files():
    """What the pack ships: allowlisted, small, and never named like a stdlib module (L10, L13)."""
    for rel in pack_files():
        p = PACK / rel
        if not any(fnmatch.fnmatch(rel, g) for g in ALLOWED_FILES):
            fail("L10", f"{rel} is not in the pack's file allowlist")
        if p.suffix == ".py" and p.read_text().count("\n") > 400:
            fail("L10", f"{rel} is over 400 lines; split it")
        if shadows_stdlib(rel):
            fail("L13", f"{rel} has the name of a stdlib module; scripts/aldente is on sys.path, so it would replace that module for every import (lesson L1)")


def skill_count_problems(readme, names):
    """The README once said 16 skills while skills/ had 25 (9e6bc18). The folders are the count."""
    out = []
    if m := SKILL_COUNT.search(readme):
        out.append(f"README says '{m.group(0)}' but skills/ has {len(names)}. Delete the number; the folders are the count.")
    rows = re.findall(r"^\| `([a-z][a-z0-9-]*)` \|", readme, re.M)
    if sorted(rows) != sorted(names) or len(rows) != len(set(rows)):
        out.append(f"README skill table {rows} does not list skills/ {sorted(names)} once each.")
    return out


def lint():
    skills = read_skills()
    defined, cited = {}, []
    for name, (_, body, n) in skills.items():
        lint_shape(name, body, n)
        lint_rule_ids(name, body, defined)
        cited += [(name, c) for c in CITED.findall(strip_code(body))]
    lint_citations(skills, defined, cited)
    lint_routing(skills)
    lint_files()
    names = sorted(p.parent.name for p in (PACK / "skills").glob("*/SKILL.md"))
    for problem in skill_count_problems((PACK / "README.md").read_text(), names):
        fail("L14", problem)
    return skills


def run_guard_cases():
    cases = tomllib.loads((PACK / "evals" / "guard.toml").read_text())["case"]
    seen_fire, seen_quiet = set(), set()
    for c in cases:
        cfg = json.loads(json.dumps(config.DEFAULTS))
        cfg["allow"] = c.get("allow", {})
        if "generate" in c:
            g = c["generate"]
            text = f"diff --git a/{g['path']} b/{g['path']}\nnew file mode 100644\n@@ -0,0 +1,{g['lines']} @@\n" + "".join(f"+v{i} = {i}\n" for i in range(g["lines"]))
        elif "generate_removed" in c:
            g = c["generate_removed"]
            text = f"diff --git a/{g['path']} b/{g['path']}\n@@ -1,{g['lines']} +0,0 @@\n" + "".join(f"-old{i} = {i}\n" for i in range(g["lines"]))
        else:
            text = c["diff"]
        findings = checks.scan(gitdiff.drop_moved(gitdiff.parse(text)), cfg, c.get("proof", ""))
        got = {s: sorted({f.id for f in findings if f.sev == s}) for s in ("block", "warn", "allowed")}
        want = {"block": sorted(set(c.get("block", []))), "warn": sorted(set(c.get("warn", []))), "allowed": sorted(set(c.get("allowed", [])))}
        if got != want:
            fail("E1", f"guard case '{c['name']}': want {want}, got {got}\n    " + "\n    ".join(checks.render(f) for f in findings))
        fired = c["check"] in want["block"] + want["warn"] + want["allowed"]
        (seen_fire if fired else seen_quiet).add(c["check"])
    for cid in checks.CHECKS:
        if cid in COMMIT_CHECKS:
            continue
        if cid not in seen_fire:
            fail("L11", f"{cid} has no case where it fires (able-to-fail)")
        if cid not in seen_quiet and cid not in ("ALLOW",):
            fail("L11", f"{cid} has no case where it stays quiet (false-positive guard)")
    return len(cases)


def run_slop_cases():
    n = 0
    for kind in ("text",):
        f = PACK / "evals" / f"slop-{kind}.toml"
        patterns = slop.load(kind)
        ids = {p["id"] for p in patterns}
        if not f.exists():
            fail("L11", f"evals/slop-{kind}.toml is missing")
            continue
        fired, quiet = set(), 0
        for c in tomllib.loads(f.read_text()).get("case", []):
            findings = slop.scan(kind, c["path"], list(enumerate(c["content"].split("\n"), 1)), patterns)
            got = sorted({x[0] for x in findings})
            blocked = sorted({x[0] for x in findings if x[5]})
            want = sorted(set(c.get("expect", [])))
            if got != want:
                fail("E3", f"slop-{kind} case '{c['name']}': want {want}, got {got}")
            if blocked != sorted(c.get("block", [])):
                fail("E3", f"slop-{kind} case '{c['name']}': unexpected blockers {blocked}")
            fired |= set(want)
            quiet += not want
            n += 1
        for pid in sorted(ids - fired):
            fail("L11", f"slop pattern {pid} has no case where it fires")
        if quiet < 5:
            fail("L11", f"slop-{kind} needs at least 5 quiet cases of honest content, has {quiet}")
    return n


def check_commit_sizes():
    import subprocess
    r = Path(tempfile.mkdtemp())
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=r, capture_output=True, check=True)
    g("init", "-q", "-b", "main")
    (r / "a.py").write_text("x = 0\n")
    g("add", "-A"); g("commit", "-qm", "base")
    (r / "a.py").write_text("".join(f"v{i} = {i}\n" for i in range(250)))
    g("commit", "-qam", "big change")
    (r / "a.py").write_text("x = 1\n")
    g("commit", "-qam", "small change")
    snap = r / "src" / "__snapshots__"
    snap.mkdir(parents=True)
    (snap / "a.snap").write_text("".join(f"v{i}\n" for i in range(300)))
    g("add", "-A"); g("commit", "-qm", "update snapshots")
    g("checkout", "-qb", "side")
    (r / "b.py").write_text("".join(f"w{i} = {i}\n" for i in range(260)))
    g("add", "-A"); g("commit", "-qm", "side change")
    g("checkout", "-q", "main"); g("merge", "-q", "--no-ff", "-m", "Merge side", "side")
    import patterns as P
    got = [f.what for f in checks.commit_sizes(r, gitdiff.git(r, "rev-list", "--max-parents=0", "HEAD").strip())]
    paths = ("src/__snapshots__/a.snap", "e2e/a-snapshots/b.png", "src/snapshots/a.snap", "src/a.py", "src/snapshots/loader.py", "src/__snapshots__/evil.ts", "lib/mysnapshots/x.snap")
    snaps_counted = [P.omitted_from_size(p) for p in paths] != [True, True, True, False, False, False, False]
    if len(got) != 3 or "251 lines" not in got[0] or any("snapshot" in w or "Merge" in w for w in got) or snaps_counted:
        fail("E5", f"G17 commit-size check: want both 251-line commits and the 260-line side commit flagged, snapshot baselines and the merge commit not, got {got}")


def check_quality():
    cases = tomllib.loads((PACK / "evals" / "quality.toml").read_text())
    for c in cases["metric"]:
        got = {f.name: [f.lines, f.nesting, f.params, f.branches] for f in quality.functions(c["path"], c["code"])}
        if got != c["expect"]:
            fail("E7", f"quality metrics '{c['name']}': want {c['expect']}, got {got}")
    for key in ("ratchet", "overload"):
        ratchet_case(key, cases[key])
    import selfcheck_agents
    selfcheck_agents.check_generated_header(fail)


def ratchet_case(key, case):
    import subprocess
    r = Path(tempfile.mkdtemp())
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=r, capture_output=True, text=True)
    g("init", "-q", "-b", "main")
    for name, text in case["base"].items():
        (r / name).write_text(text)
    g("add", "-A")
    g("commit", "-qm", "base")
    for name, text in case["head"].items():
        (r / name).write_text(text)
    findings, _ = quality.check(r, json.loads(json.dumps(config.DEFAULTS)), "main")
    got = sorted(f.split(" | ")[0].split(" ", 1)[1] + " " + f.split("WHAT ")[1].split("(")[0] for f in findings)
    if got != sorted(case["expect"]):
        fail("E7", f"quality {key}: want {sorted(case['expect'])}, got {got}")


def check_seed():
    old = seed.SEEDS
    seed.SEEDS = Path(tempfile.mkdtemp()) / "seeds.jsonl"
    try:
        for kind, axes in json.loads(seed.DATA.read_text())["axes"].items():
            rolls = [seed.roll(kind) for _ in range(12)]
            for axis, options in axes.items():
                w = len(options) // 2
                vals = [r[axis] for r in rolls]
                if any(vals[i] in vals[max(0, i - w):i] for i in range(len(vals))):
                    fail("E4", f"seed {kind}.{axis} repeated a value inside its {w}-roll window")
                if len(options) < 8:
                    fail("L11", f"seed axis {kind}.{axis} has {len(options)} values (need 8+)")
    finally:
        seed.SEEDS = old


def installed(dirs, skills):
    for d in dirs:
        for f in Path(d).expanduser().glob("*/SKILL.md"):
            meta, _ = frontmatter(f.read_text())
            if not meta or meta.get("name", "") in LEAVES | {"aldente"} or "description" not in meta:
                continue
            if "disable-model-invocation: true" in f.read_text()[:600]:
                continue
            for name, (desc, _, _) in skills.items():
                ta, tb = tokens(desc), tokens(meta["description"])
                j = len(ta & tb) / max(1, len(ta | tb))
                if j > 0.25:
                    warn("L7", f"{name} competes with installed skill {meta['name']} ({f.parent}): overlap {j:.2f}")


def main():
    skills = lint()
    g = run_guard_cases()
    h = cases.run_hook_cases(fail)
    selfcheck_skillpack.check_all(fail)
    sl = run_slop_cases()
    rl = cases.check_rules(fail)
    cd = cases.check_cicd(fail)
    cases.check_lessons(fail)
    cases.check_git_paths(fail)
    selfcheck_ui.check_monkey(fail, warn, require="--require-ui" in sys.argv or os.environ.get("ALDENTE_REQUIRE_UI") == "1")
    ui = selfcheck_ui.check_ui(fail, warn, require="--require-ui" in sys.argv or os.environ.get("ALDENTE_REQUIRE_UI") == "1", regen="--regen-ui" in sys.argv)
    check_seed()
    check_commit_sizes()
    import selfcheck_agents
    for check in (selfcheck_agents.check_agent_commands, selfcheck_agents.check_runner_selection, selfcheck_agents.check_runner_output,
                  selfcheck_agents.check_agent_interrupt, selfcheck_agents.check_probe_retry,
                  selfcheck_agents.check_goals):
        check(fail)
    cases.check_afk_loop(fail)
    cases.check_feature_loop(fail)
    import selfcheck_tools
    selfcheck_tools.check_all(fail)
    import selfcheck_sessions
    selfcheck_sessions.check_all(fail)
    import selfcheck_factory
    selfcheck_factory.check_all(fail, require_ui="--require-ui" in sys.argv or os.environ.get("ALDENTE_REQUIRE_UI") == "1")
    check_quality()
    if "--installed" in sys.argv:
        installed(sys.argv[sys.argv.index("--installed") + 1:] or ["~/.claude/skills", "~/.agents/skills", "~/.codex/skills"], skills)
    for line in errors + warnings:
        print(line)
    print(f"{'FAIL' if errors else 'PASS'} selfcheck: {len(skills)} skills, {g} guard cases, {h} hook cases, {sl} slop cases, {rl} rule cases, {cd} cicd cases, {ui} ui pages, {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
