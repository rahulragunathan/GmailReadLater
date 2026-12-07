"""
The suite must run from a clean checkout, as CI sees it: no `.env` and no
Flask settings in the environment.
"""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Settings a developer's shell or .env may hold that would mask the problem.
FLASK_SETTINGS = ("FLASK_SECRET_KEY", "FLASK_DEBUG", "ALLOWED_USER_EMAIL")


def test_suite_collects_without_env_file():
    # Fails if collecting the suite raises because neither FLASK_SECRET_KEY
    # nor FLASK_DEBUG is set (several modules import config at the top).
    env = {k: v for k, v in os.environ.items() if k not in FLASK_SETTINGS}
    env["PYTHON_DOTENV_DISABLED"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests",
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
