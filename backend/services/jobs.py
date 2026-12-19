"""
Run long jobs (scans, AI re-runs) as separate Python processes.

A subprocess keeps Playwright away from the web server's event loop (a
known source of errors on Windows) and means a crashing scan can never take
the API down. Output goes to backend/logs/.
"""

import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BACKEND_DIR / "logs"


def launch_job(script, *args):
    LOG_DIR.mkdir(exist_ok=True)

    name = f"{Path(script).stem}_{args[0] if args else 'job'}.log"
    log_file = open(LOG_DIR / name, "ab")

    return subprocess.Popen(
        [sys.executable, str(BACKEND_DIR / script), *args],
        cwd=str(BACKEND_DIR),
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
