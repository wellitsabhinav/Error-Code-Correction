"""Exercise the Phase III commands in an interpreter isolated from prior campaigns."""

from pathlib import Path
import subprocess
import sys


def test_phase3_design_and_formal_cases():
    result = subprocess.run([sys.executable, "-m", "pytest", "-q",
                             str(Path(__file__).with_name("design_cases.py"))],
                            capture_output=True, text=True, timeout=180, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
