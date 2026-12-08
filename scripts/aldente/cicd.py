"""`aldente cicd`: audit GitHub Actions workflows for slop and holes, or print a lean one for this repo (aldente-cicd).
Line-based on purpose: stdlib has no YAML parser, and every check here needs only indentation and keys."""
import json
import re
import subprocess
from dataclasses import dataclass, field
from math import prod
from pathlib import Path

import patterns as P

PACK = Path(__file__).resolve().parents[2]
KEY = re.compile(r"^(\s*)(?:- )?([\w.-]+):\s*(.*?)\s*$")
USES = re.compile(r"^\s*(?:- )?uses:\s*['\"]?([^\s'\"#]+)")
RUN = re.compile(r"^(\s*)(?:- )?run:\s*(.*?)\s*$")
SHA = re.compile(r"@[0-9a-f]{40}$")
SCRIPT = re.compile(r"\b(npm|pnpm) run ([\w:.-]+)|\byarn ([\w:.-]+)|\bmake ([\w.-]+)")
YARN_BUILTIN = {"install", "add", "remove", "upgrade", "dlx", "exec", "run", "config", "cache", "workspace", "workspaces", "why", "info", "init", "set", "node", "npm", "pack", "publish", "version"}
EVENT_IN_RUN = re.compile(r"\$\{\{\s*github\.(event\.(issue|pull_request|comment|review|head_commit|discussion)\.|head_ref)")
MATRIX_MAX, PR_JOBS_MAX = 6, 8
PR_TRIGGER = r"(^|[\s\[,])pull_request(?=\s*[:,\]]|\s*$)"


@dataclass
class Job:
    name: str
    line: int
    text: list = field(default_factory=list)  # (line number, raw line)
    runs: list = field(default_factory=list)  # (line number, command text)


@dataclass
class Workflow:
    path: str
    lines: list
    jobs: list = field(default_factory=list)

    def has(self, pattern):
        return next((n for n, l in enumerate(self.lines, 1) if re.search(pattern, l)), 0)


def indent(line):
    return len(line) - len(line.lstrip())


def run_blocks(job_lines):
    """Each run: step's command, a block scalar (run: |) joined into one text."""
    out, i = [], 0
    while i < len(job_lines):
        n, line = job_lines[i]
        i += 1
        m = RUN.match(line)
        if not m:
            continue
        if m.group(2) not in ("|", ">", "|-", ">-"):
            out.append((n, m.group(2)))
            continue
        body, key_col = [], line.index("run:")
        while i < len(job_lines) and (not job_lines[i][1].strip() or indent(job_lines[i][1]) > key_col):
            body.append(job_lines[i][1].strip())
            i += 1
        out.append((n, "\n".join(b for b in body if b)))
    return out


def parse(path):
    lines = path.read_text(errors="replace").splitlines()
    wf, job, in_jobs, step = Workflow(str(path), lines), None, False, 0
    for n, line in enumerate(lines, 1):
        if line.strip() and indent(line) == 0:
            in_jobs, job, step = line.startswith("jobs:"), None, 0
            continue
        m = KEY.match(line)
        step = step or (in_jobs and m and indent(line))
        if in_jobs and m and indent(line) == step and not line.lstrip().startswith("-"):
            job = Job(m.group(2), n)
            wf.jobs.append(job)
        elif job:
            job.text.append((n, line))
    for j in wf.jobs:
        j.runs = run_blocks(j.text)
    return wf


def block(job, name):
    """The lines nested under a job's first `name:` key, and that key's indent."""
    for i, (_, line) in enumerate(job.text):
        m = KEY.match(line)
        if m and m.group(2) == name:
            rest = [l for _, l in job.text[i + 1:]]
            end = next((k for k, l in enumerate(rest) if l.strip() and indent(l) <= indent(line)), len(rest))
            return indent(line), rest[:end]
    return 0, []


def matrix_size(job):
    """Values per matrix key multiplied; include/exclude rows are ignored."""
    _, lines = block(job, "matrix")
    child = next((indent(l) for l in lines if l.strip()), 0)
    counts, key = {}, None
    for line in lines:
        m = KEY.match(line)
        if m and indent(line) == child and not line.lstrip().startswith("-"):
            key, inline = m.group(2), m.group(3)
            counts[key] = len([v for v in inline.strip("[]").split(",") if v.strip()]) if inline.startswith("[") else 0
        elif key and line.lstrip().startswith("- "):
            counts[key] += 1
    sizes = [c for k, c in counts.items() if k not in ("include", "exclude") and c]
    return prod(sizes) if sizes else 1


def gate(sev):
    def finding(check, wf, line, what, fix):
        return f"GATE cicd/{check} {sev} | WHAT {what} | WHERE {wf.path}:{line} | FIX {fix} | NOT adding a step that hides the problem"
    return finding


fail, warn = gate("FAIL"), gate("WARN")


def c_permissions(wf, _):
    bad = wf.has(r"permissions:\s*write-all")
    if bad:
        return [fail("permissions", wf, bad, "permissions: write-all", "permissions: {} at the top, per-job grants such as { contents: read }")]
    if not wf.has(r"^permissions:"):
        return [fail("permissions", wf, 1, "no top-level permissions: the default token may write to the repo", "add permissions: {} and grant each job only what it uses")]
    return []


def c_pinned(wf, _):
    return [fail("pinned", wf, n, f"uses: {m.group(1)} is a moving tag", "pinact run, which pins every uses: to a full commit SHA")
            for n, l in enumerate(wf.lines, 1) if (m := USES.match(l)) and not m.group(1).startswith(("./", "docker://")) and not SHA.search(m.group(1))]


def c_timeout(wf, _):
    return [warn("timeout", wf, j.line, f"job {j.name} has no timeout-minutes (the default is 6 hours)", "timeout-minutes: about twice its usual run")
            for j in wf.jobs if not any("timeout-minutes:" in l for _, l in j.text)]


def c_concurrency(wf, _):
    if wf.has(PR_TRIGGER) and not wf.has(r"^concurrency:"):
        return [warn("concurrency", wf, 1, "every push to a PR starts another full run while the old one keeps going",
                        "concurrency: { group: <workflow>-${{ github.ref }}, cancel-in-progress: true } on PR workflows, never on deploys")]
    return []


def c_escapes(wf, _):
    return [fail("escape", wf, n, f"{m.group(0).strip()[:60]} lets a failing step pass", "remove it and fix what fails; an upload after a failure uses if: ${{ !cancelled() }}")
            for n, l in enumerate(wf.lines, 1) for rx in (P.LOOSEN, P.OR_TRUE) if (m := rx.search(l))]


def c_injection(wf, _):
    out = [fail("injection", wf, n, "event text is pasted into a shell command", "pass it through env: and quote the variable")
           for j in wf.jobs for n, cmd in j.runs if EVENT_IN_RUN.search(cmd)]
    if wf.has(r"pull_request_target") and wf.has(r"github\.event\.pull_request\.head\.(sha|ref)"):
        out.append(fail("injection", wf, wf.has(r"github\.event\.pull_request\.head"), "pull_request_target checks out the PR's code with a write token",
                           "use pull_request for PR code; keep pull_request_target for labels and comments only"))
    return out


def prints_only(cmd):
    """Every line is a bare echo; one that writes to a file or a pipe ($GITHUB_OUTPUT, tee) does work."""
    return bool(cmd) and all((c == "echo" or c.startswith(("echo ", "echo\t", 'echo"'))) and not re.search(r"[>|]", c) for c in cmd.splitlines())


def c_echo(wf, _):
    return [warn("echo-only", wf, n, f"a step that only prints: {cmd.splitlines()[0][:60]}", "delete it; the log already shows each step")
            for j in wf.jobs for n, cmd in j.runs if prints_only(cmd)]


def c_matrix(wf, _):
    return [warn("matrix", wf, j.line, f"job {j.name} fans out to {s} jobs per run", "test the versions you ship (engines, requires-python); run the full matrix nightly")
            for j in wf.jobs if (s := matrix_size(j)) > MATRIX_MAX]


def known_scripts(root):
    """package.json script names and Makefile targets; None where the file is missing."""
    pkg, mk = Path(root) / "package.json", Path(root) / "Makefile"
    scripts = set(json.loads(pkg.read_text()).get("scripts") or {}) if pkg.exists() else None
    targets = set(re.findall(r"^([\w.-]+):", mk.read_text(), re.M)) if mk.exists() else None
    return scripts, targets


def unknown_script(m, scripts, targets):
    name, have = (m.group(4), targets) if m.group(4) else (m.group(2) or m.group(3), scripts)
    if have is None or name.startswith("-") or (m.group(3) and name in YARN_BUILTIN):
        return False
    return name not in have


def c_scripts(wf, root):
    scripts, targets = known_scripts(root)
    return [fail("no-such-script", wf, n, f"`{m.group(0)}` runs a script this repo does not have", "call a script that exists, or delete the step")
            for j in wf.jobs for n, cmd in j.runs for m in SCRIPT.finditer(cmd) if unknown_script(m, scripts, targets)]


PER_WORKFLOW = [c_permissions, c_pinned, c_timeout, c_concurrency, c_escapes, c_injection, c_echo, c_matrix, c_scripts]


def across(wfs):
    """Checks over all PR workflows: how many jobs every PR starts, and commands run in more than one of them."""
    pr = [(wf, j) for wf in wfs if wf.has(PR_TRIGGER) for j in wf.jobs]
    total = sum(matrix_size(j) for _, j in pr)
    out = [warn("pr-jobs", pr[0][0], 1, f"{total} jobs start on every PR", "one job that runs `aldente ci` covers lint, typecheck and test; keep heavy stages path-filtered")] if total > PR_JOBS_MAX else []
    seen = {}
    for wf, j in pr:
        for n, cmd in j.runs:
            if cmd and not cmd.startswith(("npm ci", "pnpm install", "yarn install", "pip install", "uv sync")):
                seen.setdefault(cmd, []).append((wf, j, n))
    for cmd, where in seen.items():
        if len({(w.path, j.name) for w, j, _ in where}) > 1:
            wf, j, n = where[-1]
            out.append(warn("duplicate", wf, n, f"`{cmd.splitlines()[0][:50]}` runs in {len(where)} jobs", "run it once, in the job that gates the merge"))
    return out


def audit(root):
    files = sorted(p for p in (Path(root) / ".github" / "workflows").glob("*.y*ml"))
    wfs = [parse(p) for p in files]
    for wf in wfs:
        wf.path = str(Path(wf.path).relative_to(root))
    return [f for wf in wfs for check in PER_WORKFLOW for f in check(wf, root)] + across(wfs), len(wfs)


def pack_source():
    """owner/repo and the commit of this pack, so a generated workflow runs the same referee at a pinned commit."""
    git = lambda *a: subprocess.run(["git", "-C", str(PACK), *a], capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?$", git("remote", "get-url", "origin"))
    return (m.group(1) if m else "<owner>/aldente"), (git("merge-base", "HEAD", "origin/HEAD") or git("rev-parse", "HEAD") or "<commit>")


def uses_uv_project(root):
    return not (root / "package.json").exists() and (root / "uv.lock").exists() and any((root / name).exists() for name in ("pyproject.toml", "requirements.txt"))


PROJECT_PYTHON_STEP = r'''      - name: Read project Python
        id: project-python
        run: |
          version=$(LC_ALL=C awk '
            function is_range(spec, terms, count, i, term) {
              # A bare exact pin needs an explicit operator to introduce a range.
              if (spec ~ /^v?[0-9]+[.][0-9]+[.][0-9]+([-+][0-9A-Za-z.+-]+)?[[:space:]]/ &&
                  spec !~ /[|][|]|[<>=~^]|[[:space:]]+-[[:space:]]+/) return 0
              gsub(/[|][|]/, " ", spec)
              count = split(spec, terms, /[[:space:]]+/)
              for (i = 1; i <= count; i++) {
                term = terms[i]
                if (term == "" || term == "-") continue
                sub(/^(<=|>=|[<>=~^])/, "", term)
                if (term !~ /^(v?([0-9]+|[xX*])([.]([0-9]+|[xX*]))?([.]([0-9]+|[xX*]))?([-+][0-9A-Za-z.+-]+)?)?$/) return 0
              }
              return 1
            }
            NR == 1 { sub(/^\357\273\277/, "") }
            {
              sub(/^[[:space:]]+/, "")
              if ($0 == "" || /^#/) next
              sub(/[[:space:]]+#.*/, "")
              if (NF > 1 && !is_range($0)) $0 = $1
              sub(/\/.*/, "")
              sub(/[[:space:]]+$/, "")
              print
              exit
            }
          ' .python-version)
          if [ -z "$version" ]; then
            printf '%s\n' '.python-version is empty; write a Python version or remove the file' >&2
            exit 1
          fi
          printf 'version=%s\n' "$version" >> "$GITHUB_OUTPUT"'''


def python_selector(first):
    """Apply the generated reader's range/pyenv distinction before validating an exact pin."""
    spec = re.split(r"\s+#", first, maxsplit=1)[0].rstrip()
    terms = spec.replace("||", " ").split()
    version = r"v?(?:[0-9]+|[xX*])(?:[.](?:[0-9]+|[xX*])){0,2}(?:[-+][0-9A-Za-z.+-]+)?"
    bare_patch = re.match(r"^v?[0-9]+[.][0-9]+[.][0-9]+(?:[-+][0-9A-Za-z.+-]+)?\s", spec)
    explicit_range = re.search(r"\|\||[<>=~^]|\s+-\s+", spec)
    is_range = all(re.fullmatch(rf"(?:<=|>=|[<>=~^])?(?:{version})?", term) for term in terms if term != "-")
    selected = spec if is_range and (not bare_patch or explicit_range) else terms[0]
    return selected.partition("/")[0]


def python_steps(root):
    pin = root / ".python-version"
    pinned = pin.exists()
    lines = pin.read_text(encoding="utf-8-sig", errors="ignore").splitlines() if pinned else []
    first = next((line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")), "")
    if pinned and not first:
        raise SystemExit("aldente cicd: .python-version is empty; write a Python version or remove the file")
    if uses_uv_project(root):
        return [
            "      - uses: actions/setup-python@v6\n        id: aldente-python\n        with: { python-version: \"3.12\" }",
            "      - uses: astral-sh/setup-uv@v6",
            "      - run: uv sync --locked",
        ]
    pre = []
    selector = 'python-version: "3.12"'
    if first:
        selected = python_selector(first)
        m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(?:\d+|[xX*]))?(?:[-+][0-9A-Za-z.+-]+)?", selected)
        if m and (int(m.group(1)), int(m.group(2))) < (3, 11):
            raise SystemExit(f"aldente cicd: .python-version pins Python {selected}, but aldente needs Python 3.11+; pin 3.11+ or set up a separate referee runtime")
        pre = [PROJECT_PYTHON_STEP]
        selector = 'python-version: "${{ steps.project-python.outputs.version }}"'
    install = "pip install -r requirements.txt" if (root / "requirements.txt").exists() else "pip install -e ."
    return pre + [f"      - uses: actions/setup-python@v6\n        with: {{ {selector}, cache: pip }}", f"      - run: {install}"]


def setup_steps(root):
    root = Path(root)
    if (root / "package.json").exists():
        pm = "pnpm" if (root / "pnpm-lock.yaml").exists() else "yarn" if (root / "yarn.lock").exists() else "npm"
        version = "node-version-file: .nvmrc" if (root / ".nvmrc").exists() else "node-version: lts/*"
        pre = ["      - uses: pnpm/action-setup@v4"] if pm == "pnpm" else []
        install = {"npm": "npm ci", "pnpm": "pnpm install --frozen-lockfile", "yarn": "yarn install --immutable"}[pm]
        return pre + [f"      - uses: actions/setup-node@v6\n        with: {{ {version}, cache: {pm} }}", f"      - run: {install}"]
    if (root / "pyproject.toml").exists() or (root / "requirements.txt").exists():
        return python_steps(root)
    if (root / "go.mod").exists():
        return ["      - uses: actions/setup-go@v6\n        with: { go-version-file: go.mod }"]
    if (root / "Cargo.toml").exists():
        return ["      - uses: actions-rust-lang/setup-rust-toolchain@v1"]
    return []


def template(root):
    root = Path(root)
    repo, commit = pack_source()
    head = """name: ci
on:
  pull_request:
  push: { branches: [main] }
  merge_group:
  schedule: [{ cron: "17 3 * * *" }]
permissions: {}
concurrency:
  group: ci-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions: { contents: read }
    steps:
      - uses: actions/checkout@v6
        with: { persist-credentials: false, fetch-depth: 0 }
"""
    if uses_uv_project(root):
        run = '      - run: |\n          source .venv/bin/activate\n          "$REFEREE_PYTHON" .aldente/scripts/aldente ci --base "$BASE_SHA"'
        env = "          REFEREE_PYTHON: ${{ steps.aldente-python.outputs.python-path }}\n"
    else:
        run = '      - run: python3 .aldente/scripts/aldente ci --base "$BASE_SHA"'
        env = ""
    tail = f"""      - uses: actions/checkout@v6
        with: {{ repository: {repo}, ref: {commit}, path: .aldente, persist-credentials: false }}
{run}
        env:
{env}          BASE_SHA: ${{{{ github.event.pull_request.base.sha || github.event.merge_group.base_sha || github.event.before || 'origin/main' }}}}
"""
    return head + "".join(s + "\n" for s in setup_steps(root)) + tail


def run(root, print_template=False):
    if print_template:
        print(template(root), end="")
        print("next: save as .github/workflows/ci.yml (protected: add Justification:), run `pinact run` to pin every uses: to a SHA, then `aldente cicd`.",
              file=__import__("sys").stderr)
        return 0
    lines, n = audit(root)
    for line in lines:
        print(line)
    fails = sum(" FAIL " in l for l in lines)
    print(f"{'FAIL' if fails else 'PASS'} cicd: {n} workflow(s), {fails} blocking, {len(lines) - fails} advisory")
    return 1 if fails else 0
