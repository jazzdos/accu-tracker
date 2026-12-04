"""The V4 context ring: offset polygons buffered in EPSG:3577, minus every offset polygon."""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pytest
import shapely
from shapely import affinity

from accu_tracker import s2_trend
from accu_tracker.config import Paths
from accu_tracker.s2_trend import (
    EXTENT_OFFSET_RING,
    EXTENT_OFFSET_SITE,
    RING_WIDTH_M,
    load_offset_subset,
    offset_ring_geometries,
    run,
)
from tests.fixture_root import clear_ring_results
from tests.s2_offsets_fakes import grid_load, one_item_search

SUBSET_IDS = [
    "900001",
    "900002",
    "900004",
    "900005",
    "900006",
    "900008",
    "900009",
    "900010",
    "900011",
]
LATEST = "2026-11-15"
NEWER = "2026-12-15"
TOL = 0.01


def _copy_root(source: Paths, tmp_path: Path) -> Paths:
    shutil.copytree(source.root, tmp_path / "root")
    return clear_ring_results(Paths(root=tmp_path / "root"))


def _read_latest(paths: Paths) -> gpd.GeoDataFrame:
    return gpd.read_parquet(paths.offsets_geometry_parquet(LATEST))


def _write_newer(paths: Paths, projected: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    frame = projected.to_crs(epsg=7844)
    frame.to_parquet(paths.offsets_geometry_parquet(NEWER), index=False)
    return frame


def _move(geom: Any, dx: float, dy: float) -> Any:
    return affinity.translate(geom, xoff=dx, yoff=dy)


def test_ring_constants() -> None:
    assert EXTENT_OFFSET_RING == "offset_ring"
    assert RING_WIDTH_M == 500.0


def test_rings_are_built_in_3577_and_exclude_own_and_other_offsets(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    projected = _read_latest(paths).to_crs(epsg=3577)
    by_id = projected.set_index("offset_id")
    # 900003 (fund-only, not in the subset) lands 200 m north of 900004, overlapping in x.
    g4, g3 = by_id.geometry["900004"], by_id.geometry["900003"]
    moved3 = _move(g3, g4.bounds[0] - g3.bounds[0], g4.bounds[3] + 200 - g3.bounds[1])
    # 900011 lands 200 m east of 900010, overlapping in y.
    g10, g11 = by_id.geometry["900010"], by_id.geometry["900011"]
    moved11 = _move(g11, g10.bounds[2] + 200 - g11.bounds[0], g10.bounds[1] - g11.bounds[1])
    projected = projected.set_index("offset_id", drop=False)
    projected.loc["900003", "geometry"] = moved3
    projected.loc["900011", "geometry"] = moved11
    projected = gpd.GeoDataFrame(projected.reset_index(drop=True), geometry="geometry", crs=3577)
    frame = _write_newer(paths, projected)

    series = frame.set_index("offset_id").geometry
    rings = offset_ring_geometries(series, SUBSET_IDS)
    assert rings.crs is not None and rings.crs.to_epsg() == 3577
    assert list(rings.index) == SUBSET_IDS
    with pytest.raises(ValueError):  # expect_epsg rejects a series already in 3577
        offset_ring_geometries(series.to_crs(epsg=3577), SUBSET_IDS)

    sites = series.to_crs(epsg=3577)
    union = shapely.union_all(sites.values)
    assert sites["900004"].buffer(500).intersection(sites["900003"]).area > 0
    assert sites["900010"].buffer(500).intersection(sites["900011"]).area > 0
    for offset_id in SUBSET_IDS:
        ring, own = rings[offset_id], sites[offset_id]
        assert ring.intersection(own).area < TOL
        for other_id, other in sites.items():
            assert ring.intersection(other).area < TOL, (offset_id, other_id)
        assert own.buffer(RING_WIDTH_M + 1, quad_segs=64).contains(ring)
        free = own.buffer(RING_WIDTH_M - 1, quad_segs=64).difference(union).difference(ring)
        assert free.area < TOL

    projects = load_offset_subset(paths, extent=EXTENT_OFFSET_RING)
    assert [p.project_id for p in projects] == SUBSET_IDS
    for project in projects:
        assert project.geometry.equals(rings[project.project_id])


def test_ring_width_parameter(offsets_warehouse: Paths) -> None:
    series = _read_latest(offsets_warehouse).set_index("offset_id").geometry
    sites = series.to_crs(epsg=3577)
    union = shapely.union_all(sites.values)
    rings = offset_ring_geometries(series, SUBSET_IDS, width_m=250.0)
    for offset_id in SUBSET_IDS:
        own = sites[offset_id]
        assert own.buffer(251, quad_segs=64).contains(rings[offset_id])
        free = own.buffer(249, quad_segs=64).difference(union).difference(rings[offset_id])
        assert free.area < TOL
    for bad in (0.0, -1.0, math.nan, math.inf):
        with pytest.raises(ValueError):
            offset_ring_geometries(series, SUBSET_IDS, width_m=bad)


def test_ring_projects_mirror_the_sites(offsets_warehouse: Paths) -> None:
    sites = load_offset_subset(offsets_warehouse)
    rings = load_offset_subset(offsets_warehouse, extent=EXTENT_OFFSET_RING)
    assert [p.project_id for p in rings] == [p.project_id for p in sites]
    assert len(rings) == 9
    for site, ring in zip(sites, rings, strict=True):
        assert ring.method_family == site.method_family
        assert ring.registration_year == site.registration_year
        assert ring.extent == "offset_ring"
        assert ring.geometry_crs == 3577
        assert ring.area_ha == pytest.approx(ring.geometry.area / 10_000)
    assert sites == load_offset_subset(offsets_warehouse, extent=EXTENT_OFFSET_SITE)


def test_site_subset_never_builds_rings(
    offsets_warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("rings built for the site extent")

    monkeypatch.setattr(s2_trend, "offset_ring_geometries", boom)
    assert len(load_offset_subset(offsets_warehouse)) == 9


def test_an_empty_ring_is_left_out(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    projected = _read_latest(paths).to_crs(epsg=3577).set_index("offset_id", drop=False)
    cover = projected.geometry["900005"].buffer(2000).envelope
    projected.loc["900006", "geometry"] = cover
    projected = gpd.GeoDataFrame(projected.reset_index(drop=True), geometry="geometry", crs=3577)
    frame = _write_newer(paths, projected)

    ids = [p.project_id for p in load_offset_subset(paths, extent=EXTENT_OFFSET_RING)]
    assert "900005" not in ids
    assert "900006" in ids
    rings = offset_ring_geometries(frame.set_index("offset_id").geometry, SUBSET_IDS)
    assert rings["900005"].is_empty


def test_unknown_extent_is_refused(offsets_warehouse: Paths) -> None:
    with pytest.raises(ValueError):
        load_offset_subset(offsets_warehouse, extent="cea")


def _stamp(path: Path) -> tuple[bytes, int]:
    return path.read_bytes(), path.stat().st_mtime_ns


def test_ring_run_writes_only_the_ring_file(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    # Existing site and ACCU result files, to prove the ring run leaves them alone.
    for target in (paths.offset_vegetation_trend, paths.vegetation_trend):
        target.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"project_id": ["x"], "year": [2021], "extent": ["x"]}).to_parquet(target)
    before = {p: _stamp(p) for p in (paths.offset_vegetation_trend, paths.vegetation_trend)}
    projects = load_offset_subset(paths, extent=EXTENT_OFFSET_RING)
    written = run(
        paths,
        projects,
        [2021],
        search=one_item_search,
        load=grid_load,
        out=paths.offset_ring_vegetation_trend,
    )
    assert written == 9
    table = pd.read_parquet(paths.offset_ring_vegetation_trend)
    assert len(table) == 9
    assert set(table["extent"]) == {"offset_ring"}
    assert (table["status"] == "ok").all()
    assert (table["pixel_count"] > 0).all()
    for target, stamp in before.items():
        assert _stamp(target) == stamp


def test_run_refuses_to_mix_ring_and_site_files(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _copy_root(offsets_warehouse, tmp_path)
    paths.offset_vegetation_trend.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"project_id": ["x"], "year": [2021], "extent": ["offset_site"]}).to_parquet(
        paths.offset_vegetation_trend
    )
    before = _stamp(paths.offset_vegetation_trend)
    rings = load_offset_subset(paths, extent=EXTENT_OFFSET_RING)
    sites = load_offset_subset(paths)

    def no_search(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("searched before the guard")

    with pytest.raises(ValueError):
        run(
            paths,
            rings,
            [2021],
            search=no_search,
            load=grid_load,
            out=paths.offset_vegetation_trend,
        )
    with pytest.raises(ValueError):
        run(paths, rings, [2021], search=no_search, load=grid_load)
    with pytest.raises(ValueError):
        run(
            paths,
            sites,
            [2021],
            search=no_search,
            load=grid_load,
            out=paths.offset_ring_vegetation_trend,
        )
    assert _stamp(paths.offset_vegetation_trend) == before
