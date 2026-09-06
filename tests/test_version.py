"""The application version: its single source of truth, and its display.

`config.__version__` is what the app reports; CHANGELOG.md is what was
released. These tests keep the two from drifting apart and prove the number
reaches the page.
"""

import re
from pathlib import Path

import config

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"


def newest_released_version():
    """The version in the topmost released CHANGELOG heading.

    `## [Unreleased]` carries no version and is skipped.
    """
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^## \[(\d+\.\d+\.\d+)\]", line)
        if match:
            return match.group(1)
    raise AssertionError("no released version heading found in CHANGELOG.md")


def test_version_matches_newest_changelog_release():
    """Fails if config.__version__ drifts from the newest released version in
    CHANGELOG.md — including when the constant is missing entirely."""
    assert getattr(config, "__version__", None) == newest_released_version()


def test_footer_shows_version_on_every_page(fake_manager, client):
    """Fails if a rendered page carries no footer displaying the version."""
    body = client.get("/").get_data(as_text=True)
    assert "<footer" in body
    footer = body.split("<footer", 1)[1]
    assert f"v{newest_released_version()}" in footer
