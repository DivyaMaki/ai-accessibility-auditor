"""Guards against the bug py_compile cannot see: undefined names at runtime."""
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def test_pyflakes_clean_on_core_modules():
    files = ["scan.py", "scan_job.py", "main.py", "rerun_ai.py", "database.py", "services/vision_ai.py",
             "services/recommendation_engine.py", "services/scoring.py",
             "services/url_safety.py", "services/jobs.py"]
    result = subprocess.run(
        [sys.executable, "-m", "pyflakes", *files],
        cwd=BACKEND, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
