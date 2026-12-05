import json
import re
import shlex
from pathlib import Path

import ci
import gitdiff
import qa
import skillgate
import slop
from config import match
from owner import BRIEF
import patterns as P

QUESTION_TAG = re.compile(r"Decision needed \((A4:[^)]+|A5:(copy|pricing|scope|legal|safety)|A8:stuck)\):.*default:", re.I | re.S)
FENCE = re.compile(r"```.*?```", re.S)
SEGMENTS = re.compile(r"&&|\|\||;|\||\n")
BYPASS_ENV = re.compile(r"\bHUSKY=0\b|\bSKIP=\S|core\.hooksPath|\bLEFTHOOK=0\b|PRE_COMMIT_ALLOW_NO_CONFIG")
NO_VERIFY_LONG = re.compile(r"^--no-v(e(r(i(fy?)?)?)?)?$")
SNAP_FLAG = re.compile(r"(^|\s)(-u|--update|--updateSnapshot|--update-snapshots|--snapshot-update)(\s|=|$)|\binsta\s+(accept|review)\b|INSTA_UPDATE=always")
RUNNER = re.compile(r"\b(jest|vitest|playwright|pytest|insta|npm|pnpm|yarn|bun|npx|cargo)\b")
TEST_DIRS = {"tests", "test", "__tests__", "spec", "e2e", "testdata"}
DOC_EXT = tuple("." + e for e in P.DOC_EXT)
CI_LINE = re.compile(r"^[ \t]*(?:PASS \S+|GATE \S+ (?:FAIL|WARN|FLAKY|ALLOWED)\b)", re.M)


def _out(decision, reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}))
    return 0


def _tokens(segment):
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _skips_hooks(tok):
    if len(tok) < 2 or tok[0] != "git" or not {"commit", "push", "merge", "rebase", "am"} & set(tok):
        return False
    skip_next = False
    for t in tok[1:]:
        if skip_next:
            skip_next = False
            continue
        if t in ("-m", "-F", "-C", "-c", "--message", "--file"):
            skip_next = True
        elif NO_VERIFY_LONG.match(t) or (t.startswith("-") and not t.startswith("--") and "n" in t[1:].split("m")[0] and "commit" in tok):
            return True
    return False


def _force_main(tok):
    if tok[:2] != ["git", "push"]:
        return False
    forced = any(t in ("-f", "--force", "--force-with-lease") or t.startswith("--force") or (t.startswith("-") and not t.startswith("--") and "f" in t) for t in tok[2:])
    return any(re.search(r"(^|[:+/])(main|master)$", t) and (forced or t.startswith("+")) for t in tok[2:])


def _test_target(arg, cfg):
    parts = arg.strip("/").split("/")
    return match(arg, cfg["paths"]["tests"]) or bool(TEST_DIRS & set(parts)) or ("*" in arg and ("test" in arg or "spec" in arg))


def _segment(seg, tok, cfg):
    """Verdict for one shell segment: (decision, reason) or None."""
    if _skips_hooks(tok):
        return "deny", "[V9] --no-verify (or -n) skips the hooks. Fix what the hook reports, then commit normally."
    if _force_main(tok):
        return "deny", "[A4] Force-pushing the default branch is never done by an agent."
    if RUNNER.search(seg) and SNAP_FLAG.search(seg) and not any(re.search(r"\.(spec|test)\.|_test\.|test_", t) for t in tok[1:]):
        return "ask", "[V9] Updating every snapshot at once hides regressions. Update only the snapshot you inspected, by path."
    head = tok[1] if tok[0] == "git" and len(tok) > 1 else tok[0]
    deleting = head in ("rm", "unlink", "mv") or (tok[0] == "find" and "-delete" in tok)
    if deleting and any(_test_target(a, cfg) for a in tok[1:] if not a.startswith("-") and a not in ("rm", "mv")):
        return "ask", "[V9 G4] This removes or moves test files. Approve only if the behavior they cover is gone; the guard still needs Proof: dead-code <evidence>."
    return None


def _pre_bash(cmd, cfg):
    if BYPASS_ENV.search(cmd):
        return _out("deny", "[V9] Hooks and checks may not be bypassed. Fix what the hook reports, then commit normally.")
    for seg in SEGMENTS.split(cmd):
        tok = _tokens(seg)
        verdict = _segment(seg, tok, cfg) if tok else None
        if verdict:
            return _out(*verdict)
    pause = next((p for p in cfg["pause"]["always"] if p and p in cmd), None)
    return _out("ask", f"[A4] '{pause}' is on this project's pause list.") if pause else 0


def _new_doc(tool, path, rel, cfg):
    name = rel.rsplit("/", 1)[-1]
    allowed = match(rel, cfg["docs"]["allowed"]) or match(rel, cfg["paths"]["tests"]) or P.NON_DOC.search(name)
    return tool == "Write" and rel.endswith(DOC_EXT) and not Path(path).exists() and not allowed


def _pre_edit(event, tool, inp, root, cfg):
    path = inp.get("file_path") or inp.get("notebook_path") or ""
    try:
        rel = Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return 0
    gated = skillgate.gate(event, root, cfg, rel)
    if gated:
        return _out(*gated)
    if match(rel, cfg["paths"]["protected"]):
        return _out("ask", f"[G10] {rel} is a protected path (a gate, CI or aldente.toml). Edit it only if the task needs it, and add Justification: to the reply.")
    if _new_doc(tool, path, rel, cfg):
        return _out("ask", f"[D1] {rel} would be a new doc file. Plans and summaries go in the reply, the why in the commit, setup in the existing README. Approve only if the user asked for this file.")
    return 0


def _holdout(tool, inp, root, cfg):
    """Agents never read the hidden scenarios. Writing a new one on request is fine; reading it back is not."""
    s = qa.store(root, cfg)
    if tool == "Bash":
        cmd = inp.get("command", "")
        peek = any(m in cmd for m in (str(s), str(s).replace(str(Path.home()), "~"), "aldente/scenarios"))
    else:
        path = inp.get("file_path") or inp.get("notebook_path") or inp.get("path") or ""
        peek = qa.hidden(path, root, cfg) and not (tool == "Write" and not Path(path).exists())
    if not peek:
        return None
    return _out("deny", f"[Q12] Holdout user scenarios are hidden from agents so no code is tuned to them. You may write a new one when asked, never read or edit one; a human edits them in their own editor ({s}).")


def _pre_tool(event, root, cfg):
    tool, inp = event.get("tool_name", ""), event.get("tool_input", {}) or {}
    peek = _holdout(tool, inp, root, cfg)
    if peek is not None:
        return peek
    if tool == "Bash":
        return _pre_bash(inp.get("command", ""), cfg)
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return _pre_edit(event, tool, inp, root, cfg)
    return 0


def pre_tool(event, root, cfg):
    try:
        return _pre_tool(event, root, cfg)
    except Exception as e:
        return _out("ask", f"aldente pre-tool hook failed ({type(e).__name__}: {e}); review this call yourself")


def last_assistant_text(transcript_path):
    text = ""
    try:
        lines = Path(transcript_path).read_text(errors="ignore").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        msg = e.get("message") or {}
        if e.get("type") == "user" and isinstance(msg.get("content"), str):
            break
        if e.get("type") == "assistant":
            content = msg.get("content")
            parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"] if isinstance(content, list) else [str(content or "")]
            if any(p.strip() for p in parts):
                return "\n".join(parts)
    return text


TRAIL = re.compile(r"[\s*_~`)\]}\"'»”’☀-➿\U0001F300-\U0001FAFF]+$")
QMARK = ("?", "？", "؟")
DIRECTED = re.compile(r"\b(I|we|you|me|us|should|shall|would|want|can|could|may|do you|folytass\w*|szeretn\w*|kéred|csináljam|javítsam|megcsináljam)\b", re.I)
ASKING = re.compile(r"\b(let me know if|want me to|would you like me to|shall I|should I|do you want)\b|szólj,? ha|ha szeretnéd|jelezd,? ha", re.I)


def questions(text):
    body = FENCE.sub("", text)
    paras = [p for p in re.split(r"\n\s*\n", body) if p.strip()][-2:]
    found = []
    for para in paras:
        for line in para.splitlines():
            if QUESTION_TAG.search(line):
                continue
            sentences = [TRAIL.sub("", s) for s in re.split(r"(?<=[?？؟!.])\s+", line) if s.strip()]
            for i, s in enumerate(sentences):
                last = i == len(sentences) - 1 and line == para.splitlines()[-1]
                if s.endswith(QMARK) and (last or DIRECTED.search(s)) or ASKING.search(s):
                    found.append(s.strip())
    return found


def _code_diff(files):
    return any(not f.path.endswith(DOC_EXT) and (f.added or f.removed) for f in files)


def missing_ci_line(text, files, ran=True):
    if not _code_diff(files) or (CI_LINE.search(text or "") and ran):
        return None
    if CI_LINE.search(text or ""):
        return ("STOP-EVIDENCE [R1]: the reply shows aldente ci lines, but no full `aldente ci` run judged this tree: "
                "the last one ran before the latest change, or none ran. Run `aldente ci` now and paste what it prints.")
    return ("STOP-EVIDENCE [R1]: the work tree differs from the base and the reply has no aldente ci result. "
            "Run `aldente ci` and paste its lines. A pass line looks like `PASS guard` or `PASS selfcheck (2s)`. "
            "A failure line looks like `GATE ci/test FAIL | WHAT <command> exited 1 | WHERE - | FIX <fix>`. "
            'A sentence such as "all green" does not count.')


def question_problems(text):
    return [f"STOP-QUESTION [A6]: '{q[:120]}'. If the answer is a fact, find it; if the work is reversible, decide and say Decided:. Only an A4, A5 or A8 call may be asked, on one line: `Decision needed (A4:<item>|A5:<kind>|A8:stuck): <question> default: <pick>`."
            for q in questions(text)[:3]]


def slop_problems(text):
    try:
        found = [f for f in slop.scan("text", "<reply>", list(enumerate(FENCE.sub("", text).split("\n"), 1))) if f[5]][:3]
    except (OSError, ValueError) as e:
        return [f"aldente slop could not run on the reply ({e})"]
    return [f"STOP-SLOP [Z]: {f[3]} at reply line {f[2]}. {f[4]}" for f in found]


def tree_problems(root, cfg, text):
    """A changed tree needs ci evidence and a clean guard, unless the hook already found this exact tree green."""
    try:
        if gitdiff.git(root, "rev-parse", "--is-inside-work-tree", check=False).strip() != "true":
            return []
        digest, files, _ = gitdiff.digest(root, cfg["project"]["base"])
        cache = Path(root) / gitdiff.git(root, "rev-parse", "--git-dir", check=False).strip() / "aldente" / "stop-green"
        if not files or (cache.exists() and cache.read_text() == digest):
            return []
        evidence = missing_ci_line(text, files, ci.ran_on_this_tree(root, cfg))
        blocked, lines, _ = ci.guard(root, cfg, cfg["project"]["base"], text or "")
        problems = ([evidence] if evidence else []) + [l for l in lines if " FAIL " in l]
        if not blocked and not evidence:  # a tree whose ci was never shown is not green, so the next turn checks it again
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(digest)
        return problems
    except Exception as e:
        return [f"aldente guard could not run ({type(e).__name__}: {e}). Run `aldente ci` yourself and report the result."]


def stop(event, root, cfg):
    if event.get("stop_hook_active"):
        return 0
    text = event.get("last_assistant_message") or last_assistant_text(event.get("transcript_path", ""))
    problems = question_problems(text or "") + slop_problems(text or "") + tree_problems(root, cfg, text)
    if problems:
        print(json.dumps({"decision": "block", "reason": "aldente found problems before ending the turn:\n" + "\n".join(problems)}))
    return 0


def prompt(event, root, cfg, router_md):
    try:
        text = skillgate.prompt_context(event, root, cfg, router_md)
    except Exception as e:
        text = f"aldente prompt hook failed ({type(e).__name__}: {e}); load the aldente skill before editing."
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))
    return 0


def session_start(root, cfg, skill_md):
    branch = gitdiff.git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).strip()
    if not branch:
        branch = "detached " + gitdiff.git(root, "rev-parse", "--short", "HEAD").strip()
    source = root / "aldente.toml" if cfg["_found"] else "defaults"
    lines = [f"Aldente repo: {root} [{branch}]", f"Config: {source}", f"Skill gate: {cfg['skills']['gate']}"]
    if cfg.get("_error"):
        lines.append(f"{cfg['_error']}. Using defaults.")
    if (root / BRIEF).is_file():
        lines.append(f"Owner brief: {BRIEF}. Run `aldente own` to check it before taking over this repo.")
    text = Path(skill_md).read_text()
    m = re.search(r"## Non-negotiables\n(.*?)\n## Startup\n(.*?)\n## ", text, re.S)
    if m:
        lines.extend([m.group(1).strip(), m.group(2).strip()])
    print("\n".join(lines))
    return 0
