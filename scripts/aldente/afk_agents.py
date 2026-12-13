"""Agent processes and agent-supplied commands for the AFK loop.
Agents run as fresh process groups that die whole on timeout. A command an agent hands back (test_cmd, repro_cmd)
is never run through a shell: it must be a known test runner, and on macOS it runs in a sandbox with no network
that can write only inside its box."""
import fnmatch
import json
import os
import posixpath
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

JSON_BLOCK = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)
META = re.compile(r"[;|&$`<>()\n\\]")
FILTER_FLAGS = {"-k", "-m", "-p", "-t", "-run", "--testNamePattern"}
DROP_FLAGS = {"--ignore", "--ignore-glob", "--deselect", "--exclude"}
RUNNERS = [
    ["python3", "-m", "unittest"], ["python3", "-m", "pytest"], ["python", "-m", "unittest"], ["python", "-m", "pytest"], ["pytest"],
    ["npx", "vitest"], ["npx", "jest"], ["npx", "playwright", "test"], ["pnpm", "vitest"], ["pnpm", "jest"], ["yarn", "vitest"], ["yarn", "jest"],
    ["node", "--test"], ["go", "test"], ["cargo", "test"], ["swift", "test"], ["dart", "test"], ["flutter", "test"], ["mvn", "test"],
    ["gradle", "test"], ["./gradlew", "test"], ["dotnet", "test"], ["bundle", "exec", "rspec"], ["rspec"], ["vendor/bin/phpunit"],
]
PROBE = 'ROLE: PING\nReply with exactly this and nothing else:\n```json\n{"ok": true}\n```'
CLAUDE = "claude -p --output-format json"
CLAUDE_WRITE = f"{CLAUDE} --permission-mode acceptEdits"
CLAUDE_READ = f"{CLAUDE} --permission-mode plan"
CODEX_READ = "codex exec --sandbox read-only -"
CODEX_WRITE = "codex exec --sandbox workspace-write"
CANDIDATES = {
    "builder": [f"{CLAUDE_WRITE} --model sonnet --effort medium", f"{CODEX_WRITE} -"],
    "fixer": [f"{CLAUDE_WRITE} --model opus --effort medium", f"{CODEX_WRITE} -c 'model_reasoning_effort=\"high\"' -"],
    "scouts": [f"{CLAUDE_READ} --model sonnet --effort medium", CODEX_READ],
    "planner": [f"{CLAUDE_READ} --model opus --effort medium", CODEX_READ],
    "reviewers": [CODEX_READ, 'gemini --skip-trust --approval-mode plan -p "$(cat {prompt_file})"',
                  f"{CLAUDE_READ} --model opus --effort high"],
    "qa": [f'{CLAUDE} --model sonnet --effort medium --allowedTools "Bash(npx -y @playwright/cli@0.1.25:*)" Read'
           ' --disallowedTools Edit Write MultiEdit NotebookEdit'],
}
ROLE_FLAGS = {"scouts": "scout", "reviewers": "reviewer"}


def confine(read_deny=(), write_deny=(), write_allow=()):
    """A macOS sandbox profile for an agent process, or None where sandbox-exec is missing. Later rules win."""
    if not shutil.which("sandbox-exec"):
        return None
    rules = ["(version 1)", "(allow default)"]
    rules += [f'(deny file-write* (subpath "{Path(p).resolve()}"))' for p in write_deny]
    rules += [f'(allow file-write* (subpath "{Path(p).resolve()}"))' for p in write_allow]
    rules += [f'(deny file-read* (subpath "{Path(p).resolve()}"))' for p in read_deny]
    return "".join(rules)


@dataclass(frozen=True)
class Request:
    cmd: str
    prompt: str
    cwd: str | Path
    timeout: float
    profile: str | None = None


def call(cmd, prompt, cwd, timeout, profile=None):
    return execute(Request(cmd, prompt, cwd, timeout, profile))


def execute(request, usage=None):
    """One fresh agent process, inside the sandbox profile when given. Returns (parsed JSON dict or None, output, exit code)."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(request.prompt)
    uses_file = "{prompt_file}" in request.cmd
    line = request.cmd.replace("{prompt_file}", shlex.quote(f.name))
    if request.profile:
        line = f"sandbox-exec -p {shlex.quote(request.profile)} /bin/sh -c {shlex.quote(line)}"
    p = None
    try:
        env = dict(os.environ, ALDENTE_USAGE_FILE=str(usage)) if usage else None
        p = subprocess.Popen(line, shell=True, cwd=request.cwd, env=env, stdin=subprocess.DEVNULL if uses_file else subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = p.communicate(None if uses_file else request.prompt, timeout=max(1, request.timeout))
            rc = p.returncode
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            out, err = p.communicate()
            err += f"\n[killed after {request.timeout:.0f}s]"
            rc = 124
    finally:
        if p and p.poll() is None:  # interrupted: the agent must not outlive the run
            os.killpg(p.pid, signal.SIGKILL)
        os.unlink(f.name)
    out, rc = claude_result(out, rc, usage)
    return parse(out), "\n".join(part for part in (out, err) if part), rc


def claude_result(out, rc, usage):
    """Decode Claude Code's JSON envelope for built-in and configured commands."""
    try:
        result = json.loads(out)
    except ValueError:
        return out, rc
    if not isinstance(result, dict) or result.get("type") != "result" or type(result.get("is_error")) is not bool:
        return out, rc
    if usage and not usage.exists():
        tokens = result.get("usage")
        models = result.get("modelUsage")
        usage.write_text(json.dumps({
            "input_tokens": tokens.get("input_tokens") if isinstance(tokens, dict) else None,
            "output_tokens": tokens.get("output_tokens") if isinstance(tokens, dict) else None,
            "cost_usd": result.get("total_cost_usd"),
            "model_ids": sorted(models) if isinstance(models, dict) else None,
        }))
    text = result.get("result")
    if not isinstance(text, str):
        return out, rc or 1
    return text, rc or int(result["is_error"])


def parse(out):
    """The last fenced JSON object in an agent reply, or the whole reply when it is one bare object: a model
    sometimes drops the fence, and that must not lose a verdict."""
    for block in reversed(JSON_BLOCK.findall(out or "") or [(out or "").strip()]):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def invoke(evidence, role, request):
    if evidence is not None:
        return evidence.agent(request, role)
    return execute(request)


def works(cmd, cwd, profile=None, evidence=None, role="agent"):
    """A stray reply gets one more try. A failing command moves selection to the next candidate."""
    for _ in range(2):
        data, out, rc = invoke(evidence, f"probe:{role}", Request(cmd, PROBE, cwd, 60, profile))
        if rc or (data or {}).get("ok") is True:
            break
    lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
    errors = [l for l in lines if "rror" in l or "not logged" in l.lower() or "killed after" in l]
    return rc == 0 and (data or {}).get("ok") is True, (errors[:1] or lines[-1:] or ["no output"])


def command_list(value):
    return [value] if isinstance(value, str) else value or []


def configured_commands(role, args, conf):
    return command_list(getattr(args, ROLE_FLAGS.get(role, role), None) or conf.get(role))


def installed_commands(role):
    return [cmd for cmd in CANDIDATES[role] if shutil.which(shlex.split(cmd)[0])]


def _wanted(cfg, a, qa_on):
    """Agent commands per role: flags win, then [afk] in aldente.toml, then the installed defaults."""
    conf = cfg.get("afk") or {}
    roles = ["builder", "reviewers"]
    if not getattr(a, "journey", None):
        roles.append("planner" if hasattr(a, "planner") else "scouts")
    if qa_on:
        roles.append("qa")
    wanted = {role: configured_commands(role, a, conf) for role in roles}
    if "planner" in wanted and not wanted["planner"]:
        wanted["planner"] = command_list(conf.get("scouts"))
    fixer = configured_commands("fixer", a, conf)
    if fixer or not wanted["builder"]:
        wanted["fixer"] = fixer
    return {role: cmds or installed_commands(role) for role, cmds in wanted.items()}


def probe(role, cmds, cwd, profile, evidence):
    working, broken = [], []
    for cmd in cmds:
        good, tail = works(cmd, cwd, profile, evidence, role)
        if good:
            working.append(cmd)
            if role not in {"scouts", "reviewers"}:
                break
        else:
            broken.append(f"{role} `{cmd}`: {tail[0][:160]}")
    return working, broken


def fixer_for(agents, cwd, profile, evidence):
    """Check availability on the first correction and reuse the result for the run."""
    if "fixer_candidates" in agents:
        cmds = agents.pop("fixer_candidates")
        working, broken = probe("fixer", cmds, cwd, profile, evidence)
        for message in broken:
            print(f"WARN skipping {message}", file=sys.stderr)
        agents["fixer"] = working[0] if working else agents["builder"]
    return agents.get("fixer", agents["builder"])


def choose(wanted, cwd, profile=None, evidence=None):
    """Pick agents and prove each answers before any branch exists. Raises SystemExit with the reason."""
    chosen, broken = {}, []
    for role, cmds in wanted.items():
        if role == "fixer":
            continue
        chosen[role], errors = probe(role, cmds, cwd, profile, evidence)
        broken.extend(errors)
    missing = [r for r, cmds in chosen.items() if not cmds]
    if missing:
        detail = "\n  " + "\n  ".join(broken) if broken else ""
        raise SystemExit("aldente afk: no working " + ", ".join(missing) + ". Set their commands in [afk] or log in to the selected CLI." + detail)
    for b in broken:
        print(f"WARN skipping {b}", file=sys.stderr)
    chosen["builder"] = chosen["builder"][0]
    if "qa" in chosen:
        chosen["qa"] = chosen["qa"][0]
    if wanted.get("fixer"):
        chosen["fixer_candidates"] = wanted["fixer"]
    return chosen


def _command_prefix(configured):
    """Longest known runner that prefixes the project test command, else the whole command.
    `python3 -m pytest -q` allows `python3 -m pytest ...`, not every `python3 -m`.
    `pnpm run test` is not a known runner, so it stays whole and cannot launch another script. Trailing flags are
    dropped: `uv run pytest -q` allows `uv run pytest tests/x.py`."""
    hits = [r for r in RUNNERS if len(configured) >= len(r) and configured[:len(r)] == r]
    if hits:
        return max(hits, key=len)
    while configured and configured[-1].startswith("-"):
        configured = configured[:-1]
    return configured


def safe_argv(cmd, cfg):
    """An agent-supplied command becomes argv only if it is a plain test-runner call. Returns (argv, reason)."""
    if not isinstance(cmd, str) or not cmd.strip():
        return None, "no command given"
    if META.search(cmd):
        return None, "shell syntax is not allowed in an agent command"
    argv = shlex.split(cmd)
    configured = shlex.split(cfg["commands"].get("test", "")) if cfg["commands"].get("test") else []
    prefix = _command_prefix(configured)
    allowed = RUNNERS + ([prefix] if prefix else [])
    if not any(argv[:len(r)] == r for r in allowed if r):
        return None, f"`{argv[0]}` is not a test runner the loop may run" + (f"; the project's own is `{' '.join(prefix)}`" if prefix else "")
    return argv, ""


def _path(arg):
    return posixpath.normpath(arg.split("::", 1)[0].replace("\\", "/").removesuffix("/..."))


def _named(argv):
    """(paths the arguments run, paths they drop). The value of a filter flag such as -k is neither."""
    named, dropped, flag = [], [], None
    for arg in argv:
        key, eq, value = arg.partition("=")
        if flag:
            (dropped if flag in DROP_FLAGS else []).append(_path(arg))
            flag = None
        elif arg.startswith("-"):
            if eq and key in DROP_FLAGS:
                dropped.append(_path(value))
            flag = arg if not eq and arg in FILTER_FLAGS | DROP_FLAGS else None
        else:
            head = _path(arg)
            parts = head.split(".") if "/" not in head else []
            named += [head] + ["/".join(parts[:i]) + ".py" for i in range(1, len(parts) + 1)]
    return named, dropped


def runs_test(argv, tests):
    """True when an argument runs a changed test: its repo path (a pytest node id counts), a folder that holds it,
    or its Python module id, and no --ignore, --deselect or --exclude drops it. A file of the same name in another
    folder, or the value of a -k or -t filter, never counts."""
    named, dropped = _named(argv)
    under = lambda t, p: t == p or p == "." or t.startswith(p + "/")
    return any(any(under(t, p) for p in named) and not any(under(t, d) or fnmatch.fnmatch(t, d) for d in dropped) for t in tests)


def run_boxed(argv, box, timeout=600):
    """Run argv inside box: scrubbed env, HOME and TMPDIR in a throwaway dir; on macOS no network and no writes elsewhere."""
    box, home = Path(box).resolve(), Path(tempfile.mkdtemp(prefix="aldente-home-")).resolve()
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "HOME": str(home), "TMPDIR": str(home),
           "PYTHONDONTWRITEBYTECODE": "1"}
    if shutil.which("sandbox-exec"):
        profile = f'(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath "{box}") (subpath "{home}") (subpath "/dev"))'
        argv = ["sandbox-exec", "-p", profile] + argv
    p = subprocess.Popen(argv, cwd=box, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, start_new_session=True)
    try:
        out, _ = p.communicate(timeout=max(1, timeout))
        return p.returncode, out
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        return 124, (p.communicate()[0] or "") + f"\n[killed after {timeout:.0f}s]"
    finally:
        shutil.rmtree(home, ignore_errors=True)
