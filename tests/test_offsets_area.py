"""marts.fct_offset_area: stated against computed area per offsets snapshot."""

import json
from pathlib import Path

import duckdb
import pytest
import yaml

from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, run_dbt

COLUMNS = [
    "as_of",
    "offset_id",
    "stated_area_ha",
    "computed_area_ha",
    "area_crs",
    "area_ratio",
    "polygon_count",
    "repaired_count",
    "offset_bioregions",
]
SINGULAR_TEST = "assert_one_offset_area_row_per_snapshot"


def test_one_row_per_snapshot_and_offset(offsets_query: duckdb.DuckDBPyConnection) -> None:
    count = offsets_query.execute("select count(*) from marts.fct_offset_area").fetchone()
    assert count == (20,)
    duplicates = offsets_query.execute(
        "select count(*) from (select as_of, offset_id from marts.fct_offset_area"
        " group by 1, 2 having count(*) > 1)"
    ).fetchone()
    assert duplicates == (0,)


def test_area_crs_is_the_operation_crs(offsets_query: duckdb.DuckDBPyConnection) -> None:
    crs = offsets_query.execute("select distinct area_crs from marts.fct_offset_area").fetchall()
    assert crs == [("EPSG:3577",)]
    nulls = offsets_query.execute(
        "select count(*) from marts.fct_offset_area where area_crs is null"
    ).fetchone()
    assert nulls == (0,)


def test_area_ratio_is_null_only_without_a_stated_area(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    null_ratio = offsets_query.execute(
        "select as_of::varchar, offset_id from marts.fct_offset_area where area_ratio is null"
    ).fetchall()
    assert null_ratio == [("2026-10-15", "900007")]
    null_stated = offsets_query.execute(
        "select as_of::varchar, offset_id from marts.fct_offset_area where stated_area_ha is null"
    ).fetchall()
    assert null_stated == null_ratio
    rows = offsets_query.execute(
        "select area_ratio, computed_area_ha, stated_area_ha from marts.fct_offset_area"
        " where stated_area_ha is not null"
    ).fetchall()
    assert rows
    for ratio, computed, stated in rows:
        assert ratio == pytest.approx(computed / stated)


def test_counts_match_staging(offsets_query: duckdb.DuckDBPyConnection) -> None:
    mismatches = offsets_query.execute(
        "select count(*) from marts.fct_offset_area f"
        " join staging.stg_offsets s using (as_of, offset_id)"
        " where f.polygon_count is distinct from s.polygon_count"
        " or f.repaired_count is distinct from s.repaired_count"
        " or f.offset_bioregions is distinct from s.offset_bioregions"
    ).fetchone()
    assert mismatches == (0,)
    joined = offsets_query.execute(
        "select count(*) from marts.fct_offset_area f"
        " join staging.stg_offsets s using (as_of, offset_id)"
    ).fetchone()
    assert joined == (20,)
    repaired = offsets_query.execute(
        "select min(repaired_count) from marts.fct_offset_area where offset_id = '900008'"
    ).fetchone()
    assert repaired is not None
    assert repaired[0] >= 1


def test_columns_and_documentation(offsets_query: duckdb.DuckDBPyConnection) -> None:
    built = offsets_query.execute(
        "select column_name from information_schema.columns"
        " where table_schema = 'marts' and table_name = 'fct_offset_area'"
        " order by ordinal_position"
    ).fetchall()
    assert [name for (name,) in built] == COLUMNS
    schema = yaml.safe_load((PROJECT_DIR / "models" / "marts" / "schema.yml").read_text())
    model = next(m for m in schema["models"] if m["name"] == "fct_offset_area")
    assert model["description"].strip()
    documented = {c["name"]: c.get("description", "") for c in model["columns"]}
    for column in COLUMNS:
        assert documented.get(column, "").strip(), column


def test_singular_test_exists_and_is_selected_by_the_tag(offsets_warehouse: Paths) -> None:
    assert (Path(PROJECT_DIR) / "tests" / f"{SINGULAR_TEST}.sql").is_file()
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
    names = {node["name"] for node in nodes}
    assert "fct_offset_area" in names
    assert SINGULAR_TEST in names
