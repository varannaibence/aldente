"""Fixture runners for the hook gates, kept apart from selfcheck.py's lint."""
import contextlib
import io
import json
import sys
import tempfile
import tomllib
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import config
import hooks


def transcript(root, case):
    """A session transcript where the case's skills were loaded the way case['via'] says."""
    names = case.get("skills", [d.name for d in (PACK / "skills").iterdir() if (d / "SKILL.md").exists()])
    via = case.get("via", "tool")
    main = root / "session.jsonl"
    tool = lambda s: {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": s}}]}}
    lines = {
        "tool": [tool(s) for s in names],
        "command": [{"type": "user", "message": {"content": f"<command-name>/{s}</command-name>"}} for s in names],
        "mention": [{"type": "assistant", "message": {"content": [{"type": "text", "text": f'Typing <command-name>/{s}</command-name> loads it; I will call Skill(skill="{s}") later'}]}} for s in names],
        "subagent": [],
    }[via]
    main.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
    sub = root / "session" / "subagents"
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "agent-1.jsonl").write_text("\n".join(json.dumps(tool(s)) for s in names) if via == "subagent" else "")
    return str(main)


def run_hook_cases(fail):
    data = tomllib.loads((PACK / "evals" / "hooks.toml").read_text())
    root = Path(tempfile.mkdtemp())
    n = 0
    for c in data.get("pre", []):
        cfg = json.loads(json.dumps(config.DEFAULTS))
        cfg["skills"].update(dirs=[str(PACK / "skills")], gate=c.get("gate", "deny"))
        event = {"tool_name": "Bash", "tool_input": {"command": c["command"]}} if "command" in c else {"tool_name": "Write", "tool_input": {"file_path": str(root / c["write"])}}
        event["transcript_path"] = transcript(root, c)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks.pre_tool(event, root, cfg)
        got = json.loads(buf.getvalue())["hookSpecificOutput"]["permissionDecision"] if buf.getvalue().strip() else "none"
        if got != c["expect"]:
            fail("E2", f"pre-tool case '{c['name']}': want {c['expect']}, got {got}")
        n += 1
    for c in data.get("stop", []):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks.stop({"last_assistant_message": c["text"]}, root, cfg)
        got = json.loads(buf.getvalue())["decision"] if buf.getvalue().strip() else "none"
        if got != c["expect"]:
            fail("E2", f"stop case '{c['name']}': want {c['expect']}, got {got}")
        n += 1
    for c in data.get("prompt", []):
        cfg = json.loads(json.dumps(config.DEFAULTS))
        cfg["skills"]["dirs"] = [str(PACK / "skills")]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks.prompt({"transcript_path": transcript(root, c)}, root, cfg, PACK / "skills" / "aldente" / "SKILL.md")
        got = json.loads(buf.getvalue())["hookSpecificOutput"]["additionalContext"] if buf.getvalue().strip() else ""
        bad = [w for w in c.get("has", []) if w not in got] + [w for w in c.get("lacks", []) if w in got]
        if bad:
            fail("E2", f"prompt case '{c['name']}': context wrong about {bad}: {got[:200]!r}")
        n += 1
    return n

