from __future__ import annotations

from collections.abc import Sequence
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import pytest
import shapely
import xarray as xr
from odc.geo.geobox import GeoBox
from odc.geo.xr import xr_zeros
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

from accu_tracker import load, s2_trend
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
    assert seen == {"retry_failed": True}


def test_cli_without_retry_failed_passes_no_keyword(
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
    assert seen == {"called": True, "kwargs": {}}


def test_cli_retry_failed_still_needs_yes(
    warehouse: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_run(*args: object, **kwargs: object) -> int:
        raise AssertionError("the runner must not start without --yes")

    monkeypatch.setattr(s2_trend, "run", fail_run)
    assert main(_s2_run_args(warehouse, "--retry-failed")) == 2
    assert "metered" in capsys.readouterr().err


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
