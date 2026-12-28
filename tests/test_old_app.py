"""Runs the two original scripts, each in its own process because they load the app with their own database."""
import subprocess, sys
from pathlib import Path
import pytest

@pytest.mark.parametrize("name", ["old_flow.py", "old_v1.py"])
def test_script(name):
    out = subprocess.run([sys.executable, str(Path(__file__).parent / name)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
