"""dbt test warn_offset_mass_change: a mass relabel between the last two offsets snapshots warns.

Fixture truth (tests/fixtures/offsets/README.md): between 2026-10-15 and 2026-11-15, 900011
appears, 900007 vanishes, 900002 differs on condition_status only and 900003 on
geometry_fingerprint only. 900005 differs on nothing. Each snapshot holds 10 offsets, 11 are on
either snapshot and 9 are on both.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.offsets import curate_offsets
from accu_tracker.snapshots import (
    PROJECT_DIR,
    run_dbt,
    snapshot_all,
    snapshot_offsets,
    warned_tests,
)
from tests.fixture_root import build_fixture_root, lay_offsets_snapshots

TEST_NAME = "warn_offset_mass_change"
ZERO = {"offset_mass_change_min_share": 0, "offset_mass_change_min_count": 0}
FIXTURE_FAILURES = [
    ("appeared_or_vanished", 2, 11),
    ("condition_status", 1, 9),
    ("geometry_fingerprint", 1, 9),
]


def _build(paths: Paths, overrides: dict[str, Any] | None = None) -> list[str]:
    """Run ``dbt build`` (``run_dbt`` raises on a non-zero exit) and return the warned tests."""
    (PROJECT_DIR / "target" / "run_results.json").unlink(missing_ok=True)
    args = ["build", *(["--vars", json.dumps(overrides)] if overrides else [])]
    run_dbt(args, paths=paths)
    return warned_tests()


def _failures(paths: Paths) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(
            "select change_kind, offsets_changed, offsets_compared "
            "from dbt_test__audit.warn_offset_mass_change order by change_kind"
        ).fetchall()
    finally:
        con.close()


@pytest.fixture
def copy(offsets_warehouse: Paths, tmp_path: Path) -> Paths:
    root = tmp_path / "root"
    shutil.copytree(offsets_warehouse.root, root)
    return Paths(root=root)


def test_thresholds_default_to_five_percent_and_twenty_five_offsets() -> None:
    config = yaml.safe_load((PROJECT_DIR / "dbt_project.yml").read_text())["vars"]
    assert config["offset_mass_change_min_share"] == 0.05
    assert config["offset_mass_change_min_count"] == 25


def test_defaults_stay_silent_and_store_no_failures(copy: Paths) -> None:
    assert TEST_NAME not in _build(copy)
    assert _failures(copy) == []


def test_both_thresholds_zero_warn_with_one_row_per_kind_of_change(copy: Paths) -> None:
    assert TEST_NAME in _build(copy, ZERO)
    assert _failures(copy) == FIXTURE_FAILURES


def test_count_threshold_is_inclusive(copy: Paths) -> None:
    overrides = {"offset_mass_change_min_share": 0.01, "offset_mass_change_min_count": 2}
    assert TEST_NAME in _build(copy, overrides)
    assert _failures(copy) == [("appeared_or_vanished", 2, 11)]


def test_count_above_every_change_stays_silent(copy: Paths) -> None:
    overrides = {"offset_mass_change_min_share": 0.01, "offset_mass_change_min_count": 3}
    assert TEST_NAME not in _build(copy, overrides)
    assert _failures(copy) == []


def test_share_not_met_stays_silent(copy: Paths) -> None:
    overrides = {"offset_mass_change_min_share": 0.5, "offset_mass_change_min_count": 0}
    assert TEST_NAME not in _build(copy, overrides)
    assert _failures(copy) == []


def test_single_snapshot_never_warns(tmp_path: Path) -> None:
    root = build_fixture_root(tmp_path / "data")
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    lay_offsets_snapshots(root, ("2026-11-15",))
    curate_offsets(paths, "2026-11-15")
    load_all(paths)
    snapshot_all(paths)
    snapshot_offsets(paths)
    assert TEST_NAME not in _build(paths, ZERO)
    assert _failures(paths) == []


def test_test_is_tagged_offsets(copy: Paths) -> None:
    keys = ["--output", "json", "--output-keys", "name", "resource_type"]
    result = run_dbt(["ls", "--select", "tag:offsets", *keys], paths=copy)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    assert {"name": TEST_NAME, "resource_type": "test"} in rows


def test_test_file_has_no_em_dash() -> None:
    sql = (PROJECT_DIR / "tests" / f"{TEST_NAME}.sql").read_text()
    assert "—" not in sql
