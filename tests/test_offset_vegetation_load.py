"""``accu-tracker load`` stages the offsets NDVI results as ``raw.offset_vegetation_trend``."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from dataclasses import fields
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow.parquet as pq
import pytest

from accu_tracker import s2_trend
from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_offsets_tables, load_tables
from accu_tracker.offsets import curate_offsets
from accu_tracker.snapshots import build, snapshot_all, snapshot_offsets
from tests.fixture_root import (
    OFFSET_VEGETATION_CSV,
    build_fixture_root,
    lay_offsets_snapshots,
    write_vegetation_parquet,
)

AS_OFS = ("2026-10-15", "2026-11-15")
EXPECTED_COLUMNS = [
    "offset_id" if field.name == "project_id" else field.name for field in fields(s2_trend.TrendRow)
]


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    rows = con.execute(
        "select column_name from information_schema.columns "
        "where table_schema = 'raw' and table_name = ? order by ordinal_position",
        [table],
    ).fetchall()
    return [name for (name,) in rows]


def _count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    row = con.execute(f"select count(*) from {table}").fetchone()
    assert row is not None
    return int(row[0])


def _offsets_root(base: Path) -> Paths:
    paths = Paths(root=build_fixture_root(base / "data"))
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    lay_offsets_snapshots(paths.root)
    for as_of in AS_OFS:
        curate_offsets(paths, as_of)
    return paths


@pytest.fixture
def paths(tmp_path: Path) -> Iterator[Paths]:
    yield _offsets_root(tmp_path)


def _vegetation_rows(paths: Paths) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute("select * from raw.vegetation_trend order by all").fetchall()
    finally:
        con.close()


def test_load_reads_the_offsets_results_file(paths: Paths) -> None:
    write_vegetation_parquet(paths.offset_vegetation_trend, OFFSET_VEGETATION_CSV)
    expected = len(pd.read_csv(OFFSET_VEGETATION_CSV))
    counts = load_tables(paths)
    assert counts["offset_vegetation_trend"] == expected
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        columns = _columns(con, "offset_vegetation_trend")
        assert "offset_id" in columns
        assert "project_id" not in columns
        assert columns == EXPECTED_COLUMNS
        assert _count(con, "raw.offset_vegetation_trend") == expected
        ids = con.execute(
            "select distinct offset_id from raw.offset_vegetation_trend order by 1"
        ).fetchall()
        assert [row[0] for row in ids][0] == "900001"
        failed = con.execute(
            "select count(*) from raw.offset_vegetation_trend "
            "where status = 'failed' and ndvi_median is null"
        ).fetchone()
        assert failed == (4,)
    finally:
        con.close()


def test_load_does_not_read_the_ring_results_file(paths: Paths) -> None:
    write_vegetation_parquet(paths.offset_vegetation_trend, OFFSET_VEGETATION_CSV)
    ring = pd.read_csv(
        OFFSET_VEGETATION_CSV, dtype={"project_id": str, "item_ids": str, "failure": str}
    )
    ring["extent"] = "offset_ring"
    for column in ("window_start", "window_end", "run_at"):
        ring[column] = pd.to_datetime(ring[column])
    ring.to_parquet(paths.offset_ring_vegetation_trend, index=False)
    expected = len(pd.read_csv(OFFSET_VEGETATION_CSV))
    load_tables(paths)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offset_vegetation_trend") == expected
        assert _count(con, "raw.offset_vegetation_trend where extent = 'offset_ring'") == 0
    finally:
        con.close()


def _write_ring_results(paths: Paths, *, drop: str | None = None) -> None:
    table = pd.read_csv(
        OFFSET_VEGETATION_CSV, dtype={"project_id": str, "item_ids": str, "failure": str}
    ).head(2)
    table["project_id"] = "900001"
    table["year"] = [2020, 2021]
    table["extent"] = "offset_ring"
    table["status"] = "ok"
    for column in ("window_start", "window_end", "run_at"):
        table[column] = pd.to_datetime(table[column])
    if drop is not None:
        table = table.drop(columns=[drop])
    paths.curated.mkdir(parents=True, exist_ok=True)
    table.to_parquet(paths.offset_ring_vegetation_trend, index=False)


def test_ring_results_load_into_their_own_table(paths: Paths) -> None:
    _write_ring_results(paths)
    land = pd.DataFrame(
        {
            "offset_id": ["900001"],
            "ring_area_ha": [120.5],
            "land_area_ha": [110.0],
            "land_fraction": [110.0 / 120.5],
            "site_land_fraction": [1.0],
            "boundary_as_of": ["2026-11-20"],
            "source_crs": ["EPSG:7844"],
            "operation_crs": ["EPSG:3577"],
            "area_unit": ["ha"],
        },
        columns=list(s2_trend.RING_LAND_FRACTION_COLUMNS),
    )
    s2_trend.write_ring_land_fractions(paths, land)
    counts = load_offsets_tables(paths)
    assert counts["offset_ring_vegetation_trend"] == 2
    assert counts["offset_ring_land_fraction"] == 1
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _columns(con, "offset_ring_vegetation_trend") == EXPECTED_COLUMNS
        ids = con.execute(
            "select distinct offset_id from raw.offset_ring_vegetation_trend"
        ).fetchall()
        assert ids == [("900001",)]
        fraction = con.execute(
            "select land_fraction, boundary_as_of from raw.offset_ring_land_fraction"
        ).fetchall()
        assert fraction == [(110.0 / 120.5, pd.Timestamp("2026-11-20").date())]
        assert _count(con, "raw.offset_vegetation_trend") == 0
        assert _count(con, "raw.offset_vegetation_trend where extent = 'offset_ring'") == 0
    finally:
        con.close()


def test_missing_ring_files_give_empty_tables(paths: Paths) -> None:
    assert not paths.offset_ring_vegetation_trend.exists()
    assert not paths.offset_ring_land_fraction.exists()
    counts = load_offsets_tables(paths)
    assert counts["offset_ring_vegetation_trend"] == 0
    assert counts["offset_ring_land_fraction"] == 0
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offset_ring_vegetation_trend") == 0
        assert _count(con, "raw.offset_ring_land_fraction") == 0
    finally:
        con.close()


def test_ring_results_missing_a_column_are_refused(paths: Paths) -> None:
    _write_ring_results(paths, drop="ndvi_median")
    with pytest.raises(ValueError, match="ndvi_median") as raised:
        load_offsets_tables(paths)
    assert str(paths.offset_ring_vegetation_trend) in str(raised.value)


def test_load_without_the_results_file_creates_an_empty_table(paths: Paths) -> None:
    assert not paths.offset_vegetation_trend.exists()
    counts = load_tables(paths)
    assert counts["offset_vegetation_trend"] == 0
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offset_vegetation_trend") == 0
        assert _columns(con, "offset_vegetation_trend") == EXPECTED_COLUMNS
    finally:
        con.close()


def test_load_rejects_a_results_file_missing_status_and_rolls_back(
    paths: Paths, tmp_path: Path
) -> None:
    load_tables(paths)
    before = _vegetation_rows(paths)
    write_vegetation_parquet(paths.offset_vegetation_trend, OFFSET_VEGETATION_CSV)
    table = pq.read_table(paths.offset_vegetation_trend)
    pq.write_table(table.drop_columns(["status"]), paths.offset_vegetation_trend)
    with pytest.raises(ValueError, match="status") as raised:
        load_tables(paths)
    assert str(paths.offset_vegetation_trend) in str(raised.value)
    assert _vegetation_rows(paths) == before
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offset_vegetation_trend") == 0
        assert _count(con, "raw.offsets_rows") == 28
    finally:
        con.close()


def test_dbt_build_passes_without_a_results_file(paths: Paths) -> None:
    load_tables(paths)
    snapshot_all(paths)
    snapshot_offsets(paths)
    build(paths)


def test_offsets_results_leave_the_accu_vegetation_table_alone(
    paths: Paths, tmp_path: Path
) -> None:
    load_tables(paths)
    without = _vegetation_rows(paths)
    other = tmp_path / "with-results"
    shutil.copytree(paths.root, other / "data")
    with_results = Paths(root=other / "data")
    write_vegetation_parquet(with_results.offset_vegetation_trend, OFFSET_VEGETATION_CSV)
    load_tables(with_results)
    assert _vegetation_rows(with_results) == without
