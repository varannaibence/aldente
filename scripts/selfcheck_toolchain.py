"""Toolchain fixtures for generated CI."""
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import cicd
import onboard


def python_project(uv=False):
    r = Path(tempfile.mkdtemp())
    (r / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    if uv:
        (r / "uv.lock").write_text('version = 1\n')
    return r


def check_uv_python_pin(fail):
    """uv owns the project pin, while setup-python still gives the referee a supported runtime."""
    r = python_project(uv=True)
    (r / ".python-version").write_text("3.10\n")
    try:
        out = cicd.template(r)
    except SystemExit as e:
        fail("E10", f"aldente cicd uv template rejected the project's Python pin: {e}")
        return
    needles = [
        "id: aldente-python",
        'python-version: "3.12"',
        "astral-sh/setup-uv@v6",
        "run: uv sync --locked",
        "source .venv/bin/activate",
        '"$REFEREE_PYTHON" .aldente/scripts/aldente ci',
    ]
    positions = [out.find(n) for n in needles]
    reference = "REFEREE_PYTHON: ${{ steps.aldente-python.outputs.python-path }}"
    if any(out.count(n) != 1 for n in needles) or positions != sorted(positions) or -1 in positions or out.count(reference) != 1 or "python-version-file" in out:
        fail("E10", f"aldente cicd uv template should activate .venv and run the referee by setup-python's exact path; got {out!r}")
    mixed = python_project(uv=True)
    mixed.joinpath("package.json").write_text("{}")
    out = cicd.template(mixed)
    if "run: python3 .aldente/scripts/aldente ci" not in out or "aldente-python" in out or "REFEREE_PYTHON" in out:
        fail("E10", f"aldente cicd mixed JS/uv template should keep the JS-first ordinary referee command without uv-only references; got {out!r}")


def check_onboard_pin_table(fail):
    """Runtime pins survive real file layout: indentation, inline comments, comments and defaults."""
    cases = [
        (".tool-versions", "# python 3.9\n  python 3.12.4 # ci\n", ".tool-versions"),
        ("rust-toolchain.toml", '[toolchain]\n  channel = "1.83.0"\n', "rust-toolchain.toml"),
        (".python-version", "# rationale\n3.12.5\n", ".python-version"),
        ("go.mod", "module x\n\n  toolchain go1.22.5 // ci\n", "go.mod toolchain"),
        ("go.mod", "module x\n\ntoolchain go1.24.2-custom\n", "go.mod toolchain"),
        ("go.mod", "module x\n\ntoolchain go1.25rc1-custom\n", "go.mod toolchain"),
        ("go.mod", "module x\n\ntoolchain go1.25alpha1\n", "go.mod toolchain"),
        (".tool-versions", "# python 3.12.4\n", None),
        ("go.mod", "module x\n\ntoolchain default\n", None),
        ("go.mod", "module x\n\ntoolchain go1.22.5junk\n", None),
        ("go.mod", "module x\n\ntoolchain go1.22.5 extra\n", None),
        ("go.mod", "module x\n\ntoolchain go1.24.2-custom/bin\n", None),
        ("go.mod", "module x\n\ntoolchain go1.25rc01\n", None),
        ("go.mod", "module x\n\ntoolchain go1.24.02-custom\n", None),
        ("go.mod", "module x\n\ntoolchain go1.024.2\n", None),
    ]
    for name, text, pin in cases:
        r = python_project()
        (r / name).write_text(text)
        note = onboard.toolchain_note(r)
        expected = f"toolchain: pinned by {pin}; use the same runtime locally and in CI" if pin else "WARN toolchain: no runtime or package-manager pin found"
        if (pin and note != expected) or (not pin and not note.startswith(expected)):
            fail("E10", f"aldente onboard {name} for {text!r}: expected {expected!r}; got {note!r}")


def check_empty_python_pin(fail):
    """An empty .python-version gets a diagnostic, whichever package installer the project uses."""
    for uv in (False, True):
        for text in ("", " \n\t\n", "# pinned by the project\n\n"):
            r = python_project(uv=uv)
            (r / ".python-version").write_text(text)
            try:
                cicd.setup_steps(r)
            except SystemExit as e:
                if ".python-version is empty" not in str(e):
                    fail("E10", f"aldente cicd empty-pin error was unclear for uv={uv}: {e}")
            except IndexError as e:
                fail("E10", f"aldente cicd empty pin crashed unexpectedly for uv={uv}: {e!r}")
            else:
                fail("E10", f"aldente cicd silently accepted an empty .python-version for uv={uv}")


def check_cicd_toolchain(fail):
    """Generated CI uses the repo's runtime pin instead of inventing a different Python version."""
    r = Path(tempfile.mkdtemp())
    (r / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    (r / ".python-version").write_text("3.11\n")
    if "python-version-file: .python-version" not in "\n".join(cicd.setup_steps(r)):
        fail("E10", "aldente cicd template ignored the repo's .python-version")
    for text in ("3.10\n", "# rationale\n\n3.10\n", "3.12\n3.10\n"):
        (r / ".python-version").write_text(text)
        try:
            cicd.setup_steps(r)
        except SystemExit as e:
            if "Python 3.11+" not in str(e):
                fail("E10", f"aldente cicd old-pin error was unclear for {text!r}: {e}")
        else:
            fail("E10", f"aldente cicd template silently used an unsupported Python pin in {text!r}")
    (r / ".python-version").write_text("3.10\n3.12\n")
    try:
        steps = "\n".join(cicd.setup_steps(r))
    except SystemExit as e:
        fail("E10", f"aldente cicd template rejected a multi-version pin whose last selected Python is supported: {e}")
    else:
        if "python-version-file: .python-version" not in steps:
            fail("E10", "aldente cicd template stopped using the version file for a supported multi-version pin")
    check_uv_python_pin(fail)
    check_empty_python_pin(fail)
    check_onboard_pin_table(fail)
