"""marts.fct_offset_changes: the offset changes at the latest offsets snapshot."""

import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_all, load_tables
from accu_tracker.offsets import curate_offsets
from accu_tracker.snapshots import build, run_dbt, snapshot_all, snapshot_offsets
from tests.fixture_root import build_fixture_root, lay_offsets_snapshots

COLUMNS = ["offset_id", "project_name", "change_type", "changed_columns", "as_of"]
CHANGES = (
    "select offset_id, change_type, changed_columns, cast(as_of as varchar) "
    "from marts.fct_offset_changes order by offset_id"
)


def test_changes_at_the_latest_snapshot(offsets_query: duckdb.DuckDBPyConnection) -> None:
    assert offsets_query.execute(CHANGES).fetchall() == [
        ("900002", "changed", "condition_status", "2026-11-15"),
        ("900003", "changed", "geometry_fingerprint", "2026-11-15"),
        ("900007", "removed", "", "2026-11-15"),
        ("900011", "new", "", "2026-11-15"),
    ]


def test_rotated_ring_offset_has_no_row(offsets_query: duckdb.DuckDBPyConnection) -> None:
    rows = offsets_query.execute(
        "select count(*) from marts.fct_offset_changes where offset_id = '900005'"
    ).fetchone()
    assert rows == (0,)


def test_project_name_is_filled_for_every_row(offsets_query: duckdb.DuckDBPyConnection) -> None:
    names = offsets_query.execute(
        "select offset_id, project_name from marts.fct_offset_changes"
    ).fetchall()
    assert len(names) == 4
    assert all(name is not None for _, name in names)
    last = offsets_query.execute(
        "select project_name from marts.dim_offset where offset_id = '900007' "
        "order by valid_from desc limit 1"
    ).fetchone()
    assert last is not None
    assert dict(names)["900007"] == last[0]


def test_columns_and_documentation(offsets_query: duckdb.DuckDBPyConnection) -> None:
    built = [
        row[0]
        for row in offsets_query.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'marts' and table_name = 'fct_offset_changes' "
            "order by ordinal_position"
        ).fetchall()
    ]
    assert built == COLUMNS
    schema = yaml.safe_load(Path("dbt/models/marts/schema.yml").read_text())
    model = next(m for m in schema["models"] if m["name"] == "fct_offset_changes")
    assert model["description"].strip()
    assert [c["name"] for c in model["columns"]] == COLUMNS
    assert all(c["description"].strip() for c in model["columns"])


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
    assert "fct_offset_changes" in {n["name"] for n in nodes}


def _rows(paths: Paths, sql: str) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_single_snapshot_makes_every_offset_new(tmp_path: Path) -> None:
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
    build(paths)
    rows = _rows(paths, CHANGES)
    assert len(rows) == 10
    assert {(change, columns, as_of) for _, change, columns, as_of in rows} == {
        ("new", "", "2026-11-15")
    }


def test_returning_offset_is_new_again(offsets_warehouse: Paths, tmp_path: Path) -> None:
    root = tmp_path / "copy"
    shutil.copytree(offsets_warehouse.root, root)
    copy = Paths(root=root)
    for curated in (copy.offsets_rows_parquet, copy.offsets_geometry_parquet):
        table = pq.read_table(curated("2026-10-15"))
        index = table.schema.get_field_index("as_of")
        field = table.schema.field(index)
        replaced = pa.array(["2026-12-15"] * table.num_rows, type=field.type)
        table = table.set_column(index, field, replaced)
        destination = curated("2026-12-15")
        destination.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, destination)
    load_tables(copy)
    snapshot_offsets(copy)
    run_dbt(["build", "--select", "tag:offsets"], paths=copy)
    rows = _rows(copy, CHANGES)
    by_id = {offset_id: (change, columns) for offset_id, change, columns, _ in rows}
    assert by_id["900007"] == ("new", "")
    assert by_id["900011"] == ("removed", "")
    assert by_id["900002"] == ("changed", "condition_status")
    assert {as_of for *_, as_of in rows} == {"2026-12-15"}
