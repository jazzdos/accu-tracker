from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_ci_runs_the_gate_and_the_fixture_pipeline() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    job = workflow["jobs"]["test"]
    assert job["defaults"]["run"]["shell"] == "bash -el {0}"
    steps = job["steps"]
    uses = [step.get("uses", "") for step in steps]
    assert any(u.startswith("mamba-org/setup-micromamba@") for u in uses)
    checkouts = [s for s in steps if s.get("uses", "").startswith("actions/checkout@")]
    assert any(
        s.get("with", {}).get("repository") == "jazzdos/geospatial-framework" for s in checkouts
    )
    commands = "\n".join(step.get("run", "") for step in steps)
    for expected in (
        "pip install -e .geospatial-framework --no-deps --no-build-isolation",
        "pip install -e . --no-deps --no-build-isolation",
        "ruff check src tests notebooks",
        "ruff format --check src tests notebooks",
        "mypy src",
        "pytest -q",
        "python tests/fixture_root.py .ci-data",
        "accu-tracker dbt build",
    ):
        assert expected in commands, expected


def test_gitignore_hides_ci_scratch_paths() -> None:
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert ".ci-data/" in ignored
    assert ".geospatial-framework/" in ignored
