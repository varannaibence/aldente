"""Skill gate. A hook cannot load a skill and models skip advisory text, so an edit is denied until the skill that
governs the file shows up as loaded in the session transcript. The deny reason names the exact Skill call; the model
makes it and retries, so the gate heals itself instead of stalling."""
import json
import os
import re
from pathlib import Path

from config import match

UI_FILES = ["*.tsx", "*.jsx", "*.vue", "*.svelte", "*.astro", "*.html", "*.htm", "*.css", "*.scss", "*.sass", "*.less"]
COPY_FILES = ["*.md", "*.mdx", "locales/*", "locale/*", "i18n/*", "*.po", "*.strings", "*.xliff", "*.arb"]
CI_FILES = [".github/workflows/*", ".gitlab-ci.yml", ".circleci/*", "Jenkinsfile"]
HOOK_FILES = [".husky/*", ".githooks/*"]
COMMAND = re.compile(r"<command-name>/?([\w:.-]+)</command-name>")
ROW = re.compile(r"^\| (.+?) \| ([\w-]+) \|$", re.M)


def rules(cfg):
    """(skill, globs, why) in load order; [skills.require] in aldente.toml adds project rules."""
    base = [
        ("aldente", ["*"], "every edit in a repo runs under the aldente router"),
        ("aldente-verify", cfg["paths"]["tests"] + HOOK_FILES, "it is a test or hook file"),
        ("aldente-cicd", CI_FILES, "it is a CI/CD file"),
        ("aldente-unslop-ui", UI_FILES, "it is a UI file"),
        ("aldente-unslop-text", COPY_FILES, "it is copy, docs or a locale file"),
    ]
    extra = [(s, list(g), "aldente.toml [skills.require]") for s, g in (cfg["skills"].get("require") or {}).items()]
    return base + extra


def skill_dirs(root, cfg):
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return [Path(d) for d in cfg["skills"].get("dirs") or [home / "skills", Path(root) / ".claude" / "skills"]]


def installed(name, dirs):
    return any((d / name / "SKILL.md").is_file() for d in dirs)


def _names(line):
    try:
        e = json.loads(line)
    except ValueError:
        return set()
    content = (e.get("message") or {}).get("content")
    out = set()
    if isinstance(content, list):
        for c in content:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill":
                out.add(str((c.get("input") or {}).get("skill", "")))
    if e.get("type") == "user":
        texts = [content] if isinstance(content, str) else [c.get("text", "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text"]
        out |= {m.group(1) for t in texts for m in COMMAND.finditer(t)}
    return {n.split(":")[-1] for n in out if n}


def loaded(transcript_path):
    """Skills loaded in this session: Skill tool calls and /slash commands, in the main transcript and its subagents."""
    if not transcript_path:
        return set()
    p = Path(transcript_path)
    names = set()
    for f in [p, *sorted((p.parent / p.stem / "subagents").glob("*.jsonl"))]:
        try:
            with open(f, errors="ignore") as fh:
                names |= {n for line in fh if '"Skill"' in line or "command-name" in line for n in _names(line)}
        except OSError:
            continue
    return names


def gate(event, root, cfg, rel):
    """Returns (decision, reason) when a governing skill is missing, else None."""
    mode = cfg["skills"].get("gate", "deny")
    if mode == "off":
        return None
    dirs = skill_dirs(root, cfg)
    need = [(s, why) for s, globs, why in rules(cfg) if match(rel, globs) and installed(s, dirs)]
    have = loaded(event.get("transcript_path"))
    missing = [(s, why) for s, why in dict(need).items() if s not in have]
    if not missing:
        return None
    calls = ", then ".join(f'Skill(skill="{s}")' for s, _ in missing)
    why = "; ".join(f"{s}: {w}" for s, w in missing)
    return ("ask" if mode == "ask" else "deny"), f"[N7] Load the governing skills before editing {rel}: {calls}, then retry this edit. Why: {why}."


def prompt_context(event, root, cfg, router_md):
    """Fact line for UserPromptSubmit: what is loaded, and the load-table rows still unloaded."""
    if cfg["skills"].get("gate", "deny") == "off":
        return ""
    dirs = skill_dirs(root, cfg)
    have = loaded(event.get("transcript_path"))
    rows = [(sig, s) for sig, s in ROW.findall(Path(router_md).read_text().split("## Startup")[-1].split("\n## ")[0]) if s != "Read" and s not in have and installed(s, dirs)]
    head = ("aldente skill gate: Edit and Write are denied in this repo until the aldente skill is loaded with the Skill tool; "
            "UI, test, CI and copy files also need aldente-unslop-ui, aldente-verify, aldente-cicd and aldente-unslop-text.") if "aldente" not in have else \
        f"aldente skills loaded this session: {', '.join(sorted(have)) or 'none'}."
    table = "\n".join(f"- {s}: {sig}" for sig, s in rows)
    head += "\nA correction from the person is logged with `aldente lesson add \"<what went wrong>\"` and closed by a check, not a note (P9)."
    return head + ("\nA skill whose signal matches this request is required before acting:\n" + table if table else "")
