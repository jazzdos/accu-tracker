import shutil
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_accu_tables, load_offsets_tables, load_tables
from accu_tracker.offsets import curate_offsets
from tests.fixture_root import build_fixture_root, lay_offsets_snapshots

OFFSETS_AS_OFS = ("2026-10-15", "2026-11-15")
OFFSETS_TABLES = (
    "offsets_rows",
    "offset_geometry",
    "offset_accu_overlap",
    "offset_vegetation_trend",
    "offset_ring_vegetation_trend",
    "offset_ring_land_fraction",
)


def _fixture_paths(tmp_path: Path, *, offsets: bool) -> Paths:
    root = build_fixture_root(tmp_path / "data")
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    if offsets:
        lay_offsets_snapshots(root, OFFSETS_AS_OFS)
        for as_of in OFFSETS_AS_OFS:
            curate_offsets(paths, as_of)
    return paths


def _tables(paths: Paths) -> set[str]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.sql(
            "select table_name from information_schema.tables where table_schema = 'raw'"
        ).fetchall()
    finally:
        con.close()
    return {row[0] for row in rows}


def _count(paths: Paths, table: str) -> int:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        row = con.sql(f"select count(*) from raw.{table}").fetchone()
    finally:
        con.close()
    assert row is not None
    return int(row[0])


def test_load_accu_tables_reads_no_offsets_file(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path, offsets=False)
    junk = [
        paths.offsets_rows_parquet("2026-10-15"),
        paths.offsets_geometry_parquet("2026-10-15"),
        paths.offset_accu_overlap_parquet,
        paths.offset_vegetation_trend,
    ]
    for file in junk:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"not a parquet file")
    with pytest.raises(duckdb.Error):
        load_tables(paths)
    counts = load_accu_tables(paths)
    assert list(counts) == ["register_snapshots", "boundaries", "cea", "vegetation_trend"]
    assert not set(OFFSETS_TABLES) & _tables(paths)
    assert _count(paths, "register_snapshots") > 0


def test_load_accu_tables_leaves_existing_offsets_tables_alone(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path, offsets=True)
    load_tables(paths)
    assert _count(paths, "offsets_rows") == 28
    shutil.rmtree(paths.offsets_curated)
    load_accu_tables(paths)
    assert _count(paths, "offsets_rows") == 28


def test_load_offsets_tables_loads_only_the_offsets_tables(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path, offsets=True)
    counts = load_offsets_tables(paths)
    assert list(counts) == list(OFFSETS_TABLES)
    assert counts["offsets_rows"] == 28
    assert counts["offset_geometry"] == 20
    assert "register_snapshots" not in _tables(paths)


def test_load_offsets_tables_rolls_back_on_a_bad_file(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path, offsets=True)
    load_offsets_tables(paths)
    bad = paths.offsets_rows_parquet("2026-11-15")
    table = pq.read_table(bad)
    pq.write_table(table.drop_columns(["o_id"]), bad)
    with pytest.raises(ValueError, match=bad.name):
        load_offsets_tables(paths)
    assert _count(paths, "offsets_rows") == 28
