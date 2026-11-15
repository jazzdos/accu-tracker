"""marts.fct_offset_accu_overlap: the geometry-only overlap table joined to names and types."""

import json
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest
import yaml

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_tables
from accu_tracker.offsets import curate_offset_accu_overlap, curate_offsets
from accu_tracker.snapshots import PROJECT_DIR, run_dbt
from tests.fixture_root import build_fixture_root, lay_offsets_snapshots

MODEL = "fct_offset_accu_overlap"


def test_the_fixture_pair_is_joined_to_project_and_offset_attributes(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    rows = offsets_query.execute(
        f"select offset_id, project_id, project_name, method_family, offset_type, statutory_part"
        f" from marts.{MODEL}"
    ).fetchall()
    assert len(rows) == 1
    offset_id, project_id, project_name, method_family, offset_type, statutory_part = rows[0]
    assert (offset_id, project_id) == ("900001", "ERF101365")
    assert project_name and method_family and offset_type and statutory_part
    staged = offsets_query.execute(
        "select offset_type, statutory_part from staging.stg_offsets"
        " where as_of = '2026-11-15' and offset_id = '900001'"
    ).fetchall()
    assert staged == [(offset_type, statutory_part)]


def test_model_is_selected_by_the_offsets_tag(offsets_warehouse: Paths) -> None:
    result = run_dbt(
        [
            "ls",
            "--select",
            "tag:offsets",
            "--output",
            "json",
            "--output-keys",
            "name",
            "resource_type",
        ],
        paths=offsets_warehouse,
    )
    nodes = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    assert MODEL in {n["name"] for n in nodes}


def _model() -> dict[str, object]:
    schema = yaml.safe_load(Path(PROJECT_DIR, "models", "marts", "schema.yml").read_text())
    return next(m for m in schema["models"] if m["name"] == MODEL)


def test_description_says_geometry_only() -> None:
    assert "geometry only" in str(_model()["description"])


def test_columns_are_documented_and_state_nothing_beyond_geometry() -> None:
    model = _model()
    columns = model["columns"]
    assert isinstance(columns, list)
    parts = [str(model["description"])] + [f"{c['name']} {c['description']}" for c in columns]
    text = " ".join(parts)
    assert all(c["description"].strip() for c in columns)
    lowered = text.lower()
    assert "eligib" not in lowered
    assert "additional" not in lowered


@pytest.fixture(scope="module")
def offsets_only_query(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Fixture root loaded and built with `dbt build --select tag:offsets` only."""
    root = build_fixture_root(tmp_path_factory.mktemp("accu-offsets-only") / "data")
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    lay_offsets_snapshots(root)
    for as_of in ("2026-10-15", "2026-11-15"):
        curate_offsets(paths, as_of)
    curate_offset_accu_overlap(paths)
    load_tables(paths)
    run_dbt(["build", "--select", "tag:offsets"], paths=paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        yield con
    finally:
        con.close()


def test_offsets_only_build_names_the_project_from_the_overlap_boundaries(
    offsets_only_query: duckdb.DuckDBPyConnection,
) -> None:
    rows = offsets_only_query.execute(
        "select offset_id, project_id, project_name, method_family"
        " from marts.fct_offset_accu_overlap"
    ).fetchall()
    assert len(rows) == 1
    offset_id, project_id, project_name, method_family = rows[0]
    assert (offset_id, project_id) == ("900001", "ERF101365")
    assert project_name
    named = offsets_only_query.execute(
        "select project_name from raw.boundaries where project_id = 'ERF101365'"
        " and as_of = (select boundaries_as_of from raw.offset_accu_overlap)"
    ).fetchall()
    assert named == [(project_name,)]
    assert method_family is None
