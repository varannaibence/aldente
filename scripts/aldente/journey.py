"""A repo-owned behavior check that can be replayed against two revisions."""
import os
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass

import afk_workspace
import owner


@dataclass(frozen=True)
class Journey:
    title: str
    steps: list[str]
    expect: list[str]
    name: str
    command: str
    paths: list[str]

    def candidate(self, failure):
        return {"title": self.title, "kind": "journey", "evidence": failure,
                "steps": self.steps, "checks": [{"id": f"c{i}", "check": text} for i, text in enumerate(self.expect, 1)],
                "needs_human": False}

    def run(self, root, timeout):
        try:
            # Consecutive candidates can have the same file size and mtime.
            with tempfile.TemporaryDirectory(prefix="aldente-journey-cache-") as cache:
                env = dict(os.environ, PYTHONPYCACHEPREFIX=cache, PYTHONDONTWRITEBYTECODE="1")
                result = subprocess.run(self.command, cwd=root, env=env, shell=True, capture_output=True,
                                        text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, f"{self.name} timed out after {timeout:g}s"
        return result.returncode, result.stdout + result.stderr

    def preflight(self, root, base, timeout):
        with tempfile.TemporaryDirectory(prefix="aldente-journey-") as temp:
            wt = afk_workspace.detached(root, base, temp)
            try:
                return self.run(wt, timeout)
            finally:
                afk_workspace.drop(root, wt)


def select(root, cfg, title):
    try:
        rows = tomllib.loads((root / owner.BRIEF).read_text()).get("journey", [])
    except (OSError, ValueError) as error:
        raise SystemExit(f"aldente loop: {owner.BRIEF}: {error}") from None
    if gaps := owner.journey_gaps(rows):
        raise SystemExit("aldente loop: " + "\n".join(gaps))
    found = [row for row in rows if row["title"] == title]
    if len(found) != 1:
        raise SystemExit(f"aldente loop: expected one journey named {title!r}, found {len(found)}")
    row = found[0]
    name = row.get("check")
    config = cfg["journey_checks"].get(name)
    if not isinstance(config, dict):
        raise SystemExit(f"aldente loop: {title!r} needs a [[journey]] check with an entry in [journey_checks]")
    command, paths = config.get("command"), config.get("paths")
    if not isinstance(command, str) or not command.strip():
        raise SystemExit(f"aldente loop: journey check {name!r} needs a command")
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
        raise SystemExit(f"aldente loop: journey check {name!r} needs the paths of its verification files")
    return Journey(title, row["steps"], row["expect"], name, command, paths)
