"""Toolchain fixtures for generated CI."""
import os
import subprocess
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
        ("go.mod", "module x\n\ntoolchain go1.24.2-custom\n", None),
        ("go.mod", "module x\n\ntoolchain go1.25rc1-custom\n", None),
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


def check_pip_python_pin(fail):
    r = python_project()
    pin = r / ".python-version"
    pin.write_text("3.12\n  # available for tox\n3.10\n")
    try:
        workflow = cicd.template(r)
    except SystemExit as e:
        fail("E10", f"aldente cicd rejected a supported first Python pin: {e}")
        return
    selector = 'python-version: "${{ steps.project-python.outputs.version }}"'
    if selector not in workflow or "python-version-file" in workflow:
        fail("E10", "aldente cicd pip template must pass only the first project Python to setup-python")
        return
    workflow_path = r / "ci.yml"
    workflow_path.write_text(workflow)
    command = cicd.parse(workflow_path).jobs[0].runs[0][1]
    output = r / "step-output"
    pins = (
        ("3.12\n  # available for tox\n3.13\n", "3.12"),
        ("\r\n  # renewed pin\r\n  3.13.1 # primary\r\n3.12\r\n", "3.13.1"),
        (">=3.11 <3.13\n", ">=3.11 <3.13"),
        ("3.11 - 3.12\n", "3.11 - 3.12"),
        ("3.11 || 3.12\n", "3.11 || 3.12"),
        ("3.10 || 3.12\n", "3.10 || 3.12"),
        ("3.10 - 3.12\n", "3.10 - 3.12"),
        ("3.10.x || 3.12.x\n", "3.10.x || 3.12.x"),
        ("3.11.x\n", "3.11.x"),
        ("3.12|| 3.13\n", "3.12|| 3.13"),
        ("3.x 3.12.x\n", "3.x 3.12.x"),
        ("3.12.16 primary\n3.13\n", "3.12.16"),
        ("3.12.16 3.11.18\n", "3.12.16"),
        ("3.12.16 || 3.11.18\n", "3.12.16 || 3.11.18"),
        ("3.12.16 - primary\n", "3.12.16"),
        ("\ufeff  # primary interpreter\n3.12\n", "3.12"),
    )
    for text, version in pins:
        pin.write_text(text)
        try:
            cicd.template(r)
        except SystemExit as e:
            fail("E10", f"aldente cicd rejected Python selector {version}: {e}")
            continue
        output.write_text("")
        result = subprocess.run(["bash", "-e", "-c", command], cwd=r, env={**os.environ, "GITHUB_OUTPUT": str(output)}, capture_output=True, text=True)
        if result.returncode or output.read_text() != f"version={version}\n":
            fail("E10", f"aldente cicd pip step did not select Python {version} from {text!r}: {result.stderr}")


def check_cicd_toolchain(fail):
    r = python_project()
    for text in ("3.10\n", "# rationale\n\n3.10\n", "3.10\n3.12\n", "\ufeff# rationale\n3.10\n", "3.10.16 primary\n", "v3.10\n", "3.10/envs/project\n", "3.10.x\n", "3.10.*\n"):
        (r / ".python-version").write_text(text)
        try:
            cicd.setup_steps(r)
        except SystemExit as e:
            if "Python 3.11+" not in str(e):
                fail("E10", f"aldente cicd old-pin error was unclear for {text!r}: {e}")
        else:
            fail("E10", f"aldente cicd template silently used an unsupported Python pin in {text!r}")
    check_pip_python_pin(fail)
    check_uv_python_pin(fail)
    check_empty_python_pin(fail)
    check_onboard_pin_table(fail)
