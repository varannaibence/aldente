"""Toolchain fixtures for generated CI."""
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK / "scripts" / "aldente"))
import cicd


def check_cicd_toolchain(fail):
    """Generated CI uses the repo's runtime pin instead of inventing a different Python version."""
    r = Path(tempfile.mkdtemp())
    (r / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    (r / ".python-version").write_text("3.11\n")
    if "python-version-file: .python-version" not in "\n".join(cicd.setup_steps(r)):
        fail("E10", "aldente cicd template ignored the repo's .python-version")
    (r / ".python-version").write_text("3.10\n")
    try:
        cicd.setup_steps(r)
    except SystemExit as e:
        if "Python 3.11+" not in str(e):
            fail("E10", f"aldente cicd old-pin error was unclear: {e}")
    else:
        fail("E10", "aldente cicd template silently used an unsupported Python pin")
