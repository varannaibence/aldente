import json
import shlex
import shutil
from pathlib import Path

from config import infer_commands

HOOKS = {
    "hooks": {
        "SessionStart": [{"hooks": [{"type": "command", "command": "aldente hook session-start"}]}],
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "aldente hook prompt"}]}],
        "PreToolUse": [{"matcher": "Bash|Edit|Write|MultiEdit|NotebookEdit|Read|Grep|Glob", "hooks": [{"type": "command", "command": "aldente hook pre-tool"}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "aldente hook stop"}]}],
    }
}


def detect_ui(root):
    pkg = root / "package.json"
    if pkg.exists():
        deps = json.loads(pkg.read_text())
        names = {**deps.get("dependencies", {}), **deps.get("devDependencies", {})}
        return any(n in names for n in ("react", "vue", "svelte", "next", "@angular/core", "solid-js", "astro"))
    return any((root / d).exists() for d in ("templates", "app/views", "resources/views"))


def write(root):
    root = Path(root)
    target = root / "aldente.toml"
    kept, dropped = {}, []
    for name, cmd in infer_commands(root).items():
        if shutil.which(shlex.split(cmd)[0]):
            kept[name] = cmd
        else:
            dropped.append(f"{name}: {cmd}")
    if detect_ui(root) and (root / "playwright.config.ts").exists():
        kept.setdefault("e2e", "npx playwright test --retries=0")
    lines = ["[project]", 'user_language = ""   # empty: answer in the language of the user\'s message', 'base = "origin/main"', "", "[commands]   # run by `aldente ci` in this order"]
    lines += [f'{k} = "{v}"' for k, v in kept.items()]
    lines += ["", "[docs]", 'allowed = ["README.md", "CHANGELOG.md"]', "", "[domain]", 'expert = ""   # e.g. "senior accountant, Hungarian VAT"', "", "[pause]", "always = []   # commands that always need a human, e.g. \"deploy\""]
    text = "\n".join(lines) + "\n"
    if target.exists():
        print("aldente.toml exists; not overwriting. Inferred version:\n" + text)
        return 1
    target.write_text(text)
    print(f"wrote aldente.toml ({len(kept)} commands)")
    for d in dropped:
        print(f"WARN dropped, tool not installed: {d}")
    if "typecheck" not in kept:
        print("WARN no typecheck command found; add one if the project has types.")
    return 0


def print_hooks():
    print("Merge these hooks into .claude/settings.json for one repo or ~/.claude/settings.json for all repos.")
    print(json.dumps(HOOKS, indent=2))
    return 0
