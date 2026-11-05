"""Checks that system/README.md documents every human step of the monthly-run install."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
README: Final = ROOT / "system" / "README.md"

REQUIRED: Final = (
    "micromamba",
    "environment.yml",
    "rsync",
    "/mnt/data/accu-tracker",
    "~/.config/credstore/accu-tracker-kuma-push-url",
    "0600",
    "push monitor",
    "35-day",
    "system/install.sh",
    "--dry-run",
    "systemctl --user start accu-tracker.service",
    "inventory",
    "ops log",
    "LoadCredential",
)
STEP_COUNT: Final = 7


def test_readme_exists() -> None:
    assert README.is_file()


def test_readme_mentions_every_required_item() -> None:
    text = README.read_text().lower()
    missing = [item for item in REQUIRED if item.lower() not in text]
    assert not missing, f"system/README.md is missing: {missing}"


def test_readme_has_a_heading_line_for_each_numbered_step() -> None:
    lines = README.read_text().splitlines()
    for number in range(1, STEP_COUNT + 1):
        pattern = re.compile(rf"^#{{3,4}}\s+{number}\.\s+\S")
        assert any(pattern.match(line) for line in lines), f"no heading for step {number}"


def test_readme_has_the_expected_sections() -> None:
    lines = README.read_text().splitlines()
    headings = {line.lstrip("#").strip() for line in lines if line.startswith("#")}
    assert {"Files", "Human steps", "Behaviour", "Tests"} <= headings


def test_readme_states_the_limits_of_the_s2_cap() -> None:
    text = README.read_text().lower()
    for phrase in ("--cap-gb", "per invocation", "gdal raster bytes", "one project-year", "exit 3"):
        assert phrase in text, f"system/README.md does not state: {phrase}"
