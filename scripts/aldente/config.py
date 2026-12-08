import fnmatch
import json
import shutil
import tomllib
from pathlib import Path

DEFAULTS = {
    "project": {"user_language": "", "base": "origin/main"},
    "commands": {},
    "journey_checks": {},
    "paths": {
        "tests": [
            "test_*.py", "*_test.py", "*_test.go", "*.test.*", "*.spec.*",
            "tests/*", "test/*", "__tests__/*", "spec/*", "e2e/*",
        ],
        "protected": [
            "aldente.toml", ".github/workflows/*", ".gitlab-ci.yml", ".husky/*", ".githooks/*",
            "CODEOWNERS", ".github/CODEOWNERS", "e2e/baselines/*", "*__screenshots__/*", "*-snapshots/*", "*__snapshots__/*",
            "jest.config.*", "vitest.config.*", "playwright.config.*", "pytest.ini",
            "conftest.py", "*/conftest.py", ".coveragerc", "stryker.conf.*", ".verify/*", ".aldente/perf.json", ".aldente/evals/*",
        ],
        "ignore": [],
    },
    "docs": {"allowed": ["README.md", "AGENTS.md", "CHANGELOG.md", "LICENSE*", "CONTRIBUTING.md"]},
    "pause": {"always": []},
    "limits": {"file_lines": 400},
    "allow": {},
    "skills": {"gate": "deny", "require": {}},
    "ui": {},
}


def match(path, globs):
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(name, g) or fnmatch.fnmatch(path, "*/" + g) for g in globs)


def merge_tables(cfg, data):
    for section, values in data.items():
        if section in cfg and not isinstance(values, dict):
            cfg["_error"] = f"aldente.toml: [{section}] must be a table"
        elif section in cfg and section not in ("commands", "allow"):
            cfg[section].update(values)
        else:
            cfg[section] = values
    if not isinstance(cfg["project"]["base"], str):
        cfg["_error"] = "aldente.toml: [project].base must be a string"
        cfg["project"]["base"] = DEFAULTS["project"]["base"]


def load(root, infer=True):
    cfg = json.loads(json.dumps(DEFAULTS))
    f = Path(root) / "aldente.toml"
    cfg["_found"] = f.exists()
    data = {}
    if f.exists():
        try:
            data = tomllib.loads(f.read_text())
        except (tomllib.TOMLDecodeError, OSError) as e:
            cfg["_error"] = f"aldente.toml unreadable: {e}"
    merge_tables(cfg, data)
    if not cfg["commands"] and infer and not cfg.get("_error"):
        try:
            cfg["commands"] = infer_commands(Path(root))
        except (ValueError, TypeError, AttributeError, OSError) as e:
            cfg["_error"] = f"could not infer commands: {e}"
        cfg["_inferred"] = True
    return cfg


def infer_commands(root):
    if (root / "package.json").exists():
        scripts = json.loads((root / "package.json").read_text()).get("scripts") or {}
        pm = "pnpm" if (root / "pnpm-lock.yaml").exists() else "yarn" if (root / "yarn.lock").exists() else "npm"
        run = lambda s: f"{pm} run {s}" if pm != "yarn" else f"yarn {s}"
        out = {}
        for key, names in (("lint", ["lint"]), ("typecheck", ["typecheck", "type-check", "tsc"]), ("test", ["test"])):
            hit = next((n for n in names if n in scripts), None)
            if hit:
                out[key] = run(hit)
        if "typecheck" not in out and (root / "tsconfig.json").exists():
            out["typecheck"] = "npx tsc --noEmit"
        return out
    if (root / "pyproject.toml").exists() or (root / "setup.py").exists():
        text = (root / "pyproject.toml").read_text() if (root / "pyproject.toml").exists() else ""
        out = {}
        if "ruff" in text or shutil.which("ruff"):
            out["lint"] = "ruff check ."
        if "mypy" in text:
            out["typecheck"] = "mypy ."
        elif "pyright" in text:
            out["typecheck"] = "pyright"
        out["test"] = "python3 -m pytest -q"
        return out
    if (root / "Cargo.toml").exists():
        return {"lint": "cargo clippy --all-targets -- -D warnings", "test": "cargo test"}
    if (root / "go.mod").exists():
        return {"lint": "go vet ./...", "test": "go test -race ./..."}
    if (root / "Makefile").exists():
        text = (root / "Makefile").read_text()
        return {k: f"make {k}" for k in ("lint", "typecheck", "test") if f"\n{k}:" in "\n" + text}
    return {}
