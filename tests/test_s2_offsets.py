"""The Sentinel-2 engine's offsets subject: loader, helper and the ``out`` keyword of ``run``."""

from __future__ import annotations

import shutil
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
import pytest

from accu_tracker import s2_trend
from accu_tracker.config import Paths
from tests.s2_offsets_fakes import grid_load, one_item_search

EXPECTED: dict[str, tuple[str, int | None]] = {
    "900001": ("Rehabilitation", 2019),
    "900002": ("Restoration,Onground management", 2019),
    "900004": ("Offset funds,Onground management", 2020),
    "900005": ("Land acquisition", 2017),
    "900006": ("Land acquisition", None),
    "900008": ("Land acquisition", 2021),
    "900009": ("Rehabilitation", 2021),
    "900010": ("Land acquisition", 2022),
    "900011": ("Land acquisition", 2022),
}
LATEST = "2026-11-15"


def _copy_root(source: Paths, tmp_path: Path) -> Paths:
    shutil.copytree(source.root, tmp_path / "root")
    return Paths(root=tmp_path / "root")


def test_offset_subset_is_the_current_non_fund_offsets_with_geometry(
    offsets_warehouse: Paths,
) -> None:
    ids = [p.project_id for p in s2_trend.load_offset_subset(offsets_warehouse)]
    assert ids == list(EXPECTED)
    assert "900003" not in ids
    assert "900007" not in ids


def test_offset_subset_records_map_the_offset_fields(
    offsets_warehouse: Paths, offsets_query: duckdb.DuckDBPyConnection
) -> None:
    projects = s2_trend.load_offset_subset(offsets_warehouse)
    types = dict(
        offsets_query.execute(
            "select offset_id, offset_type from marts.dim_offset where is_current"
        ).fetchall()
    )
    assert s2_trend.EXTENT_OFFSET_SITE == "offset_site"
    for project in projects:
        assert project.extent == s2_trend.EXTENT_OFFSET_SITE
        assert project.geometry_crs == 7844
        assert (project.method_family, project.registration_year) == EXPECTED[project.project_id]
        assert project.method_family == types[project.project_id]


def test_offset_subset_area_and_geometry_come_from_the_latest_geometry_file(
    offsets_warehouse: Paths,
) -> None:
    frame = gpd.read_parquet(offsets_warehouse.offsets_geometry_parquet(LATEST)).set_index(
        "offset_id"
    )
    for project in s2_trend.load_offset_subset(offsets_warehouse):
        row = frame.loc[project.project_id]
        assert project.area_ha == pytest.approx(row.computed_area_ha)
        assert project.geometry.equals(row.geometry)


def test_latest_geometry_file_wins_and_an_offset_without_geometry_is_left_out(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    frame = gpd.read_parquet(paths.offsets_geometry_parquet(LATEST))
    frame = frame[frame["offset_id"] != "900005"]
    frame.to_parquet(paths.offsets_geometry_parquet("2026-12-15"))
    ids = [p.project_id for p in s2_trend.load_offset_subset(paths)]
    assert ids == [i for i in EXPECTED if i != "900005"]


def test_offset_subset_needs_the_curated_geometry(warehouse: Paths) -> None:
    with pytest.raises(FileNotFoundError, match="curate offsets"):
        s2_trend.load_offset_subset(warehouse)


@pytest.mark.parametrize(
    ("offset_type", "expected"),
    [
        ("Offset funds", True),
        (" Offset funds ", True),
        ("Offset funds,Onground management", False),
        ("Land acquisition", False),
        ("", False),
        (None, False),
    ],
)
def test_is_fund_only_type(offset_type: str | None, expected: bool) -> None:
    assert s2_trend.is_fund_only_type(offset_type) is expected


def test_offsets_run_writes_its_own_file_and_leaves_the_accu_file_alone(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    paths.offset_vegetation_trend.unlink(missing_ok=True)
    before = paths.vegetation_trend.read_bytes()
    before_mtime = paths.vegetation_trend.stat().st_mtime_ns
    written = s2_trend.run(
        paths,
        s2_trend.load_offset_subset(paths),
        [2021],
        search=one_item_search,
        load=grid_load,
        out=paths.offset_vegetation_trend,
    )
    assert written == 9
    table = pd.read_parquet(paths.offset_vegetation_trend)
    assert set(table["extent"]) == {"offset_site"}
    assert sorted(table["project_id"]) == list(EXPECTED)
    assert set(table["status"]) == {"ok"}
    assert paths.vegetation_trend.read_bytes() == before
    assert paths.vegetation_trend.stat().st_mtime_ns == before_mtime


def test_run_without_out_still_writes_the_accu_file(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    paths.offset_vegetation_trend.unlink(missing_ok=True)
    paths.vegetation_trend.unlink()
    project = next(p for p in s2_trend.load_offset_subset(paths) if p.project_id == "900005")
    s2_trend.run(paths, [project], [2021], search=one_item_search, load=grid_load)
    assert paths.vegetation_trend.exists()
    assert not paths.offset_vegetation_trend.exists()
