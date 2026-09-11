"""The Python version the container is built on, and the docs that state it.

The Dockerfile's `FROM` line is the single source of truth: it is what Cloud
Run actually runs. Three docs repeat that number in prose, so a base-image
bump that touches only the Dockerfile leaves them quietly wrong. These tests
fail on that drift the way test_version.py fails on a version that drifts
from CHANGELOG.md.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "Dockerfile"


def container_python_version():
    """The `X.Y` of the `python:X.Y-slim` base image in the Dockerfile."""
    for line in DOCKERFILE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^FROM python:(\d+\.\d+)-slim\s*$", line)
        if match:
            return match.group(1)
    raise AssertionError("no `FROM python:X.Y-slim` line found in Dockerfile")


def test_architecture_names_the_container_base_image():
    """docs/ARCHITECTURE.md describes the present, so its stated base image
    must be the one the Dockerfile builds from."""
    architecture = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    image = f"python:{container_python_version()}-slim"
    assert image in architecture


def test_readme_prerequisite_matches_the_container():
    """A contributor running an older interpreter than the deployed one hits
    differences the test suite never shows them."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"- Python {container_python_version()}\n" in readme


def test_claude_md_tech_stack_matches_the_container():
    claude_md = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert f"Python {container_python_version()}+ with Flask" in claude_md
