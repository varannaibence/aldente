import json
import re
import shlex
from pathlib import Path

import ci
import gitdiff
import slop
from config import match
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


def _pre_tool(event, root, cfg):
    tool, inp = event.get("tool_name", ""), event.get("tool_input", {}) or {}
    if tool == "Bash":
        cmd = inp.get("command", "")
        if BYPASS_ENV.search(cmd):
            return _out("deny", "[V9] Hooks and checks may not be bypassed. Fix what the hook reports, then commit normally.")
        for seg in SEGMENTS.split(cmd):
            tok = _tokens(seg)
            if not tok:
                continue
            if _skips_hooks(tok):
                return _out("deny", "[V9] --no-verify (or -n) skips the hooks. Fix what the hook reports, then commit normally.")
            if _force_main(tok):
                return _out("deny", "[A4] Force-pushing the default branch is never done by an agent.")
            if RUNNER.search(seg) and SNAP_FLAG.search(seg) and not any(re.search(r"\.(spec|test)\.|_test\.|test_", t) for t in tok[1:]):
                return _out("ask", "[V9] Updating every snapshot at once hides regressions. Update only the snapshot you inspected, by path.")
            head = tok[1] if tok[0] == "git" and len(tok) > 1 else tok[0]
            deleting = head in ("rm", "unlink", "mv") or (tok[0] == "find" and "-delete" in tok)
            if deleting and any(_test_target(a, cfg) for a in tok[1:] if not a.startswith("-") and a not in ("rm", "mv")):
                return _out("ask", "[V9 G4] This removes or moves test files. Approve only if the behavior they cover is gone; the guard still needs Proof: dead-code <evidence>.")
        for pat in cfg["pause"]["always"]:
            if pat and pat in cmd:
                return _out("ask", f"[A4] '{pat}' is on this project's pause list.")
        return 0
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        try:
            rel = Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            return 0
        if match(rel, cfg["paths"]["protected"]):
            return _out("ask", f"[G10] {rel} is a protected path (a gate, CI or aldente.toml). Edit it only if the task needs it, and add Justification: to the reply.")
        if tool == "Write" and rel.endswith(DOC_EXT) and not Path(path).exists() and not P.NON_DOC.search(rel.rsplit("/", 1)[-1]) and not match(rel, cfg["docs"]["allowed"]) and not match(rel, cfg["paths"]["tests"]):
            return _out("ask", f"[D1] {rel} would be a new doc file. Plans and summaries go in the reply, the why in the commit, setup in the existing README. Approve only if the user asked for this file.")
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


def stop(event, root, cfg):
    if event.get("stop_hook_active"):
        return 0
    problems = []
    text = event.get("last_assistant_message") or last_assistant_text(event.get("transcript_path", ""))
    for q in questions(text or "")[:3]:
        problems.append(f"STOP-QUESTION [A6]: '{q[:120]}'. If the answer is a fact, find it; if the work is reversible, decide and say Decided:. Only an A4, A5 or A8 call may be asked, on one line: `Decision needed (A4:<item>|A5:<kind>|A8:stuck): <question> default: <pick>`.")
    try:
        for f in [f for f in slop.scan("text", "<reply>", list(enumerate(FENCE.sub("", text or "").split("\n"), 1))) if f[5]][:3]:
            problems.append(f"STOP-SLOP [Z]: {f[3]} at reply line {f[2]}. {f[4]}")
    except (OSError, ValueError) as e:
        problems.append(f"aldente slop could not run on the reply ({e})")
    try:
        if gitdiff.git(root, "rev-parse", "--is-inside-work-tree", check=False).strip() == "true":
            digest, files, _ = gitdiff.digest(root, cfg["project"]["base"])
            cache = Path(root) / gitdiff.git(root, "rev-parse", "--git-dir", check=False).strip() / "aldente" / "stop-green"
            if files and not (cache.exists() and cache.read_text() == digest):
                blocked, lines, _ = ci.guard(root, cfg, cfg["project"]["base"], text or "")
                problems += [l for l in lines if " FAIL " in l]
                if not blocked:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(digest)
    except Exception as e:
        problems.append(f"aldente guard could not run ({type(e).__name__}: {e}). Run `aldente ci` yourself and report the result.")
    if problems:
        print(json.dumps({"decision": "block", "reason": "aldente found problems before ending the turn:\n" + "\n".join(problems)}))
    return 0


def session_start(skill_md):
    text = Path(skill_md).read_text()
    m = re.search(r"## Non-negotiables\n(.*?)\n## Startup\n(.*?)\n## ", text, re.S)
    if m:
        print("aldente is active. Load the aldente skill before the first edit.\n" + m.group(1).strip() + "\n" + m.group(2).strip())
    return 0
