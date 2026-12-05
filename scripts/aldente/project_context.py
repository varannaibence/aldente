"""Repository context shared by the CLI and host hooks."""
import gitdiff
from owner import BRIEF


def describe(root, cfg, show_gate=False):
    branch = gitdiff.git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).strip()
    if not branch:
        commit = gitdiff.git(root, "rev-parse", "--short", "HEAD", check=False).strip()
        branch = f"detached {commit}" if commit else ""
    location = f"Aldente repo: {root} [{branch}]" if branch else f"Aldente directory: {root}"
    source = root / "aldente.toml" if cfg["_found"] else "defaults"
    lines = [location, f"Config: {source}"]
    if show_gate:
        lines.append(f"Skill gate: {cfg['skills']['gate']}")
    if cfg.get("_error"):
        lines.append(cfg["_error"])
    if (root / BRIEF).is_file():
        lines.append(f"Owner brief: {BRIEF}. Run `aldente own` to check it before taking over this repo.")
    return lines


def show(root, cfg, skill):
    print("\n".join(describe(root, cfg)))
    print(f"\nSkill file: {skill}\n\n{skill.read_text().rstrip()}")
    return 0
