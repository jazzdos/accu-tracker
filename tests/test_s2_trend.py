from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import pytest
import xarray as xr
from odc.geo.geobox import GeoBox
from odc.geo.xr import xr_zeros
from shapely.geometry import box

from accu_tracker import s2_trend
from accu_tracker.config import Paths

# 1 km square near Perth in EPSG:3577; 100 x 100 cells at 10 m.
BBOX_3577 = (-1_500_000.0, -3_500_000.0, -1_499_000.0, -3_499_000.0)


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
