from __future__ import annotations

import csv
import functools
import re
import threading
import tracemalloc
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import dask.array as da
import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import pytest
import rasterio
import shapely
import xarray as xr
from odc.geo.geobox import GeoBox
from odc.geo.xr import xr_coords, xr_zeros
from pystac.extensions.projection import ProjectionExtension
from rasterio.transform import from_origin
from shapely.geometry import MultiPolygon, Polygon, box, mapping
from shapely.geometry.base import BaseGeometry

from accu_tracker import budget, load, s2_trend
from accu_tracker.boundaries import curate
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from tests.fixture_root import VEGETATION_CSV, build_fixture_root, write_vegetation_parquet

# 1 km square near Perth in EPSG:3577; 100 x 100 cells at 10 m.
BBOX_3577 = (-1_500_000.0, -3_500_000.0, -1_499_000.0, -3_499_000.0)
X0, Y0 = BBOX_3577[0], BBOX_3577[1]
POOLING_COLUMNS = ("extent", "load_units", "valid_pixels")


def _grid(epsg: int = 3577) -> GeoBox:
    return GeoBox.from_bbox(BBOX_3577, crs=f"EPSG:{epsg}", resolution=10)


def make_dataset(n_time: int = 4, epsg: int = 3577) -> xr.Dataset:
    """What geoframe.dea.load_ard returns: scaled NBART bands on the 3577 grid."""
    times = pd.to_datetime([f"2021-08-{day:02d}" for day in range(1, n_time + 1)])
    template = xr_zeros(_grid(epsg), dtype="float32").expand_dims(time=times)
    red = np.full(template.shape, 0.1, dtype="float32")
    nir = np.full(template.shape, 0.4, dtype="float32")
    nir[2:, :, 50:] = np.nan  # right half: only two clear observations
    ds = xr.Dataset({"nbart_red": template.copy(data=red), "nbart_nir_1": template.copy(data=nir)})
    ds.attrs.update(
        {"geoframe:scaled": "true", "geoframe:item_ids": "a,b,c,d", "geoframe:crs": f"EPSG:{epsg}"}
    )
    return ds


def _item(day: int) -> pystac.Item:
    return pystac.Item(
        id=f"item-{day}",
        geometry=None,
        bbox=None,
        datetime=datetime(2021, 8, day, 2, 0, tzinfo=UTC),
        properties={},
    )


def test_ndvi_requires_a_scaled_dataset() -> None:
    ds = make_dataset()
    index = s2_trend.ndvi(ds)
    assert index.name == "ndvi"
    assert float(index.isel(time=0, y=0, x=0)) == pytest.approx(0.6)
    assert index.odc.geobox.crs.epsg == 3577
    ds.attrs.pop("geoframe:scaled")
    with pytest.raises(ValueError, match="masked and scaled"):
        s2_trend.ndvi(ds)


def test_annual_median_drops_pixels_with_too_few_observations() -> None:
    median = s2_trend.annual_median(s2_trend.ndvi(make_dataset()))
    assert median.dims == ("y", "x")
    assert float(median.isel(y=0, x=0)) == pytest.approx(0.6)
    assert np.isnan(float(median.isel(y=0, x=99)))
    relaxed = s2_trend.annual_median(s2_trend.ndvi(make_dataset()), min_clear_obs=2)
    assert float(relaxed.isel(y=0, x=99)) == pytest.approx(0.6)


def test_zonal_stats_on_the_raster_grid() -> None:
    median = s2_trend.annual_median(s2_trend.ndvi(make_dataset()))
    whole = s2_trend.zonal_stats(median, box(*BBOX_3577), 3577)
    assert whole.pixel_count == 10_000
    assert whole.valid_fraction == pytest.approx(0.5)
    assert whole.ndvi_median == pytest.approx(0.6)
    left = box(BBOX_3577[0], BBOX_3577[1], BBOX_3577[0] + 500, BBOX_3577[3])
    half = s2_trend.zonal_stats(median, left, 3577)
    assert half.pixel_count == 5_000
    assert half.valid_fraction == pytest.approx(1.0)
    assert (whole.valid_pixels, half.valid_pixels) == (5_000, 5_000)
    outside = s2_trend.zonal_stats(median, box(0, 0, 100, 100), 3577)
    assert outside.pixel_count == 0 and outside.ndvi_median is None


def test_zonal_stats_rejects_a_grid_that_is_not_3577() -> None:
    median = s2_trend.annual_median(s2_trend.ndvi(make_dataset(epsg=3857)))
    with pytest.raises(ValueError, match="expected EPSG:3577"):
        s2_trend.zonal_stats(median, box(*BBOX_3577), 3857)


def _project() -> s2_trend.Project:
    geometry = gpd.GeoSeries([box(*BBOX_3577)], crs=3577).to_crs(epsg=7844).iloc[0]
    return s2_trend.Project(
        project_id="TEST000001",
        method_family="environmental plantings",
        registration_year=2018,
        area_ha=100.0,
        geometry=geometry,
    )


def test_project_year_searches_loads_and_summarises() -> None:
    calls: dict[str, object] = {}

    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        calls["search"] = {"collections": collections, "bbox": bbox, "datetime": datetime, **kwargs}
        return pystac.ItemCollection([_item(1), _item(6)])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        calls["load"] = {"items": items, "bands": bands, **kwargs}
        return make_dataset()

    row = s2_trend.project_year(_project(), 2021, search=fake_search, load=fake_load)
    search = calls["search"]
    assert isinstance(search, dict)
    assert search["datetime"] == "2021-08-01/2021-10-31"
    assert search["max_cloud_cover"] == s2_trend.MAX_CLOUD_COVER
    assert 115.0 < search["bbox"][0] < 116.5  # lon/lat bbox for STAC
    load = calls["load"]
    assert isinstance(load, dict)
    assert load["crs"] == "EPSG:3577"
    assert load["resolution"] == 10
    assert tuple(load["bands"]) == s2_trend.BANDS
    assert row.project_id == "TEST000001"
    assert row.year == 2021
    assert row.observation_count == 4
    assert row.item_ids == "a,b,c,d"
    assert row.crs == "EPSG:3577"
    assert row.pixel_count >= 9_900
    assert row.ndvi_median == pytest.approx(0.6)
    assert (row.extent, row.load_units) == ("project_area", 1)
    assert row.valid_pixels == round(row.valid_fraction * row.pixel_count)
    assert (row.window_start.isoformat(), row.window_end.isoformat()) == (
        "2021-08-01",
        "2021-10-31",
    )


def test_project_year_with_no_items_writes_an_empty_row() -> None:
    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        return pystac.ItemCollection([])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("load must not be called when the search is empty")

    row = s2_trend.project_year(_project(), 2019, search=fake_search, load=fake_load)
    assert row.observation_count == 0
    assert row.ndvi_median is None and row.pixel_count == 0


def test_run_appends_and_resumes(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()

    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        return pystac.ItemCollection([_item(1)])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        return make_dataset()

    project = _project()
    first = s2_trend.run(paths, [project], [2020, 2021], search=fake_search, load=fake_load)
    assert first == 2
    second = s2_trend.run(paths, [project], [2020, 2021, 2022], search=fake_search, load=fake_load)
    assert second == 1
    table = pd.read_parquet(paths.vegetation_trend)
    assert sorted(table["year"].tolist()) == [2020, 2021, 2022]
    assert table["ndvi_median"].dtype == "float64"
    assert str(table["window_start"].iloc[0]) == "2020-08-01"


def test_stratified_sample_is_deterministic_and_spreads_over_strata() -> None:
    projects = [
        s2_trend.Project(f"P{i}", family, year, 10.0, box(0, 0, 1, 1))
        for i, (family, year) in enumerate(
            [
                ("environmental plantings", 2015),
                ("environmental plantings", 2015),
                ("environmental plantings", 2019),
                ("plantation forestry", 2015),
                ("plantation forestry", 2019),
                ("plantation forestry", 2019),
            ]
        )
    ]
    sample = s2_trend.stratified_sample(projects, 3)
    assert len(sample) == 3
    assert len({(p.method_family, p.registration_year) for p in sample}) == 3
    assert sample == s2_trend.stratified_sample(projects, 3)
    assert len(s2_trend.stratified_sample(projects, 10)) == 6


def test_load_subset_reads_the_warehouse_and_the_geoparquet(warehouse: Paths) -> None:
    projects = s2_trend.load_subset(warehouse)
    assert [p.project_id for p in projects] == [
        "EOP100754",
        "ERF101309",
        "ERF101339",
        "ERF101365",
        "ERF101373",
    ]
    assert {p.method_family for p in projects} <= {"environmental plantings", "plantation forestry"}
    assert all(p.geometry_crs == 7844 and p.area_ha > 0 for p in projects)
    assert all(isinstance(p.registration_year, int) for p in projects)
    assert s2_trend.load_subset(warehouse, states=("Queensland",)) == []


def _project_3577(project_id: str, geometry: BaseGeometry) -> s2_trend.Project:
    """A project whose geometry is given in EPSG:3577 and stored in EPSG:7844."""
    stored = gpd.GeoSeries([geometry], crs=3577).to_crs(epsg=7844).iloc[0]
    return s2_trend.Project(project_id, "environmental plantings", 2018, 10.0, stored)


def _graded_dataset() -> xr.Dataset:
    """``make_dataset`` with NIR graded over x and y, so median, mean and fraction all vary."""
    ds = make_dataset()
    nir = ds["nbart_nir_1"].values
    grade = (
        np.linspace(0.2, 0.6, ds.sizes["x"], dtype="float32")[None, None, :]
        + np.linspace(0.0, 0.1, ds.sizes["y"], dtype="float32")[None, :, None]
    )
    ds["nbart_nir_1"] = ds["nbart_nir_1"].copy(data=np.where(np.isnan(nir), np.nan, grade))
    return ds


# An irregular single parcel across both halves of the make_dataset grid.
SINGLE_PARCEL = Polygon(
    [(X0 + 100, Y0 + 100), (X0 + 900, Y0 + 150), (X0 + 700, Y0 + 800), (X0 + 200, Y0 + 600)]
)


@pytest.mark.parametrize("found", [True, False], ids=["items", "no-items"])
def test_pooled_path_matches_project_year_for_a_single_parcel(found: bool) -> None:
    ds = _graded_dataset()

    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        return pystac.ItemCollection([_item(1), _item(6)] if found else [])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        return ds

    project = _project_3577("TEST000002", SINGLE_PARCEL)
    assert len(s2_trend.project_load_units(project)) == 1
    stamp = datetime(2026, 11, 3, tzinfo=UTC)
    pooled = s2_trend.pooled_project_year(
        project, 2021, search=fake_search, load=fake_load, run_at=stamp
    )
    if not found:
        # project_year reports an empty row; the pooled path records a failed unit-year.
        assert pooled.status == "failed"
        assert pooled.failure is not None and pooled.failure.endswith("=no_items")
        assert pooled.ndvi_median is None and pooled.pixel_count == 0
        return
    reference = s2_trend.project_year(
        project, 2021, search=fake_search, load=fake_load, run_at=stamp
    )
    assert pooled == reference  # ndvi_median, ndvi_mean, valid_fraction, pixel_count and the rest
    assert reference.valid_fraction is not None
    assert 0.0 < reference.valid_fraction < 1.0
    assert reference.ndvi_median != reference.ndvi_mean


def _two_unit_dataset() -> xr.Dataset:
    """4 km x 1 km at 10 m: NDVI 0.2 west of X0 + 2000 m, 0.8 east of it, on every date."""
    grid = GeoBox.from_bbox((X0, Y0, X0 + 4_000, Y0 + 1_000), crs="EPSG:3577", resolution=10)
    times = pd.to_datetime([f"2021-08-{day:02d}" for day in range(1, 5)])
    template = xr_zeros(grid, dtype="float32").expand_dims(time=times)
    red = np.full(template.shape, 0.1, dtype="float32")
    nir = np.full(template.shape, 0.15, dtype="float32")  # (0.15 - 0.1) / 0.25 = 0.2
    nir[:, :, template.coords["x"].values > X0 + 2_000] = 0.9  # (0.9 - 0.1) / 1.0 = 0.8
    ds = xr.Dataset({"nbart_red": template.copy(data=red), "nbart_nir_1": template.copy(data=nir)})
    ds.attrs.update(
        {"geoframe:scaled": "true", "geoframe:item_ids": "a,b", "geoframe:crs": "EPSG:3577"}
    )
    return ds


# Two parcels 3.2 km apart, so they form two load units: 400 pixels at NDVI 0.2 and
# 100 pixels at NDVI 0.8. Pooled median 0.2; median of the unit medians 0.5.
UNIT_A = box(X0 + 100, Y0 + 100, X0 + 300, Y0 + 300)
UNIT_B = box(X0 + 3_500, Y0 + 500, X0 + 3_600, Y0 + 600)


def test_pooled_median_is_over_pixels_not_unit_medians() -> None:
    ds = _two_unit_dataset()
    loads: list[tuple[float, float, float, float]] = []

    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        return pystac.ItemCollection([_item(1)])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        loads.append(tuple(kwargs["bbox"]))
        return ds

    project = _project_3577("TEST000003", MultiPolygon([UNIT_A, UNIT_B]))
    units = s2_trend.project_load_units(project)
    assert len(units) == 2
    row = s2_trend.pooled_project_year(project, 2021, search=fake_search, load=fake_load)
    assert len(loads) == 2 and loads[0] != loads[1]  # one load per unit, on its own bbox
    assert loads[0][2] < loads[1][0]  # the west unit's box ends before the east unit's starts
    assert (row.load_units, row.pixel_count, row.valid_pixels) == (2, 500, 500)
    low = (0.15 - 0.1) / (0.15 + 0.1)
    high = (0.9 - 0.1) / (0.9 + 0.1)
    assert row.ndvi_median == pytest.approx(low, abs=1e-6)
    assert row.ndvi_median != pytest.approx((low + high) / 2, abs=1e-3)
    assert row.ndvi_mean == pytest.approx((400 * low + 100 * high) / 500, abs=1e-6)
    assert row.observation_count == 4
    assert row.item_ids == "a,b"


def test_pooled_rejects_a_unit_of_another_project() -> None:
    other = s2_trend.project_load_units(_project_3577("OTHER", UNIT_A))
    with pytest.raises(ValueError, match="OTHER"):
        s2_trend.pooled_project_year(_project_3577("TEST000003", UNIT_B), 2021, units=other)


def test_trend_row_and_run_output_carry_the_pooling_columns(tmp_path: Path) -> None:
    names = [field.name for field in fields(s2_trend.TrendRow)]
    assert set(POOLING_COLUMNS) <= set(names)
    assert list(s2_trend.TREND_COLUMNS) == names
    paths = Paths(root=tmp_path)
    paths.ensure_layout()

    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        return pystac.ItemCollection([_item(1)])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        return _two_unit_dataset()

    project = _project_3577("TEST000003", MultiPolygon([UNIT_A, UNIT_B]))
    assert s2_trend.run(paths, [project], [2021], search=fake_search, load=fake_load) == 1
    table = pd.read_parquet(paths.vegetation_trend)
    assert list(table.columns) == names
    assert table[list(POOLING_COLUMNS)].to_dict("records") == [
        {"extent": "project_area", "load_units": 2, "valid_pixels": 500}
    ]
    assert table["load_units"].dtype == "int64" and table["valid_pixels"].dtype == "int64"


@pytest.mark.parametrize("legacy", ["old-run", "fixture"])
def test_run_resumes_on_a_results_file_without_the_pooling_columns(
    tmp_path: Path, legacy: str
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()

    def fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        return pystac.ItemCollection([_item(1)])

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        return make_dataset()

    if legacy == "old-run":
        # A file as run wrote it before pooling: this run's output minus the new columns.
        s2_trend.run(paths, [_project()], [2020], search=fake_search, load=fake_load)
        pd.read_parquet(paths.vegetation_trend).drop(columns=list(POOLING_COLUMNS)).to_parquet(
            paths.vegetation_trend, index=False
        )
    else:
        write_vegetation_parquet(paths.vegetation_trend)  # the committed fixture, 54 rows
    old = pd.read_parquet(paths.vegetation_trend)
    assert not set(POOLING_COLUMNS) & set(old.columns)
    written = s2_trend.run(paths, [_project()], [2020, 2021], search=fake_search, load=fake_load)
    assert written == (1 if legacy == "old-run" else 2)
    table = pd.read_parquet(paths.vegetation_trend)
    assert len(table) == len(old) + written
    assert list(table.columns) == list(s2_trend.TREND_COLUMNS)
    assert table[list(POOLING_COLUMNS)].notna().all().all()
    upgraded = table.iloc[: len(old)]
    assert (upgraded["extent"] == "project_area").all()
    assert (upgraded["load_units"] == 1).all()
    expected = (old["valid_fraction"] * old["pixel_count"]).round().astype("int64")
    assert upgraded["valid_pixels"].tolist() == expected.tolist()
    assert table["valid_pixels"].dtype == "int64"


CEA_PROJECT = "EOP100754"
OTHER_PROJECTS = ["ERF101309", "ERF101339", "ERF101365", "ERF101373"]


def _boundary_geometries(paths: Paths) -> dict[str, BaseGeometry]:
    latest = sorted((paths.raw / "boundaries").iterdir())[-1].name
    frame = gpd.read_parquet(paths.boundaries_parquet(latest))
    return dict(zip(frame["project_id"], frame.geometry, strict=True))


def test_load_subset_uses_cea_geometry_where_one_exists(cea_paths: Paths) -> None:
    by_id = {p.project_id: p for p in s2_trend.load_subset(cea_paths)}
    assert sorted(by_id) == [CEA_PROJECT, *OTHER_PROJECTS]
    cea = gpd.read_parquet(cea_paths.cea_parquet).sort_values("feature_index")
    assert len(cea) == 2
    assert by_id[CEA_PROJECT].extent == "cea"
    assert by_id[CEA_PROJECT].geometry_crs == 7844
    assert by_id[CEA_PROJECT].geometry.equals(shapely.union_all(list(cea.geometry)))
    boundaries = _boundary_geometries(cea_paths)
    assert not by_id[CEA_PROJECT].geometry.equals(boundaries[CEA_PROJECT])
    for project_id in OTHER_PROJECTS:
        assert by_id[project_id].extent == "project_area"
        assert by_id[project_id].geometry.equals(boundaries[project_id])


def test_load_subset_without_a_cea_file_is_all_project_area(warehouse: Paths) -> None:
    assert not warehouse.cea_parquet.exists()
    projects = s2_trend.load_subset(warehouse)
    assert [p.extent for p in projects] == ["project_area"] * 5
    boundaries = _boundary_geometries(warehouse)
    assert all(p.geometry.equals(boundaries[p.project_id]) for p in projects)


def test_project_load_units_follow_the_extent_geometry(cea_paths: Paths, warehouse: Paths) -> None:
    cea_project = next(p for p in s2_trend.load_subset(cea_paths) if p.project_id == CEA_PROJECT)
    units = s2_trend.project_load_units(cea_project)
    assert len(units) == 2
    extent = gpd.GeoSeries([cea_project.geometry], crs=7844).to_crs(epsg=3577).iloc[0]
    for unit in units:
        geometry = gpd.GeoSeries([unit.geometry], crs=unit.crs_epsg).to_crs(epsg=3577).iloc[0]
        assert extent.buffer(1).contains(geometry)
    parcel_project = next(p for p in s2_trend.load_subset(warehouse) if p.project_id == CEA_PROJECT)
    assert len(s2_trend.project_load_units(parcel_project)) == 6


def _fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
    return pystac.ItemCollection([_item(1)])


def _fake_two_unit_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
    return _two_unit_dataset()


def test_rows_carry_the_projects_extent() -> None:
    geometry = MultiPolygon([UNIT_A, UNIT_B])
    default = _project_3577("TEST000004", geometry)
    assert default.extent == "project_area"
    cea = replace(default, extent=s2_trend.EXTENT_CEA)
    for project in (default, cea):
        for fn in (s2_trend.pooled_project_year, s2_trend.project_year):
            row = fn(project, 2021, search=_fake_search, load=_fake_two_unit_load)
            assert row.extent == project.extent
    empty = pystac.ItemCollection([])
    row = s2_trend.project_year(cea, 2021, search=lambda *a, **k: empty, load=_fake_two_unit_load)
    assert row.extent == "cea"


def test_the_extent_geometry_is_what_is_masked() -> None:
    parcels = _project_3577("TEST000004", MultiPolygon([UNIT_A, UNIT_B]))
    cea = replace(_project_3577("TEST000004", UNIT_A), extent=s2_trend.EXTENT_CEA)
    cea_row = s2_trend.pooled_project_year(cea, 2021, search=_fake_search, load=_fake_two_unit_load)
    parcel_row = s2_trend.pooled_project_year(
        parcels, 2021, search=_fake_search, load=_fake_two_unit_load
    )
    assert cea_row.pixel_count == 400
    assert parcel_row.pixel_count == 500


def test_run_recomputes_a_project_whose_extent_changed(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    geometry = MultiPolygon([UNIT_A, UNIT_B])
    other = _project_3577("TEST000005", geometry)
    project = _project_3577("TEST000004", geometry)
    years = [2020, 2021]
    s2_trend.run(paths, [other, project], years, search=_fake_search, load=_fake_two_unit_load)
    before = pd.read_parquet(paths.vegetation_trend)
    assert set(before["extent"]) == {"project_area"} and len(before) == 4

    unchanged = s2_trend.run(paths, [project], years, search=_fake_search, load=_fake_two_unit_load)
    assert unchanged == 0

    cea = replace(_project_3577("TEST000004", UNIT_A), extent=s2_trend.EXTENT_CEA)
    assert s2_trend.run(paths, [cea], years, search=_fake_search, load=_fake_two_unit_load) == 2
    table = pd.read_parquet(paths.vegetation_trend)
    mine = table[table["project_id"] == "TEST000004"]
    assert sorted(mine["year"]) == years
    assert set(mine["extent"]) == {"cea"} and set(mine["pixel_count"]) == {400}
    theirs = table[table["project_id"] == "TEST000005"]
    assert set(theirs["extent"]) == {"project_area"} and len(theirs) == 2
    pd.testing.assert_frame_equal(
        theirs.reset_index(drop=True),
        before[before["project_id"] == "TEST000005"].reset_index(drop=True),
    )
    assert not table.duplicated(["project_id", "year"]).any()

    # A rerun at the same extent resumes: nothing to write.
    assert s2_trend.run(paths, [cea], years, search=_fake_search, load=_fake_two_unit_load) == 0


# --- failed unit-years -------------------------------------------------------------------

TWO_UNITS = MultiPolygon([UNIT_A, UNIT_B])


def _unit_ids(project: s2_trend.Project) -> list[str]:
    return ["+".join(unit.parcel_ids) for unit in s2_trend.project_load_units(project)]


def _east_lon(project: s2_trend.Project) -> float:
    return float(gpd.GeoSeries([UNIT_B], crs=3577).to_crs(epsg=4326).total_bounds[0])


class Fakes:
    """Search and load fakes that count calls and fail on chosen (year, unit) pairs."""

    def __init__(
        self,
        project: s2_trend.Project,
        *,
        load_fails: set[int] = frozenset(),  # type: ignore[assignment]
        no_items: set[int] = frozenset(),  # type: ignore[assignment]
        dataset: xr.Dataset | None = None,
    ) -> None:
        self.east = _east_lon(project)
        self.load_fails = load_fails
        self.no_items = no_items
        self.dataset = dataset
        self.loads = 0
        self.year = 0

    def search(self, collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
        self.year = int(datetime[:4])
        east = bbox[0] >= self.east - 1e-6
        if east and self.year in self.no_items:
            return pystac.ItemCollection([])
        return pystac.ItemCollection([_item(1)])

    def load(self, items, bands, **kwargs):  # type: ignore[no-untyped-def]
        self.loads += 1
        if kwargs["bbox"][0] >= self.east - 1e-6 and self.year in self.load_fails:
            raise RuntimeError("boom")
        return self.dataset if self.dataset is not None else _two_unit_dataset()


def _results_paths(tmp_path: Path) -> Paths:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    return paths


def test_a_failing_load_gives_a_failed_row_naming_the_unit() -> None:
    project = _project_3577("TEST000006", TWO_UNITS)
    fakes = Fakes(project, load_fails={2021})
    row = s2_trend.pooled_project_year(project, 2021, search=fakes.search, load=fakes.load)
    assert row.status == "failed"
    assert row.failure == f"{_unit_ids(project)[1]}=RuntimeError"
    assert row.ndvi_median is None and row.ndvi_mean is None and row.valid_fraction is None
    assert (row.pixel_count, row.valid_pixels, row.observation_count, row.item_ids) == (0, 0, 0, "")
    assert (row.load_units, row.crs, row.extent) == (2, "EPSG:3577", "project_area")
    assert (str(row.window_start), str(row.window_end)) == ("2021-08-01", "2021-10-31")


def test_the_first_failing_unit_stops_the_project_year() -> None:
    project = _project_3577("TEST000006", TWO_UNITS)
    first_fails = Fakes(project, load_fails={2021})
    first_fails.east = -1e9  # every unit counts as "east", so the first unit fails
    row = s2_trend.pooled_project_year(
        project, 2021, search=first_fails.search, load=first_fails.load
    )
    assert row.failure == f"{_unit_ids(project)[0]}=RuntimeError"
    assert first_fails.loads == 1  # the second unit was never loaded


def test_no_items_for_a_unit_fails_it_without_loading() -> None:
    project = _project_3577("TEST000006", TWO_UNITS)
    fakes = Fakes(project, no_items={2021})
    row = s2_trend.pooled_project_year(project, 2021, search=fakes.search, load=fakes.load)
    assert row.status == "failed"
    assert row.failure == f"{_unit_ids(project)[1]}=no_items"
    assert fakes.loads == 1  # only the first unit, which had items

    nothing = pystac.ItemCollection([])
    calls: list[object] = []

    def load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(items)
        return _two_unit_dataset()

    row = s2_trend.pooled_project_year(project, 2021, search=lambda *a, **k: nothing, load=load)
    assert row.failure == f"{_unit_ids(project)[0]}=no_items"
    assert calls == []


def test_an_all_nan_load_fails_with_no_valid_pixels() -> None:
    project = _project_3577("TEST000006", TWO_UNITS)
    ds = _two_unit_dataset()
    ds["nbart_nir_1"] = ds["nbart_nir_1"].copy(data=np.full(ds["nbart_nir_1"].shape, np.nan))
    fakes = Fakes(project, dataset=ds)
    row = s2_trend.pooled_project_year(project, 2021, search=fakes.search, load=fakes.load)
    assert row.status == "failed"
    ids = _unit_ids(project)
    assert row.failure == ";".join(f"{unit_id}=no_valid_pixels" for unit_id in ids)
    assert row.ndvi_median is None and row.valid_pixels == 0


def test_run_continues_past_a_failed_project_year(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    bad = _project_3577("TEST000007", TWO_UNITS)
    good = _project_3577("TEST000008", TWO_UNITS)
    fakes = Fakes(bad, load_fails={2020})
    written = s2_trend.run(paths, [bad], [2020, 2021], search=fakes.search, load=fakes.load)
    assert written == 2
    written = s2_trend.run(paths, [good], [2021], search=fakes.search, load=fakes.load)
    assert written == 1
    table = pd.read_parquet(paths.vegetation_trend).set_index(["project_id", "year"])
    assert table.loc[("TEST000007", 2020), "status"] == "failed"
    assert table.loc[("TEST000007", 2021), "status"] == "ok"
    assert table.loc[("TEST000008", 2021), "status"] == "ok"
    failed = table.loc[("TEST000007", 2020)]
    assert pd.isna(failed["ndvi_median"]) and pd.isna(failed["ndvi_mean"])
    assert failed["failure"] == f"{_unit_ids(bad)[1]}=RuntimeError"
    assert pd.isna(table.loc[("TEST000007", 2021), "failure"])
    assert table["valid_fraction"].dtype == "float64"


def test_a_failed_year_does_not_stop_the_next_project_in_the_same_call(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    first = _project_3577("TEST000007", TWO_UNITS)
    second = _project_3577("TEST000008", TWO_UNITS)
    fakes = Fakes(first, load_fails={2020})
    written = s2_trend.run(paths, [first, second], [2020], search=fakes.search, load=fakes.load)
    assert written == 2  # both fail on 2020 in this fake, and both are written
    table = pd.read_parquet(paths.vegetation_trend)
    assert sorted(table["project_id"]) == ["TEST000007", "TEST000008"]
    assert set(table["status"]) == {"failed"}
    fakes.load_fails = set()
    third = _project_3577("TEST000009", TWO_UNITS)
    assert s2_trend.run(paths, [third], [2020], search=fakes.search, load=fakes.load) == 1
    assert (
        pd.read_parquet(paths.vegetation_trend).set_index("project_id").loc["TEST000009", "status"]
        == "ok"
    )


def _tear_parquet_writes(monkeypatch: pytest.MonkeyPatch, *, pass_first: int = 0) -> None:
    """Make ``DataFrame.to_parquet`` leave a torn file and raise, after ``pass_first`` calls."""
    real = pd.DataFrame.to_parquet
    calls = {"n": 0}

    def torn(self, path, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] <= pass_first:
            return real(self, path, *args, **kwargs)
        Path(path).write_bytes(b"PAR1-truncated")
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", torn)


def test_a_failed_parquet_write_leaves_the_previous_results_file_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _results_paths(tmp_path)
    first = _project_3577("TEST000011", TWO_UNITS)
    second = _project_3577("TEST000012", TWO_UNITS)
    fakes = Fakes(first)
    s2_trend.run(paths, [first], [2020], search=fakes.search, load=fakes.load)
    before = paths.vegetation_trend.read_bytes()
    _tear_parquet_writes(monkeypatch)
    with pytest.raises(OSError, match="disk full"):
        s2_trend.run(paths, [second], [2020], search=fakes.search, load=fakes.load)
    assert paths.vegetation_trend.read_bytes() == before
    assert pd.read_parquet(paths.vegetation_trend)["project_id"].tolist() == ["TEST000011"]


def test_no_temp_file_remains_after_a_good_run_or_a_torn_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _results_paths(tmp_path)
    first = _project_3577("TEST000011", TWO_UNITS)
    second = _project_3577("TEST000012", TWO_UNITS)
    fakes = Fakes(first)
    s2_trend.run(paths, [first], [2020], search=fakes.search, load=fakes.load)
    assert {p.name for p in paths.curated.iterdir()} == {"vegetation_trend.parquet"}
    _tear_parquet_writes(monkeypatch)
    with pytest.raises(OSError, match="disk full"):
        s2_trend.run(paths, [second], [2020], search=fakes.search, load=fakes.load)
    assert {p.name for p in paths.curated.iterdir()} == {"vegetation_trend.parquet"}


def test_resume_after_a_torn_write_loads_only_the_pending_project_years(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p1 = _project_3577("TEST000011", TWO_UNITS)
    p2 = _project_3577("TEST000012", TWO_UNITS)
    baseline = Fakes(p2)
    s2_trend.run(
        _results_paths(tmp_path / "baseline"),
        [p2],
        [2020],
        search=baseline.search,
        load=baseline.load,
    )
    paths = _results_paths(tmp_path / "torn")
    interrupted = Fakes(p1)
    with monkeypatch.context() as patch:
        _tear_parquet_writes(patch, pass_first=1)
        with pytest.raises(OSError, match="disk full"):
            s2_trend.run(paths, [p1, p2], [2020], search=interrupted.search, load=interrupted.load)
    resumed = Fakes(p1)
    written = s2_trend.run(paths, [p1, p2], [2020], search=resumed.search, load=resumed.load)
    assert written == 1
    assert resumed.loads == baseline.loads
    table = pd.read_parquet(paths.vegetation_trend)
    assert sorted(table["project_id"]) == ["TEST000011", "TEST000012"]


def test_a_stale_temp_file_is_neither_read_nor_a_problem(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000011", TWO_UNITS)
    fakes = Fakes(project)
    stale = s2_trend._temp_path(paths.vegetation_trend)
    stale.write_bytes(b"garbage from a killed run")
    assert s2_trend.run(paths, [project], [2020], search=fakes.search, load=fakes.load) == 1
    table = pd.read_parquet(paths.vegetation_trend)
    assert table["project_id"].tolist() == ["TEST000011"]
    assert table["year"].tolist() == [2020]
    assert not stale.exists()


def test_a_stale_temp_file_beside_a_real_results_file_resumes_from_the_real_file(
    tmp_path: Path,
) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000011", TWO_UNITS)
    fakes = Fakes(project)
    s2_trend.run(paths, [project], [2020], search=fakes.search, load=fakes.load)
    stale = s2_trend._temp_path(paths.vegetation_trend)
    stale.write_bytes(b"garbage from a killed run")
    again = Fakes(project)
    written = s2_trend.run(paths, [project], [2020, 2021], search=again.search, load=again.load)
    assert written == 1
    baseline = Fakes(project)
    s2_trend.run(
        _results_paths(tmp_path / "baseline"),
        [project],
        [2021],
        search=baseline.search,
        load=baseline.load,
    )
    assert again.loads == baseline.loads
    assert sorted(pd.read_parquet(paths.vegetation_trend)["year"]) == [2020, 2021]
    assert not stale.exists()


def test_the_temp_file_is_a_sibling_and_the_swap_is_os_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _results_paths(tmp_path)
    out = paths.vegetation_trend
    temp = s2_trend._temp_path(out)
    assert temp.parent == out.parent
    assert temp.name != out.name
    calls: list[tuple[Path, Path]] = []
    real_replace = s2_trend.os.replace

    def recorder(src, dst):  # type: ignore[no-untyped-def]
        calls.append((Path(src), Path(dst)))
        return real_replace(src, dst)

    monkeypatch.setattr(s2_trend.os, "replace", recorder)
    project = _project_3577("TEST000011", TWO_UNITS)
    fakes = Fakes(project)
    s2_trend.run(paths, [project], [2020], search=fakes.search, load=fakes.load)
    assert calls == [(temp, out)]


def _mixed_run(paths: Paths) -> tuple[Fakes, list[s2_trend.Project]]:
    projects = [
        _project_3577("TEST000010", TWO_UNITS),
        _project_3577("TEST000011", TWO_UNITS),
    ]
    fakes = Fakes(projects[0], load_fails={2020}, no_items={2021})
    s2_trend.run(paths, projects, [2020, 2021, 2022], search=fakes.search, load=fakes.load)
    return fakes, projects


def test_a_normal_rerun_skips_ok_and_failed_project_years(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes, projects = _mixed_run(paths)
    table = pd.read_parquet(paths.vegetation_trend)
    assert (table["status"] == "failed").sum() == 4  # 2020 and 2021 fail for both projects
    fakes.loads = 0
    again = s2_trend.run(paths, projects, [2020, 2021, 2022], search=fakes.search, load=fakes.load)
    assert again == 0 and fakes.loads == 0


def test_retry_failed_reruns_only_failed_rows_and_replaces_them(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    _, projects = _mixed_run(paths)
    before = pd.read_parquet(paths.vegetation_trend)
    healed = Fakes(projects[0])
    written = s2_trend.run(
        paths,
        projects,
        [2020, 2021, 2022],
        search=healed.search,
        load=healed.load,
        retry_failed=True,
    )
    assert written == 4
    assert healed.loads == 4 * 2  # four project-years, two units each
    after = pd.read_parquet(paths.vegetation_trend)
    assert len(after) == len(before)
    assert not after.duplicated(["project_id", "year"]).any()
    assert set(after["status"]) == {"ok"}
    assert after["failure"].isna().all()
    assert after["ndvi_median"].notna().all()
    key = ["project_id", "year"]
    kept = before[before["status"] == "ok"].merge(after, on=key, suffixes=("_b", "_a"))
    assert len(kept) == 2 and (kept["run_at_b"] == kept["run_at_a"]).all()


def test_retry_failed_with_nothing_failed_loads_nothing(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project)
    s2_trend.run(paths, [project], [2020, 2021], search=fakes.search, load=fakes.load)
    fakes.loads = 0
    again = s2_trend.run(
        paths, [project], [2020, 2021], search=fakes.search, load=fakes.load, retry_failed=True
    )
    assert again == 0 and fakes.loads == 0


def test_retry_failed_honours_the_requested_years(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    broken = Fakes(project, load_fails={2020, 2021})
    s2_trend.run(paths, [project], [2020, 2021], search=broken.search, load=broken.load)
    healed = Fakes(project)
    written = s2_trend.run(
        paths, [project], [2021], search=healed.search, load=healed.load, retry_failed=True
    )
    assert written == 1 and healed.loads == 2
    table = pd.read_parquet(paths.vegetation_trend).set_index("year")
    assert table.loc[2021, "status"] == "ok" and table.loc[2020, "status"] == "failed"


def test_retry_failed_leaves_rows_at_another_extent_untouched(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    other = _project_3577("TEST000011", TWO_UNITS)
    broken = Fakes(project, load_fails={2020})
    years = [2020, 2021]
    s2_trend.run(paths, [project, other], years, search=broken.search, load=broken.load)
    before = pd.read_parquet(paths.vegetation_trend)
    assert (before["status"] == "failed").sum() == 2

    cea = replace(_project_3577("TEST000010", UNIT_A), extent=s2_trend.EXTENT_CEA)
    healed = Fakes(project)
    written = s2_trend.run(
        paths, [cea, other], years, search=healed.search, load=healed.load, retry_failed=True
    )
    # The stale-extent project is skipped; the other project's failed 2020 row is retried.
    assert written == 1
    after = pd.read_parquet(paths.vegetation_trend)
    assert len(after) == len(before)
    assert not after.duplicated(["project_id", "year"]).any()
    mine_before = before[before["project_id"] == "TEST000010"].reset_index(drop=True)
    mine_after = after[after["project_id"] == "TEST000010"].reset_index(drop=True)
    pd.testing.assert_frame_equal(mine_after, mine_before)
    assert set(mine_after["extent"]) == {"project_area"}
    theirs = after[after["project_id"] == "TEST000011"].set_index("year")
    assert set(theirs["status"]) == {"ok"}

    # A normal run then moves the project to the new extent.
    assert s2_trend.run(paths, [cea], years, search=healed.search, load=healed.load) == 2
    moved = pd.read_parquet(paths.vegetation_trend)
    assert set(moved[moved["project_id"] == "TEST000010"]["extent"]) == {"cea"}


def test_retry_failed_does_not_run_years_with_no_row(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    broken = Fakes(project, load_fails={2020})
    s2_trend.run(paths, [project], [2020], search=broken.search, load=broken.load)
    healed = Fakes(project)
    written = s2_trend.run(
        paths, [project], [2020, 2021], search=healed.search, load=healed.load, retry_failed=True
    )
    assert written == 1
    assert sorted(pd.read_parquet(paths.vegetation_trend)["year"]) == [2020]


def test_the_run_prints_failure_counts_by_error_class(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project, load_fails={2020}, no_items={2021})
    s2_trend.run(paths, [project], [2020, 2021, 2022], search=fakes.search, load=fakes.load)
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[-1] == "failed project-years: 2 (RuntimeError=1, no_items=1)"


def test_the_run_prints_zero_failures_for_a_clean_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project)
    s2_trend.run(paths, [project], [2020], search=fakes.search, load=fakes.load)
    assert capsys.readouterr().out.strip().splitlines()[-1] == "failed project-years: 0"
    s2_trend.run(paths, [project], [2020], search=fakes.search, load=fakes.load)
    assert capsys.readouterr().out.strip().splitlines()[-1] == "failed project-years: 0"


def test_a_class_repeated_within_a_row_counts_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    ds = _two_unit_dataset()
    ds["nbart_nir_1"] = ds["nbart_nir_1"].copy(data=np.full(ds["nbart_nir_1"].shape, np.nan))
    fakes = Fakes(project, dataset=ds)
    s2_trend.run(paths, [project], [2020], search=fakes.search, load=fakes.load)
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "failed project-years: 1 (no_valid_pixels=1)"
    )


def test_failure_classes_parses_the_failure_string() -> None:
    assert s2_trend.failure_classes(None) == []
    assert s2_trend.failure_classes("") == []
    assert s2_trend.failure_classes("EOP1:0003=RuntimeError") == ["RuntimeError"]
    assert s2_trend.failure_classes("A:0001+A:0002=no_items;A:0003=ValueError") == [
        "no_items",
        "ValueError",
    ]


def test_trend_row_ends_with_status_and_failure() -> None:
    names = [field.name for field in fields(s2_trend.TrendRow)]
    assert names[-2:] == ["status", "failure"]
    assert list(s2_trend.TREND_COLUMNS) == names


def test_run_output_has_status_and_failure_columns(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project)
    s2_trend.run(paths, [project], [2021], search=fakes.search, load=fakes.load)
    table = pd.read_parquet(paths.vegetation_trend)
    assert list(table.columns)[-2:] == ["status", "failure"]
    assert table["status"].tolist() == ["ok"] and table["failure"].isna().all()


def test_legacy_files_resume_with_status_ok(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    write_vegetation_parquet(paths.vegetation_trend)
    legacy = pd.read_parquet(paths.vegetation_trend)
    assert "status" not in legacy.columns
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project, load_fails={2021})
    s2_trend.run(paths, [project], [2020, 2021], search=fakes.search, load=fakes.load)
    table = pd.read_parquet(paths.vegetation_trend)
    assert table["status"].notna().all()
    assert (table.iloc[: len(legacy)]["status"] == "ok").all()
    assert table.iloc[len(legacy) :]["status"].tolist() == ["ok", "failed"]


def test_load_all_gives_every_row_a_status(tmp_path: Path) -> None:
    root = build_fixture_root(tmp_path / "data")
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project, load_fails={2021})
    s2_trend.run(paths, [project], [2020, 2021], search=fakes.search, load=fakes.load)
    assert load_all(paths)["vegetation_trend"] == 54 + 2
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.sql(
            "select status, count(*), count(failure) from raw.vegetation_trend "
            "group by status order by status"
        ).fetchall()
    finally:
        con.close()
    assert rows == [("failed", 1, 1), ("ok", 55, 0)]


def _s2_run_args(warehouse: Paths, *extra: str) -> list[str]:
    return [
        "--data-root", str(warehouse.root), "s2", "run", *extra,
        "--only", "EOP100754", "--cap-gb", "1000",
    ]  # fmt: skip


def test_cli_retry_failed_passes_the_flag_to_the_runner(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen.update(kwargs)
        return 3

    monkeypatch.setattr(s2_trend, "run", fake_run)
    assert main(_s2_run_args(warehouse, "--yes", "--retry-failed")) == 0
    assert seen["retry_failed"] is True
    assert isinstance(seen["metering"], s2_trend.Metering)


def test_cli_without_retry_failed_passes_no_retry_keyword(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {"called": False}

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen["called"] = True
        seen["kwargs"] = kwargs
        return 3

    monkeypatch.setattr(s2_trend, "run", fake_run)
    assert main(_s2_run_args(warehouse, "--yes")) == 0
    assert seen["called"] is True
    assert isinstance(seen["kwargs"], dict)
    assert set(seen["kwargs"]) == {"metering", "threads", "memory"}


def test_cli_retry_failed_still_needs_yes(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_run(*args: object, **kwargs: object) -> int:
        raise AssertionError("the runner must not start without --yes")

    monkeypatch.setattr(s2_trend, "run", fail_run)
    assert main(_s2_run_args(warehouse, "--retry-failed")) == 2
    assert "refusing to download without --yes" in capsys.readouterr().err


def test_cli_retry_failed_is_a_run_only_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as helped:
        main(["s2", "run", "--help"])
    assert helped.value.code == 0
    assert "--retry-failed" in capsys.readouterr().out
    with pytest.raises(SystemExit) as rejected:
        main(["s2", "estimate", "--retry-failed"])
    assert rejected.value.code == 2


def _legacy_file_with_a_null_median(paths: Paths, project_id: str) -> None:
    """A results file from before failures were recorded, with one null-median year (2020)."""
    write_vegetation_parquet(paths.vegetation_trend)
    table = pd.read_parquet(paths.vegetation_trend)
    rows = table[table["project_id"] == "ERF101365"].copy()
    rows["project_id"] = project_id
    rows = rows[rows["year"].isin([2020, 2021])]
    no_pixels = rows["year"] == 2020
    rows.loc[no_pixels, ["ndvi_median", "ndvi_mean"]] = float("nan")
    rows.loc[no_pixels, "valid_fraction"] = 0.0
    assert not {"status", "failure", "extent"} & set(rows.columns)
    rows.to_parquet(paths.vegetation_trend, index=False)


def test_a_legacy_row_with_a_null_median_reads_as_failed() -> None:
    legacy = pd.read_csv(VEGETATION_CSV).head(2)
    legacy["ndvi_median"] = [float("nan"), 0.3]
    filled = s2_trend.with_trend_defaults(legacy)
    assert filled["status"].tolist() == ["failed", "ok"]
    assert filled["failure"].tolist() == ["legacy=no_valid_pixels", None]
    assert s2_trend.failure_classes(filled["failure"].iloc[0]) == ["no_valid_pixels"]


def test_load_marks_a_legacy_null_median_row_failed(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    _legacy_file_with_a_null_median(paths, "TEST000010")
    con = load.connect(paths)
    try:
        load.load_vegetation_trend(con, paths)
        rows = con.sql(
            "select year, status, failure from raw.vegetation_trend order by year"
        ).fetchall()
    finally:
        con.close()
    assert rows == [(2020, "failed", "legacy=no_valid_pixels"), (2021, "ok", None)]


def test_retry_failed_reruns_a_legacy_null_median_row(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    _legacy_file_with_a_null_median(paths, "TEST000010")
    project = _project_3577("TEST000010", TWO_UNITS)
    fakes = Fakes(project)
    written = s2_trend.run(
        paths, [project], [2020, 2021], search=fakes.search, load=fakes.load, retry_failed=True
    )
    assert written == 1
    assert fakes.loads == 2  # only 2020, two units
    table = pd.read_parquet(paths.vegetation_trend).sort_values("year")
    assert table["year"].tolist() == [2020, 2021]
    assert table["status"].tolist() == ["ok", "ok"]
    assert table["ndvi_median"].notna().all() and table["failure"].isna().all()


# --- network bytes and COG block size ---

LOOP_X0 = -1_500_000.0
LOOP_TOP = -3_494_880.0
LOOP_PX = 512  # 10 m pixels: the grid spans 5120 m and its bottom is -3_500_000
PROXY_VARIABLES = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "http_proxy",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
    "GDAL_HTTP_PROXY",
)


def test_network_bytes_sums_downloaded_bytes_over_methods() -> None:
    stats = (
        '{"methods": {"GET": {"count": 1, "downloaded_bytes": 540672},'
        ' "HEAD": {"count": 1, "downloaded_bytes": 0}},'
        ' "handlers": {"vsicurl": {"methods": {"GET": {"count": 1,'
        ' "downloaded_bytes": 540672}}}}}'
    )
    assert s2_trend.network_bytes(stats) == 540672
    assert s2_trend.network_bytes("") == 0
    assert s2_trend.network_bytes("{}") == 0


def _write_cog(path: Path, data: np.ndarray, *, size: tuple[int, int], origin: tuple[float, float]):
    height, width = size
    with rasterio.open(
        path,
        "w",
        driver="COG",
        width=width,
        height=height,
        count=1,
        dtype=data.dtype,
        crs="EPSG:3577",
        transform=from_origin(origin[0], origin[1], 10, 10),
        BLOCKSIZE=256,
        COMPRESS="NONE",
    ) as dst:
        dst.write(data, 1)


def _dea_item(base: str, item_id: str, when: datetime, geometry: dict, bbox: list[float]):
    item = pystac.Item(
        id=item_id,
        geometry=geometry,
        bbox=bbox,
        datetime=when,
        properties={},
        collection="ga_s2am_ard_3",
    )
    for key, name, dtype, nodata in (
        ("nbart_red", "red.tif", "int16", -999),
        ("nbart_nir_1", "nir.tif", "int16", -999),
        ("oa_fmask", "fmask.tif", "uint8", 0),
    ):
        item.add_asset(
            key,
            pystac.Asset(
                href=f"{base}/{name}",
                media_type="image/tiff; application=geotiff; profile=cloud-optimized",
                roles=["data"],
                extra_fields={"raster:bands": [{"data_type": dtype, "nodata": nodata}]},
            ),
        )
    projection = ProjectionExtension.ext(item, add_if_missing=True)
    projection.epsg = 3577
    projection.shape = [LOOP_PX, LOOP_PX]
    projection.transform = [10, 0, LOOP_X0, 0, -10, LOOP_TOP, 0, 0, 1]
    return item


class _RangeHandler(SimpleHTTPRequestHandler):
    sent: list[int] = []

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_HEAD(self) -> None:
        target = Path(self.translate_path(self.path))
        if not target.is_file():
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(target.stat().st_size))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()

    def do_GET(self) -> None:
        target = Path(self.translate_path(self.path))
        if not target.is_file():
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = target.read_bytes()
        requested = self.headers.get("Range")
        if requested and requested.startswith("bytes="):
            first_text, _, last_text = requested[len("bytes=") :].partition("-")
            first = int(first_text)
            last = min(int(last_text), len(data) - 1) if last_text else len(data) - 1
            body = data[first : last + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {first}-{last}/{len(data)}")
        else:
            body = data
            self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self.sent.append(len(body))  # before the body, so the count is complete on return
        self.wfile.write(body)


@dataclass
class Loopback:
    items: pystac.ItemCollection
    sent: list[int]
    project: s2_trend.Project


@pytest.fixture
def loopback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Loopback]:
    """Three DEA-shaped COG items served over 127.0.0.1 only, proxies cleared for the test."""
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    cogs = tmp_path / "cogs"
    cogs.mkdir()
    shape = (LOOP_PX, LOOP_PX)
    origin = (LOOP_X0, LOOP_TOP)
    _write_cog(cogs / "red.tif", np.full(shape, 1000, dtype="int16"), size=shape, origin=origin)
    _write_cog(cogs / "nir.tif", np.full(shape, 4000, dtype="int16"), size=shape, origin=origin)
    _write_cog(cogs / "fmask.tif", np.full(shape, 1, dtype="uint8"), size=shape, origin=origin)
    sent: list[int] = []
    handler = type("_Handler", (_RangeHandler,), {"sent": sent})
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(handler, directory=str(cogs)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        extent = gpd.GeoSeries(
            [box(LOOP_X0, LOOP_TOP - 5120, LOOP_X0 + 5120, LOOP_TOP)], crs=3577
        ).to_crs(4326)
        geometry = mapping(extent.iloc[0])
        bbox = [float(v) for v in extent.total_bounds]
        items = pystac.ItemCollection(
            [
                _dea_item(
                    base,
                    f"loop-{day}",
                    datetime(2021, 8, day, 2, 0, tzinfo=UTC),
                    geometry,
                    bbox,
                )
                for day in (1, 6, 11)
            ]
        )
        parcel = gpd.GeoSeries(
            [box(LOOP_X0 + 100, LOOP_TOP - 1100, LOOP_X0 + 1100, LOOP_TOP - 100)], crs=3577
        ).to_crs(7844)
        project = s2_trend.Project(
            "LOOP000001", "environmental plantings", 2018, 100.0, parcel.iloc[0]
        )
        yield Loopback(items, sent, project)
    finally:
        server.shutdown()
        server.server_close()


def test_read_cog_block_size_reads_the_band_header(tmp_path: Path) -> None:
    path = tmp_path / "red.tif"
    _write_cog(path, np.zeros((300, 600), dtype="int16"), size=(300, 600), origin=(0.0, 0.0))
    item = pystac.Item(
        id="x",
        geometry=None,
        bbox=None,
        datetime=datetime(2021, 8, 1, tzinfo=UTC),
        properties={},
    )
    item.add_asset("nbart_red", pystac.Asset(href=str(path)))
    assert s2_trend.read_cog_block_size(item) == (256, 256)
    with pytest.raises(KeyError):
        s2_trend.read_cog_block_size(item, band="nbart_nir_1")


def test_gdal_network_counter_sees_load_ard_reads_over_loopback(loopback: Loopback) -> None:
    """The counter sees the reads odc-stac makes through rasterio, equal to what the server sent.

    The planner measured 16,384 B for the header probe and 409,600 B for the load (425,984 B
    in all); the exact numbers depend on GDAL, so only equality with the server is asserted.
    """
    counter = s2_trend.gdal_network_counter()
    assert counter() == 0
    assert s2_trend.read_cog_block_size(loopback.items.items[0]) == (256, 256)
    row = s2_trend.pooled_project_year(
        loopback.project, 2021, search=lambda *args, **kwargs: loopback.items
    )
    assert row.status == "ok"
    assert row.ndvi_median == pytest.approx(0.6, abs=1e-6)
    assert row.valid_pixels == 10_000
    measured = counter()
    assert measured == sum(loopback.sent)
    assert measured > 0
    assert counter() == measured


# --- measured bytes beside the estimate ---

LOAD_BYTES = 3_000_000


class _ByteFakes:
    """Search, load and byte counter fakes: each load adds ``LOAD_BYTES`` to the counter."""

    def __init__(self) -> None:
        self.total = 0

    def counter(self) -> int:
        return self.total

    def search(self, *args: object, **kwargs: object) -> pystac.ItemCollection:
        return pystac.ItemCollection([_item(1)])

    def load(self, *args: object, **kwargs: object) -> xr.Dataset:
        self.total += LOAD_BYTES
        return _two_unit_dataset()


def _estimated(project: s2_trend.Project, years: int) -> int:
    units = s2_trend.project_load_units(project)
    return budget.project_bytes(units, block_px=512, years=years, observations=25)[
        project.project_id
    ]


def _byte_projects() -> tuple[s2_trend.Project, s2_trend.Project]:
    two = _project_3577("TEST000021", MultiPolygon([UNIT_A, UNIT_B]))
    one = _project_3577("TEST000022", UNIT_A)
    return two, one


def _read_report(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def test_run_prints_estimated_measured_and_ratio_per_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    two, one = _byte_projects()
    fakes = _ByteFakes()
    report = tmp_path / "reports" / "bytes.csv"
    s2_trend.run(
        paths,
        [two, one],
        [2021, 2022],
        search=fakes.search,
        load=fakes.load,
        metering=s2_trend.Metering(fakes.counter, lambda item: (512, 512), report),
    )
    rows = [
        budget.MeasuredBytes("TEST000021", 2, _estimated(two, 2), 4 * LOAD_BYTES),
        budget.MeasuredBytes("TEST000022", 2, _estimated(one, 2), 2 * LOAD_BYTES),
    ]
    lines = capsys.readouterr().out.splitlines()
    assert rows[0].line() in lines
    assert rows[1].line() in lines
    assert budget.measured_total_line(rows) in lines
    written = _read_report(report)
    assert [(r["project_id"], int(r["measured_bytes"])) for r in written] == [
        ("TEST000021", 4 * LOAD_BYTES),
        ("TEST000022", 2 * LOAD_BYTES),
    ]


def test_run_reads_the_block_size_of_the_first_item_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    two, one = _byte_projects()
    fakes = _ByteFakes()
    seen: list[str] = []

    def reader(item: pystac.Item) -> tuple[int, int]:
        seen.append(item.id)
        return (512, 512)

    s2_trend.run(
        paths,
        [two, one],
        [2021, 2022],
        search=fakes.search,
        load=fakes.load,
        metering=s2_trend.Metering(fakes.counter, reader, tmp_path / "reports" / "bytes.csv"),
    )
    assert seen == ["item-1"]
    block_lines = [
        line for line in capsys.readouterr().out.splitlines()
        if line.startswith("block size: configured 512 px")
    ]  # fmt: skip
    assert len(block_lines) == 1
    assert block_lines[0].endswith("match")


def test_a_block_size_reader_error_does_not_fail_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    two, _ = _byte_projects()
    fakes = _ByteFakes()

    def reader(item: pystac.Item) -> tuple[int, int]:
        raise RuntimeError("no header")

    s2_trend.run(
        paths,
        [two],
        [2021, 2022],
        search=fakes.search,
        load=fakes.load,
        metering=s2_trend.Metering(fakes.counter, reader, tmp_path / "reports" / "bytes.csv"),
    )
    table = pd.read_parquet(paths.vegetation_trend)
    assert set(table["status"]) == {"ok"}
    assert "not read (RuntimeError: no header)" in capsys.readouterr().out


def test_run_reports_an_unread_block_size_when_no_search_finds_items(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    two, _ = _byte_projects()
    fakes = _ByteFakes()
    report = tmp_path / "reports" / "bytes.csv"
    s2_trend.run(
        paths,
        [two],
        [2021],
        search=lambda *args, **kwargs: pystac.ItemCollection([]),
        load=fakes.load,
        metering=s2_trend.Metering(fakes.counter, lambda item: (512, 512), report),
    )
    assert "not read (no search returned items)" in capsys.readouterr().out
    written = _read_report(report)
    assert [int(r["measured_bytes"]) for r in written] == [0]


def test_a_resumed_project_is_estimated_for_its_pending_years_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    two, one = _byte_projects()
    fakes = _ByteFakes()

    def metering(name: str) -> s2_trend.Metering:
        return s2_trend.Metering(
            fakes.counter, lambda item: (512, 512), tmp_path / "reports" / name
        )

    run = functools.partial(s2_trend.run, paths, search=fakes.search, load=fakes.load)
    run([two], [2021], metering=metering("first.csv"))
    run([two, one], [2021, 2022], metering=metering("second.csv"))
    second = _read_report(tmp_path / "reports" / "second.csv")
    assert [(r["project_id"], int(r["years"])) for r in second] == [
        ("TEST000021", 1),
        ("TEST000022", 2),
    ]
    assert int(second[0]["estimated_bytes"]) == _estimated(two, 1)
    capsys.readouterr()
    run([two, one], [2021, 2022], metering=metering("third.csv"))
    assert "total: 0 projects" in capsys.readouterr().out
    third = (tmp_path / "reports" / "third.csv").read_text().splitlines()
    assert third == [",".join(budget.MEASURED_COLUMNS)]


def test_run_without_metering_prints_no_byte_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    two, _ = _byte_projects()
    fakes = _ByteFakes()
    s2_trend.run(paths, [two], [2021], search=fakes.search, load=fakes.load)
    out = capsys.readouterr().out
    assert "measured" not in out
    assert "block size" not in out
    assert not list(paths.reports.glob("*.csv"))


def test_run_measures_the_bytes_the_server_sent(
    loopback: Loopback, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: the counter sees the reads odc-stac makes through rasterio."""
    paths = Paths(root=tmp_path / "root")
    report = paths.reports / "bytes.csv"
    s2_trend.run(
        paths,
        [loopback.project],
        [2021],
        search=lambda *args, **kwargs: loopback.items,
        metering=s2_trend.Metering(
            s2_trend.gdal_network_counter(),
            s2_trend.read_cog_block_size,
            report,
            block_px=256,
        ),
    )
    written = _read_report(report)
    assert len(written) == 1
    assert int(written[0]["measured_bytes"]) == sum(loopback.sent) > 0
    assert set(pd.read_parquet(paths.vegetation_trend)["status"]) == {"ok"}
    assert "first item COG 256x256 px, match" in capsys.readouterr().out


def _cli_byte_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *extra: str
) -> tuple[list[s2_trend.Project], _ByteFakes]:
    two, one = _byte_projects()
    projects = [two, one, _project_3577("TEST000023", UNIT_B)]
    fakes = _ByteFakes()
    real_run = s2_trend.run
    monkeypatch.setattr(s2_trend, "load_subset", lambda paths: projects)
    monkeypatch.setattr(
        s2_trend, "run", functools.partial(real_run, search=fakes.search, load=fakes.load)
    )
    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: fakes.counter)
    monkeypatch.setattr(s2_trend, "read_cog_block_size", lambda item: (1024, 1024))
    argv = ["--data-root", str(tmp_path), "s2", "run", "--yes", "--sample", "2"]
    assert main([*argv, "--years", "2021", "2022", *extra]) == 0
    return projects, fakes


def _cli_expected(projects: list[s2_trend.Project]) -> list[budget.MeasuredBytes]:
    return [
        budget.MeasuredBytes(
            p.project_id,
            2,
            _estimated(p, 2),
            len(s2_trend.project_load_units(p)) * 2 * LOAD_BYTES,
        )
        for p in s2_trend.stratified_sample(projects, 2)
    ]


def test_cli_s2_run_sample_prints_estimated_measured_and_ratio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    projects, _ = _cli_byte_run(tmp_path, monkeypatch)
    rows = _cli_expected(projects)
    lines = capsys.readouterr().out.splitlines()
    for row in rows:
        assert row.line() in lines
    assert budget.measured_total_line(rows) in lines


def test_cli_s2_run_flags_a_block_size_mismatch_on_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _cli_byte_run(tmp_path, monkeypatch, "--block-size", "512")
    flagged = [line for line in capsys.readouterr().out.splitlines() if "MISMATCH" in line]
    assert len(flagged) == 1
    assert "configured 512 px" in flagged[0]
    assert "1024x1024" in flagged[0]


def test_cli_s2_run_writes_the_byte_report_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    projects, _ = _cli_byte_run(tmp_path, monkeypatch)
    files = list((tmp_path / "reports").glob("s2_bytes_*.csv"))
    assert len(files) == 1
    assert re.fullmatch(r"s2_bytes_\d{8}T\d{6}Z\.csv", files[0].name)
    written = _read_report(files[0])
    sampled = s2_trend.stratified_sample(projects, 2)
    assert [r["project_id"] for r in written] == [p.project_id for p in sampled]
    for row, project in zip(written, sampled, strict=True):
        assert (
            int(row["measured_bytes"]) == len(s2_trend.project_load_units(project)) * 2 * LOAD_BYTES
        )
        assert int(row["estimated_bytes"]) == _estimated(project, 2)


def test_cli_s2_run_meters_with_the_configured_block_size_and_observations(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen.update(kwargs)
        return 0

    monkeypatch.setattr(s2_trend, "run", fake_run)
    argv = _s2_run_args(warehouse, "--yes", "--block-size", "256", "--observations", "30")
    assert main(argv) == 0
    metering = seen["metering"]
    assert isinstance(metering, s2_trend.Metering)
    assert metering.block_px == 256
    assert metering.observations == 30
    assert metering.report.parent == warehouse.reports


def test_cli_s2_estimate_and_a_refused_run_never_start_the_counter(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_counter() -> s2_trend.ByteCounter:
        raise AssertionError("the byte counter must not start")

    monkeypatch.setattr(s2_trend, "gdal_network_counter", fail_counter)
    base = ["--data-root", str(warehouse.root), "s2"]
    assert main([*base, "estimate", "--only", "EOP100754"]) == 0
    assert main([*base, "run", "--only", "EOP100754"]) == 2


# --- the cap on measured bytes ---


class _CapFakes(_ByteFakes):
    """``_ByteFakes`` with a chosen load size that also records each loaded (side, year)."""

    def __init__(self, load_bytes: int = LOAD_BYTES) -> None:
        super().__init__()
        self.load_bytes = load_bytes
        self.east = _east_lon(_project_3577("TEST000030", UNIT_B))
        self.current: tuple[str, int] = ("", 0)
        self.loaded: list[tuple[str, int]] = []

    def search(self, *args: object, **kwargs: object) -> pystac.ItemCollection:
        bbox, when = args[1], args[2]
        assert isinstance(bbox, tuple) and isinstance(when, str)
        self.current = ("east" if bbox[0] >= self.east - 1e-6 else "west", int(when[:4]))
        return super().search(*args, **kwargs)

    def load(self, *args: object, **kwargs: object) -> xr.Dataset:
        self.loaded.append(self.current)
        self.total += self.load_bytes
        return _two_unit_dataset()

    def metering(self, report: Path, cap_bytes: int | None) -> s2_trend.Metering:
        return s2_trend.Metering(self.counter, lambda item: (512, 512), report, cap_bytes=cap_bytes)


# One load unit each, so one load per project-year; the fake tells them apart by longitude.
WEST = _project_3577("TEST000031", UNIT_A)
EAST = _project_3577("TEST000032", UNIT_B)
CAP_YEARS = [2020, 2021, 2022]


def _capped_run(
    paths: Paths,
    fakes: _CapFakes,
    *,
    cap_bytes: int | None,
    projects: Sequence[s2_trend.Project] = (WEST, EAST),
    years: Sequence[int] = CAP_YEARS,
    report: str = "bytes.csv",
    retry_failed: bool = False,
) -> int:
    return s2_trend.run(
        paths,
        projects,
        years,
        search=fakes.search,
        load=fakes.load,
        retry_failed=retry_failed,
        metering=fakes.metering(paths.reports / report, cap_bytes),
    )


def _capped_stop(paths: Paths, fakes: _CapFakes, **kwargs: Any) -> s2_trend.CapReached:
    with pytest.raises(s2_trend.CapReached) as stopped:
        _capped_run(paths, fakes, **kwargs)
    return stopped.value


def _result_keys(paths: Paths) -> list[tuple[str, int]]:
    table = pd.read_parquet(paths.vegetation_trend)
    return sorted(zip(table["project_id"], table["year"].astype(int), strict=True))


def test_run_stops_before_the_next_project_year_when_the_cap_is_reached(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes = _CapFakes()
    stop = _capped_stop(paths, fakes, cap_bytes=2 * LOAD_BYTES)
    assert fakes.loaded == [("west", 2020), ("west", 2021)]
    assert stop.measured_bytes == 2 * LOAD_BYTES
    assert stop.cap_bytes == 2 * LOAD_BYTES
    assert stop.written == 2
    assert stop.not_started == 4  # 2022 of the partly finished project, three years of the next


def test_one_byte_under_the_cap_starts_the_next_project_year(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes = _CapFakes()
    stop = _capped_stop(paths, fakes, cap_bytes=2 * LOAD_BYTES + 1)
    assert len(fakes.loaded) == 3  # the third project-year in flight finishes: the overshoot
    assert stop.measured_bytes == 3 * LOAD_BYTES


def test_a_project_year_in_flight_finishes_all_its_units(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes = _CapFakes()
    two_units = _project_3577("TEST000033", TWO_UNITS)
    stop = _capped_stop(paths, fakes, cap_bytes=LOAD_BYTES, projects=[two_units])
    assert fakes.loaded == [("west", 2020), ("east", 2020)]
    assert stop.measured_bytes == 2 * LOAD_BYTES
    assert stop.not_started == 2
    row = pd.read_parquet(paths.vegetation_trend).iloc[0]
    assert row["status"] == "ok" and row["load_units"] == 2


def test_a_cap_stop_keeps_the_years_of_the_partly_finished_project(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    _capped_stop(paths, _CapFakes(), cap_bytes=2 * LOAD_BYTES)
    assert _result_keys(paths) == [("TEST000031", 2020), ("TEST000031", 2021)]


def test_a_rerun_after_a_cap_stop_loads_only_what_is_not_finished(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes = _CapFakes()
    _capped_stop(paths, fakes, cap_bytes=2 * LOAD_BYTES)
    before = pd.read_parquet(paths.vegetation_trend).set_index(["project_id", "year"])["run_at"]
    fakes.loaded = []
    written = _capped_run(paths, fakes, cap_bytes=100 * LOAD_BYTES, report="second.csv")
    assert written == 4
    assert fakes.loaded == [("west", 2022), ("east", 2020), ("east", 2021), ("east", 2022)]
    after = pd.read_parquet(paths.vegetation_trend).set_index(["project_id", "year"])["run_at"]
    assert len(after) == 6 and after.index.is_unique
    assert (after.loc[before.index] == before).all()


def test_a_rerun_starts_a_fresh_count(tmp_path: Path) -> None:
    """The counter is cumulative in this fake, so only a baseline per run lets the rerun load."""
    paths = _results_paths(tmp_path)
    fakes = _CapFakes()
    _capped_stop(paths, fakes, cap_bytes=2 * LOAD_BYTES)
    fakes.loaded = []
    stop = _capped_stop(paths, fakes, cap_bytes=2 * LOAD_BYTES, report="second.csv")
    assert fakes.loaded == [("west", 2022), ("east", 2020)]
    assert stop.measured_bytes == 2 * LOAD_BYTES
    assert stop.not_started == 2


def test_a_cap_stop_writes_the_report_with_the_years_finished(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _results_paths(tmp_path)
    _capped_stop(paths, _CapFakes(), cap_bytes=2 * LOAD_BYTES)
    row = budget.MeasuredBytes("TEST000031", 2, _estimated(WEST, 2), 2 * LOAD_BYTES)
    written = _read_report(paths.reports / "bytes.csv")
    assert [
        (r["project_id"], int(r["years"]), int(r["estimated_bytes"]), int(r["measured_bytes"]))
        for r in written
    ] == [("TEST000031", 2, row.estimated_bytes, 2 * LOAD_BYTES)]
    lines = capsys.readouterr().out.splitlines()
    assert row.line() in lines
    assert budget.measured_total_line([row]) in lines
    assert f"measured bytes report: {paths.reports / 'bytes.csv'}" in lines
    assert "failed project-years: 0" in lines


def test_a_cap_reached_at_a_project_boundary_leaves_the_next_project_alone(
    tmp_path: Path,
) -> None:
    """The next project is not started, so it gets no report row and keeps its stale rows."""
    paths = _results_paths(tmp_path)
    old = replace(EAST, extent=s2_trend.EXTENT_CEA)
    bootstrap = _CapFakes()
    _capped_run(paths, bootstrap, cap_bytes=None, projects=[old], years=[2020])
    fakes = _CapFakes()
    stop = _capped_stop(paths, fakes, cap_bytes=3 * LOAD_BYTES, projects=[WEST, EAST])
    assert fakes.loaded == [("west", 2020), ("west", 2021), ("west", 2022)]
    assert stop.not_started == 3
    assert [r["project_id"] for r in _read_report(paths.reports / "bytes.csv")] == ["TEST000031"]
    table = pd.read_parquet(paths.vegetation_trend)
    kept = table[table["project_id"] == "TEST000032"]
    assert kept["extent"].tolist() == [s2_trend.EXTENT_CEA]


def test_a_cap_reached_by_the_last_project_year_is_not_a_stop(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes = _CapFakes()
    written = _capped_run(paths, fakes, cap_bytes=6 * LOAD_BYTES)
    assert written == 6 and len(fakes.loaded) == 6


def test_a_run_under_the_cap_writes_the_same_rows_as_an_uncapped_run(tmp_path: Path) -> None:
    capped_paths = _results_paths(tmp_path / "capped")
    plain_paths = _results_paths(tmp_path / "plain")
    capped = _capped_run(capped_paths, _CapFakes(), cap_bytes=100 * LOAD_BYTES)
    fakes = _CapFakes()
    plain = s2_trend.run(plain_paths, [WEST, EAST], CAP_YEARS, search=fakes.search, load=fakes.load)
    assert capped == plain == 6
    pd.testing.assert_frame_equal(
        pd.read_parquet(capped_paths.vegetation_trend).drop(columns="run_at"),
        pd.read_parquet(plain_paths.vegetation_trend).drop(columns="run_at"),
    )


def test_a_metering_without_a_cap_never_stops(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    fakes = _CapFakes(load_bytes=10**15)
    assert _capped_run(paths, fakes, cap_bytes=None) == 6


def test_retry_failed_obeys_the_cap_and_keeps_the_unfinished_failed_rows(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    broken = Fakes(EAST, load_fails=set(CAP_YEARS))
    s2_trend.run(paths, [EAST], CAP_YEARS, search=broken.search, load=broken.load)
    fakes = _CapFakes()
    stop = _capped_stop(paths, fakes, cap_bytes=LOAD_BYTES, projects=[EAST], retry_failed=True)
    assert fakes.loaded == [("east", 2020)]
    assert stop.not_started == 2
    table = pd.read_parquet(paths.vegetation_trend).set_index("year").sort_index()
    assert table["status"].to_dict() == {2020: "ok", 2021: "failed", 2022: "failed"}
    fakes.loaded = []
    written = _capped_run(
        paths, fakes, cap_bytes=None, projects=[EAST], retry_failed=True, report="second.csv"
    )
    assert written == 2
    assert fakes.loaded == [("east", 2021), ("east", 2022)]
    assert set(pd.read_parquet(paths.vegetation_trend)["status"]) == {"ok"}


def test_not_started_leaves_out_a_project_a_retry_would_skip(tmp_path: Path) -> None:
    paths = _results_paths(tmp_path)
    moved = _project_3577("TEST000034", UNIT_B)
    broken = Fakes(EAST, load_fails=set(CAP_YEARS))
    s2_trend.run(paths, [EAST, moved], CAP_YEARS, search=broken.search, load=broken.load)
    fakes = _CapFakes()
    stop = _capped_stop(
        paths,
        fakes,
        cap_bytes=LOAD_BYTES,
        projects=[EAST, replace(moved, extent=s2_trend.EXTENT_CEA)],
        retry_failed=True,
    )
    assert fakes.loaded == [("east", 2020)]
    assert stop.not_started == 2  # the moved project's three failed rows are not pending


def _cli_capped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, load_bytes: int
) -> tuple[int, _CapFakes]:
    fakes = _CapFakes(load_bytes)
    real_run = s2_trend.run
    monkeypatch.setattr(s2_trend, "load_subset", lambda paths: [WEST, EAST])
    monkeypatch.setattr(
        s2_trend, "run", functools.partial(real_run, search=fakes.search, load=fakes.load)
    )
    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: fakes.counter)
    monkeypatch.setattr(s2_trend, "read_cog_block_size", lambda item: (512, 512))
    argv = ["--data-root", str(tmp_path), "s2", "run", "--yes", "--full", "--years", "2021", "2022"]
    return main([*argv, "--cap-gb", "1"]), fakes


def test_cli_s2_run_exits_3_at_the_cap_and_prints_the_measured_bytes_and_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, fakes = _cli_capped(tmp_path, monkeypatch, load_bytes=1024**3)
    assert code == 3
    assert fakes.loaded == [("west", 2021)]
    captured = capsys.readouterr()
    assert "wrote 1 project-year rows" in captured.out
    assert "total: 1 projects" in captured.out
    assert (
        "stopped: measured 1.0 GiB reached the cap of 1.0 GiB; 3 project-years not started"
        in captured.err
    )
    files = list((tmp_path / "reports").glob("s2_bytes_*.csv"))
    assert len(files) == 1
    assert [r["project_id"] for r in _read_report(files[0])] == ["TEST000031"]
    assert _result_keys(Paths(root=tmp_path)) == [("TEST000031", 2021)]


def test_cli_s2_run_under_the_cap_exits_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, fakes = _cli_capped(tmp_path, monkeypatch, load_bytes=LOAD_BYTES)
    assert code == 0
    assert len(fakes.loaded) == 4
    captured = capsys.readouterr()
    assert "wrote 4 project-year rows" in captured.out
    assert "stopped" not in captured.err
    assert _result_keys(Paths(root=tmp_path)) == [
        ("TEST000031", 2021),
        ("TEST000031", 2022),
        ("TEST000032", 2021),
        ("TEST000032", 2022),
    ]


@pytest.mark.parametrize("extra", [(), ("--retry-failed",)], ids=["normal", "retry-failed"])
def test_cli_s2_run_exits_3_on_either_runner_call(
    warehouse: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: tuple[str, ...],
) -> None:
    def stopping_run(*args: object, **kwargs: object) -> int:
        raise s2_trend.CapReached(5 * 1024**3, 1000 * 1024**3, 7, 2)

    monkeypatch.setattr(s2_trend, "run", stopping_run)
    assert main(_s2_run_args(warehouse, "--yes", *extra)) == 3
    assert "7 project-years not started" in capsys.readouterr().err


def test_cli_s2_run_passes_the_cap_the_estimate_used(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run(
        paths: Paths, projects: Sequence[s2_trend.Project], years: Sequence[int], **kwargs: object
    ) -> int:
        seen.update(kwargs)
        return 0

    monkeypatch.setattr(s2_trend, "run", fake_run)
    assert main([*_s2_run_args(warehouse, "--yes"), "--cap-gb", "100.5"]) == 0
    metering = seen["metering"]
    assert isinstance(metering, s2_trend.Metering)
    assert metering.cap_bytes == budget.estimate([], cap_gb=100.5).cap_bytes
    assert metering.cap_bytes == int(100.5 * 1024**3)


# --- read threads (pool) -----------------------------------------------------------------


def _load_without_pool(items, bands, *, crs, resolution, bbox):  # type: ignore[no-untyped-def]
    """Explicit signature like the installed geoframe load_ard: a pool keyword is a TypeError."""
    return _two_unit_dataset()


def test_default_threads_call_load_without_a_pool_keyword(tmp_path: Path) -> None:
    project = _project_3577("TEST000004", MultiPolygon([UNIT_A, UNIT_B]))
    row = s2_trend.pooled_project_year(project, 2021, search=_fake_search, load=_load_without_pool)
    assert row.status == s2_trend.STATUS_OK
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    assert s2_trend.run(paths, [project], [2021], search=_fake_search, load=_load_without_pool) == 1
    assert set(pd.read_parquet(paths.vegetation_trend)["status"]) == {s2_trend.STATUS_OK}


def test_threads_are_passed_to_every_load_as_pool(tmp_path: Path) -> None:
    project = _project_3577("TEST000004", MultiPolygon([UNIT_A, UNIT_B]))
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    calls: list[dict[str, object]] = []

    def recording_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(kwargs)
        return _two_unit_dataset()

    years = [2020, 2021]
    units = s2_trend.project_load_units(project)
    assert len(units) == 2
    written = s2_trend.run(
        paths, [project], years, search=_fake_search, load=recording_load, threads=4
    )
    assert written == len(years)
    assert len(calls) == len(units) * len(years)
    assert all(call["pool"] == 4 for call in calls)


def test_threads_above_one_refuse_a_load_without_pool_before_any_search(tmp_path: Path) -> None:
    project = _project_3577("TEST000004", MultiPolygon([UNIT_A, UNIT_B]))
    paths = Paths(root=tmp_path)
    paths.ensure_layout()

    def forbidden_search(*args: object, **kwargs: object) -> pystac.ItemCollection:
        raise AssertionError("no search may start when the load has no pool")

    with pytest.raises(s2_trend.PoolUnsupported) as exc:
        s2_trend.run(
            paths, [project], [2021], search=forbidden_search, load=_load_without_pool, threads=2
        )
    assert "load_ard" in str(exc.value) and "pool" in str(exc.value)
    assert not paths.vegetation_trend.exists()


def test_require_pool_accepts_kwargs_and_pool_and_rejects_explicit_arguments() -> None:
    def with_kwargs(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        raise NotImplementedError

    def with_pool(items, bands, *, pool=1):  # type: ignore[no-untyped-def]
        raise NotImplementedError

    s2_trend.require_pool(with_kwargs)
    s2_trend.require_pool(with_pool)
    with pytest.raises(s2_trend.PoolUnsupported, match="pool"):
        s2_trend.require_pool(_load_without_pool)
    with pytest.raises(s2_trend.PoolUnsupported):
        s2_trend.require_pool(print)  # no inspectable signature counts as unsupported


def test_threads_below_one_are_rejected(tmp_path: Path) -> None:
    project = _project_3577("TEST000004", MultiPolygon([UNIT_A, UNIT_B]))
    with pytest.raises(ValueError, match="threads"):
        s2_trend.pooled_project_year(
            project, 2021, search=_fake_search, load=_fake_two_unit_load, threads=0
        )
    paths = Paths(root=tmp_path)
    paths.ensure_layout()
    with pytest.raises(ValueError, match="threads"):
        s2_trend.run(
            paths, [project], [2021], search=_fake_search, load=_fake_two_unit_load, threads=0
        )


# --- memory budget and chunked loads -----------------------------------------------------

CHUNK_BLOCK_PX = 16  # small COG block so tiny fixtures can be chunked on a 16-px multiple


def _tight_memory(
    project: s2_trend.Project,
    *,
    observations: int = 1,
    threads: int = 1,
    block_px: int = CHUNK_BLOCK_PX,
) -> tuple[budget.MemoryBudget, budget.UnitMemoryPlan]:
    """A budget one byte under the project's largest unit's unchunked peak, and that unit's plan.

    The plan is asserted chunked, so a change to the memory model cannot silently turn a
    chunked-path test into an unchunked one.
    """
    unit = max(s2_trend.project_load_units(project), key=lambda u: _unit_pixels(u))
    roomy = budget.MemoryBudget(limit_bytes=10**12, base_bytes=0, block_px=block_px)
    peak = budget.plan_unit(
        s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
        observations=observations,
        threads=threads,
        memory=roomy,
    ).unchunked_peak_bytes
    memory = budget.MemoryBudget(limit_bytes=peak - 1, base_bytes=0, block_px=block_px)
    plan = budget.plan_unit(
        s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
        observations=observations,
        threads=threads,
        memory=memory,
    )
    assert plan.chunked and plan.chunk_edge_px is not None
    return memory, plan


def _unit_pixels(unit: s2_trend.LoadUnit) -> int:
    roomy = budget.MemoryBudget(limit_bytes=10**12, base_bytes=0, block_px=CHUNK_BLOCK_PX)
    return budget.plan_unit(
        s2_trend.grid_bounds(unit.geometry, unit.crs_epsg), observations=1, threads=1, memory=roomy
    ).pixels


def _chunk_aware_load(calls: list[dict[str, Any]], factory: Any):  # type: ignore[no-untyped-def]
    """A fake ``load_ard``: records its keywords, returns a dask dataset when given chunks."""

    def load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(kwargs)
        ds = factory()
        chunks = kwargs.get("chunks")
        if chunks is not None:
            ds = ds.chunk({"x": chunks["x"], "y": chunks["y"]})
        return ds

    return load


def _assert_rows_equivalent(chunked: s2_trend.TrendRow, plain: s2_trend.TrendRow) -> None:
    assert chunked.status == plain.status == s2_trend.STATUS_OK
    assert chunked.pixel_count == plain.pixel_count
    assert chunked.valid_pixels == plain.valid_pixels
    for name in ("ndvi_median", "ndvi_mean", "valid_fraction"):
        assert getattr(chunked, name) == pytest.approx(getattr(plain, name), abs=1e-6)
    blank = {"ndvi_median": None, "ndvi_mean": None, "valid_fraction": None}
    assert replace(chunked, **blank) == replace(plain, **blank)


def test_units_that_fit_load_unchunked_and_keep_the_pool(tmp_path: Path) -> None:
    project = _project_3577("TEST000041", MultiPolygon([UNIT_A, UNIT_B]))
    calls: list[dict[str, Any]] = []
    load_fn = _chunk_aware_load(calls, _two_unit_dataset)
    plain = s2_trend.pooled_project_year(project, 2021, search=_fake_search, load=load_fn)
    assert plain.status == s2_trend.STATUS_OK
    assert len(calls) == 2 and all("chunks" not in call for call in calls)
    assert all("pool" not in call for call in calls)
    calls.clear()
    s2_trend.pooled_project_year(project, 2021, search=_fake_search, load=load_fn, threads=4)
    assert len(calls) == 2
    assert all("chunks" not in call and call["pool"] == 4 for call in calls)
    calls.clear()
    reference = s2_trend.project_year(project, 2021, search=_fake_search, load=load_fn)
    assert reference.status == s2_trend.STATUS_OK
    assert len(calls) == 1 and "chunks" not in calls[0] and "pool" not in calls[0]


@pytest.mark.parametrize("threads", [1, 3])
def test_over_budget_units_load_with_chunks_and_no_pool(threads: int) -> None:
    project = _project_3577("TEST000042", SINGLE_PARCEL)
    memory, plan = _tight_memory(project, threads=threads)
    edge = plan.chunk_edge_px
    calls: list[dict[str, Any]] = []
    load_fn = _chunk_aware_load(calls, _graded_dataset)
    row = s2_trend.pooled_project_year(
        project, 2021, search=_fake_search, load=load_fn, threads=threads, memory=memory
    )
    assert row.status == s2_trend.STATUS_OK
    reference = s2_trend.project_year(
        project, 2021, search=_fake_search, load=load_fn, threads=threads, memory=memory
    )
    assert reference.status == s2_trend.STATUS_OK
    assert len(calls) == 2
    for call in calls:
        assert call["chunks"] == {"x": edge, "y": edge}
        assert "pool" not in call


@pytest.mark.parametrize("threads", [1, 3])
def test_chunked_single_parcel_row_equals_the_unchunked_row(threads: int) -> None:
    project = _project_3577("TEST000043", SINGLE_PARCEL)
    memory, plan = _tight_memory(project, threads=threads)
    assert (plan.chunk_edge_px or 0) < 100  # several chunks across the 100 x 100 grid
    stamp = datetime(2026, 11, 3, tzinfo=UTC)
    load_fn = _chunk_aware_load([], _graded_dataset)
    kwargs: dict[str, Any] = {"search": _fake_search, "load": load_fn, "run_at": stamp}
    plain = s2_trend.pooled_project_year(project, 2021, **kwargs)
    chunked = s2_trend.pooled_project_year(project, 2021, threads=threads, memory=memory, **kwargs)
    _assert_rows_equivalent(chunked, plain)
    assert chunked.valid_fraction is not None and 0.0 < chunked.valid_fraction < 1.0
    # the min-clear-observation rule drops the right half (two clear observations only)
    assert chunked.valid_pixels < chunked.pixel_count
    plain_ref = s2_trend.project_year(project, 2021, **kwargs)
    chunked_ref = s2_trend.project_year(project, 2021, threads=threads, memory=memory, **kwargs)
    _assert_rows_equivalent(chunked_ref, plain_ref)
    _assert_rows_equivalent(chunked_ref, plain)


@pytest.mark.parametrize("threads", [1, 3])
def test_chunked_two_unit_row_equals_the_unchunked_row(threads: int) -> None:
    project = _project_3577("TEST000044", MultiPolygon([UNIT_A, UNIT_B]))
    # block 4 px: the 110-pixel east unit fits unchunked while the 441-pixel west unit does not
    memory, plan = _tight_memory(project, threads=threads, block_px=4)
    calls: list[dict[str, Any]] = []
    load_fn = _chunk_aware_load(calls, _two_unit_dataset)
    stamp = datetime(2026, 11, 3, tzinfo=UTC)
    kwargs: dict[str, Any] = {"search": _fake_search, "load": load_fn, "run_at": stamp}
    plain = s2_trend.pooled_project_year(project, 2021, **kwargs)
    calls.clear()
    chunked = s2_trend.pooled_project_year(project, 2021, threads=threads, memory=memory, **kwargs)
    _assert_rows_equivalent(chunked, plain)
    assert sorted("chunks" in call for call in calls) == [False, True]  # one unit of each path
    chunk_call = next(call for call in calls if "chunks" in call)
    assert chunk_call["chunks"] == {"x": plan.chunk_edge_px, "y": plan.chunk_edge_px}
    assert (chunked.pixel_count, chunked.valid_pixels) == (500, 500)


def test_inside_values_on_a_dask_array_equals_the_numpy_result() -> None:
    median = s2_trend.annual_median(s2_trend.ndvi(_graded_dataset()))
    count, values = s2_trend._inside_values(median, SINGLE_PARCEL, 3577)
    lazy = median.chunk({"x": 32, "y": 16})
    assert len(lazy.chunks[0]) > 3  # several y strips
    lazy_count, lazy_values = s2_trend._inside_values(lazy, SINGLE_PARCEL, 3577)
    assert lazy_count == count
    assert values.dtype == np.float64 and lazy_values.dtype == np.float32
    np.testing.assert_array_equal(lazy_values, values.astype("float32"))
    # a parcel that misses the grid selects nothing
    far = box(X0 + 5_000, Y0 + 5_000, X0 + 5_100, Y0 + 5_100)
    far_count, far_values = s2_trend._inside_values(lazy, far, 3577)
    assert far_count == 0 and far_values.size == 0


def test_inside_values_rejects_a_wrong_shape_on_a_dask_array() -> None:
    median = s2_trend.annual_median(s2_trend.ndvi(make_dataset()))
    with pytest.raises(ValueError, match="2-D"):
        s2_trend._inside_values(median.expand_dims(time=2).chunk({"y": 20}), box(*BBOX_3577), 3577)


def test_annual_median_of_a_time_chunked_array_equals_the_numpy_median() -> None:
    index = s2_trend.ndvi(make_dataset())
    plain = s2_trend.annual_median(index)
    lazy = s2_trend.annual_median(index.chunk({"time": 1, "x": 40, "y": 40}))
    assert lazy.chunks is not None
    xr.testing.assert_allclose(lazy.compute(), plain)
    assert lazy.attrs == plain.attrs


@pytest.mark.parametrize("workers", [1, 2, 3])
def test_dask_scope_limits_concurrency_to_the_worker_count(workers: int) -> None:
    import dask

    lock = threading.Lock()
    running = {"now": 0, "peak": 0}

    def work(i: int) -> int:
        with lock:
            running["now"] += 1
            running["peak"] = max(running["peak"], running["now"])
        threading.Event().wait(0.02)
        with lock:
            running["now"] -= 1
        return i

    before = (dask.config.get("scheduler", None), dask.config.get("pool", None))
    with s2_trend._dask_scope(workers):
        results = dask.compute(*[dask.delayed(work)(i) for i in range(4 * workers + 2)])
    assert results == tuple(range(4 * workers + 2))
    assert running["peak"] == workers
    assert (dask.config.get("scheduler", None), dask.config.get("pool", None)) == before


def test_a_unit_that_cannot_fit_one_block_is_refused_before_loading() -> None:
    project = _project_3577("TEST000045", SINGLE_PARCEL)
    memory = budget.MemoryBudget(limit_bytes=2_000, base_bytes=4_000, block_px=CHUNK_BLOCK_PX)
    calls: list[dict[str, Any]] = []
    load_fn = _chunk_aware_load(calls, _graded_dataset)
    unit_id = _unit_ids(project)[0]
    row = s2_trend.pooled_project_year(
        project, 2021, search=_fake_search, load=load_fn, memory=memory
    )
    assert row.status == s2_trend.STATUS_FAILED
    assert row.failure == f"{unit_id}=MemoryBudgetExceeded"
    assert calls == []
    with pytest.raises(s2_trend.MemoryBudgetExceeded, match="refuses it"):
        s2_trend.project_year(project, 2021, search=_fake_search, load=load_fn, memory=memory)
    assert calls == []
    assert issubclass(s2_trend.MemoryBudgetExceeded, RuntimeError)


def test_run_writes_a_refused_project_as_failed_and_continues(tmp_path: Path) -> None:
    # 5 kB: the 441-pixel west unit (10 kB unchunked) cannot fit a 16 px chunk, the east one fits
    memory = budget.MemoryBudget(limit_bytes=5_000, base_bytes=0, block_px=CHUNK_BLOCK_PX)
    calls: list[dict[str, Any]] = []
    load_fn = _chunk_aware_load(calls, _two_unit_dataset)
    paths = _results_paths(tmp_path)
    written = s2_trend.run(
        paths, [WEST, EAST], [2021], search=_fake_search, load=load_fn, memory=memory
    )
    assert written == 2
    table = pd.read_parquet(paths.vegetation_trend).set_index("project_id")
    west, east = table.loc[WEST.project_id], table.loc[EAST.project_id]
    assert west["status"] == s2_trend.STATUS_FAILED
    assert west["failure"] == f"{_unit_ids(WEST)[0]}=MemoryBudgetExceeded"
    assert east["status"] == s2_trend.STATUS_OK
    assert len(calls) == 1 and "chunks" not in calls[0]  # only the east unit was loaded


# Bounded pieces: the raw bands of a unit are read in chunk-sized blocks, never as a whole.

LAZY_OBSERVATIONS = 8
LAZY_EDGE = 256
LAZY_PARCEL = box(X0 + 2_000, Y0 + 2_000, X0 + 3_000, Y0 + 3_000)  # 100 x 100 pixels


def _splits(total: int, edge: int) -> tuple[int, ...]:
    return tuple(min(edge, total - start) for start in range(0, total, edge))


def _lazy_dataset(size: int, edge: int, block_log: list[tuple[str, int, int]]) -> xr.Dataset:
    """Scaled NBART bands of ``size`` x ``size`` pixels built block by block, never whole.

    Each block generator appends (band, spatial pixels, time slices) to ``block_log``.
    """
    grid = GeoBox.from_bbox(
        (X0, Y0, X0 + size * 10, Y0 + size * 10), crs="EPSG:3577", resolution=10
    )
    times = pd.to_datetime([f"2021-08-{day:02d}" for day in range(1, LAZY_OBSERVATIONS + 1)])
    chunks = ((1,) * LAZY_OBSERVATIONS, _splits(size, edge), _splits(size, edge))

    def band(name: str, base: float, slope: float) -> xr.DataArray:
        def block(block_info: dict[Any, Any] | None = None) -> np.ndarray:
            assert block_info is not None
            (t0, t1), (y0, y1), (x0, x1) = block_info[None]["array-location"]
            block_log.append((name, (y1 - y0) * (x1 - x0), t1 - t0))
            ramp = np.arange(x0, x1, dtype="float32") / size
            return np.full((t1 - t0, y1 - y0, 1), base, "float32") + slope * ramp[None, None, :]

        array = da.map_blocks(
            block, chunks=chunks, dtype="float32", meta=np.empty((0, 0, 0), "float32")
        )
        coords = {"time": times, **xr_coords(grid)}
        return xr.DataArray(array, dims=("time", "y", "x"), coords=coords)

    ds = xr.Dataset({"nbart_red": band("red", 0.1, 0.0), "nbart_nir_1": band("nir", 0.3, 0.3)})
    ds.attrs.update(
        {"geoframe:scaled": "true", "geoframe:item_ids": "a,b", "geoframe:crs": "EPSG:3577"}
    )
    return ds


def _lazy_unit(size: int) -> s2_trend.LoadUnit:
    """A unit spanning the ``size`` pixel grid: a 100 x 100 px parcel plus a far-corner pixel.

    The memory plan sizes the grid from the geometry, so the corner pixel makes the planned
    grid cover the fake dataset while the parcel keeps the pixel count small.
    """
    end = size * 10
    corner = box(X0 + end - 10, Y0 + end - 10, X0 + end, Y0 + end)
    geometry = shapely.union(LAZY_PARCEL, corner)
    return s2_trend.LoadUnit("TEST000046", ("P1",), geometry, (X0, Y0, X0 + end, Y0 + end))


def _lazy_memory(size: int) -> tuple[budget.MemoryBudget, budget.UnitMemoryPlan]:
    unit = _lazy_unit(size)
    block = LAZY_EDGE
    roomy = budget.MemoryBudget(limit_bytes=10**12, base_bytes=0, block_px=block)
    probe = budget.plan_unit(
        s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
        observations=LAZY_OBSERVATIONS,
        threads=1,
        memory=roomy,
    )
    # room for the results and a 20 MB chunk: the edge comes out at exactly one block
    limit = budget.RESULT_BYTES_PER_PIXEL * probe.pixels + 20_000_000
    memory = budget.MemoryBudget(limit_bytes=limit, base_bytes=0, block_px=block)
    plan = budget.plan_unit(
        s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
        observations=LAZY_OBSERVATIONS,
        threads=1,
        memory=memory,
    )
    assert plan.chunked and plan.chunk_edge_px == LAZY_EDGE and plan.workers == 1
    return memory, plan


def _search_eight_days(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
    return pystac.ItemCollection([_item(day) for day in range(1, LAZY_OBSERVATIONS + 1)])


def _run_lazy_unit(
    size: int, *, chunked: bool
) -> tuple[s2_trend._UnitResult | None, list[tuple[str, int, int]], int]:
    """Run ``_load_unit`` on the lazy fake: the result, the block log and the tracemalloc peak."""
    log: list[tuple[str, int, int]] = []

    def fake_load(items, bands, **kwargs):  # type: ignore[no-untyped-def]
        if "chunks" in kwargs:
            return _lazy_dataset(size, kwargs["chunks"]["x"], log)
        return _lazy_dataset(size, size, log).compute()  # the whole unit in memory at once

    memory = _lazy_memory(size)[0] if chunked else budget.DEFAULT_MEMORY
    tracemalloc.start()
    try:
        result = s2_trend._load_unit(
            _lazy_unit(size), 2021, _search_eight_days, fake_load, memory=memory
        )
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return result, log, peak


@pytest.mark.parametrize("size", [512, 2048])
def test_chunked_load_generates_only_chunk_sized_blocks(size: int) -> None:
    result, log, _ = _run_lazy_unit(size, chunked=True)
    assert result is not None and result.pixel_count == 100 * 100 + 1
    spatial_chunks = len(_splits(size, LAZY_EDGE)) ** 2
    assert max(pixels for _, pixels, _ in log) <= LAZY_EDGE**2  # per time slice
    assert all(slices == 1 for _, _, slices in log)
    assert len(log) == 2 * spatial_chunks * LAZY_OBSERVATIONS  # each block built exactly once
    assert sum(1 for name, _, _ in log if name == "red") == spatial_chunks * LAZY_OBSERVATIONS


def test_chunked_peak_memory_follows_the_chunk_not_the_unit() -> None:
    plain, plain_log, plain_peak = _run_lazy_unit(2048, chunked=False)
    small, _, small_peak = _run_lazy_unit(512, chunked=True)
    big, _, big_peak = _run_lazy_unit(2048, chunked=True)
    assert plain is not None and big is not None and small is not None
    assert {pixels for _, pixels, _ in plain_log} == {2048**2}  # whole-grid blocks: all in memory
    np.testing.assert_allclose(big.valid, plain.valid, atol=1e-6)
    # Measured peaks (tracemalloc): in memory 1083 MB, chunked 512 grid 16 MB, chunked 2048
    # grid 26 MB. Proves raw-band memory is bounded by the chunk size, not the unit size:
    # chunking the same 2048 px unit keeps the peak far below holding both bands (ratio 0.02,
    # bound 0.1).
    assert big_peak < 0.1 * plain_peak, (big_peak, plain_peak)
    # Proves growth with the grid is only the small result term (the parcel mask and output,
    # a few MB next to the raw bands): 16x the pixels cost 1.6x the peak (bound 2.5x), where
    # holding the raw bands would cost about 16x.
    assert big_peak < 2.5 * small_peak, (big_peak, small_peak)


def test_planned_pixels_equal_the_pixels_load_ard_would_build_for_a_wa_geometry() -> None:
    """The plan sizes the grid odc-stac builds from the lon/lat bbox, not the 3577 bounds."""
    from odc.geo import geom as odc_geom

    project = _project()
    unit = s2_trend.project_load_units(project)[0]
    lonlat = s2_trend._lonlat_bbox(unit.geometry, unit.crs_epsg)
    loaded = GeoBox.from_geopolygon(
        odc_geom.box(*lonlat, "epsg:4326"), resolution=10, crs="EPSG:3577"
    )
    roomy = budget.MemoryBudget(limit_bytes=10**12, base_bytes=0, block_px=CHUNK_BLOCK_PX)
    planned = budget.plan_unit(
        s2_trend.grid_bounds(unit.geometry, unit.crs_epsg),
        observations=1,
        threads=1,
        memory=roomy,
    )
    assert planned.pixels == loaded.shape[0] * loaded.shape[1]
    # and the reprojected bounds of the geometry alone hold fewer, which is the gap fixed
    own = budget.plan_unit(unit.bbox, observations=1, threads=1, memory=roomy)
    assert own.pixels < planned.pixels
