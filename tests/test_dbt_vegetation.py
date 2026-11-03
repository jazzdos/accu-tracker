import csv
import datetime as datetime_module
import shutil
from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import pytest
import xarray as xr
from odc.geo.geobox import GeoBox
from odc.geo.xr import xr_zeros
from scipy.stats import theilslopes
from shapely.geometry import box

from accu_tracker import s2_trend
from accu_tracker.boundaries import curate
from accu_tracker.budget import YEARS
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.snapshots import DbtError, build, run_dbt, snapshot_all
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    REGISTER_FILENAME,
    VEGETATION_CSV,
    build_fixture_root,
)

POOLING_COLUMNS = ("extent", "load_units", "valid_pixels", "baseline_available")
# Registration dates rewritten in a second warehouse so both sides of the first
# Sentinel-2 year (budget.YEARS[0] = 2017) are covered; ERF101365 stays 2015.
REREGISTERED = {"ERF101373": "22/07/2019", "ERF101339": "8/09/2017", "ERF101309": "8/07/2016"}


def test_fct_vegetation_trend_passes_the_raw_rows_through(
    query: duckdb.DuckDBPyConnection,
) -> None:
    assert query.sql("select count(*) from marts.fct_vegetation_trend").fetchone() == (54,)


def test_summary_slopes_match_scipy_theil_sen(query: duckdb.DuckDBPyConnection) -> None:
    summary = query.sql(
        "select project_id, registration_year, ndvi_slope_per_year, pre_years, post_years, "
        "pair_count, has_trend_coverage from marts.fct_vegetation_summary order by 1"
    ).df()
    assert len(summary) == 5
    raw = pd.read_csv(VEGETATION_CSV)
    for row in summary.itertuples():
        series = raw[(raw["project_id"] == row.project_id) & (raw["observation_count"] >= 3)]
        series = series[series["year"] >= row.registration_year]
        expected = theilslopes(series["ndvi_median"], series["year"]).slope
        assert row.ndvi_slope_per_year == pytest.approx(expected, abs=1e-9), row.project_id
        assert row.post_years == len(series)
        assert row.pair_count == row.post_years * (row.post_years - 1) // 2
        assert bool(row.has_trend_coverage) is True


def test_low_observation_years_are_excluded(query: duckdb.DuckDBPyConnection) -> None:
    row = query.sql(
        "select post_years, first_year, last_year from marts.fct_vegetation_summary "
        "where project_id = 'ERF101309'"
    ).fetchone()
    assert row == (9, 2017, 2026)  # 2020 has one observation and is dropped


def test_pre_registration_years_are_separated(query: duckdb.DuckDBPyConnection) -> None:
    row = query.sql(
        "select registration_year, pre_years, ndvi_pre_mean, ndvi_post_mean "
        "from marts.fct_vegetation_summary where project_id = 'EOP100754'"
    ).fetchone()
    assert row is not None
    assert (row[0], row[1]) == (2014, 1)
    assert row[2] == pytest.approx(0.30)
    assert row[3] > row[2]
    assert query.sql(
        "select count(*) from marts.fct_vegetation_summary "
        "where project_id <> 'EOP100754' and (pre_years <> 0 or ndvi_pre_mean is not null)"
    ).fetchone() == (0,)


def test_fct_vegetation_trend_has_the_pooling_columns(query: duckdb.DuckDBPyConnection) -> None:
    columns = {
        row[0]
        for row in query.sql(
            "select column_name from information_schema.columns "
            "where table_schema = 'marts' and table_name = 'fct_vegetation_trend'"
        ).fetchall()
    }
    assert set(POOLING_COLUMNS) <= columns
    # The committed fixture predates pooling, so load fills the stage-1 defaults.
    assert query.sql(
        "select distinct extent, load_units, valid_pixels from marts.fct_vegetation_trend"
    ).fetchall() == [("project_area", 1, 10_800)]


def test_fixture_projects_registered_before_2017_have_no_baseline(
    query: duckdb.DuckDBPyConnection,
) -> None:
    rows = query.sql(
        "select distinct t.project_id, d.registration_year, t.baseline_available "
        "from marts.fct_vegetation_trend t "
        "join marts.dim_project d on d.project_id = t.project_id and d.is_current "
        "order by 1"
    ).fetchall()
    assert ("ERF101365", 2015, False) in rows
    assert all(available is False for _, _, available in rows)


def test_trend_key_and_extent_tests_pass_on_the_fixture_and_catch_bad_rows(
    warehouse: Paths, tmp_path: Path
) -> None:
    copy = Paths(root=tmp_path, duckdb_override=tmp_path / "accu.duckdb")
    shutil.copyfile(warehouse.duckdb, copy.duckdb)
    run_dbt(["test", "--select", "fct_vegetation_trend"], paths=copy)
    con = duckdb.connect(str(copy.duckdb))
    try:
        con.execute(
            "insert into marts.fct_vegetation_trend "
            "select * replace ('parcel' as extent) from marts.fct_vegetation_trend "
            "where project_id = 'ERF101309' and year = 2018"
        )
    finally:
        con.close()
    with pytest.raises(DbtError) as failure:
        run_dbt(["test", "--select", "fct_vegetation_trend"], paths=copy)
    message = str(failure.value)
    assert "unique_fct_vegetation_trend" in message
    assert "accepted_values_fct_vegetation_trend_extent" in message


def _reregister(csv_path: Path, dates: dict[str, str]) -> None:
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    for row in rows:
        if row["Project ID"] in dates:
            row["Date Project Registered"] = dates[row["Project ID"]]
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture(scope="module")
def reregistered(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """The fixture warehouse with the REREGISTERED dates in every register snapshot."""
    root = build_fixture_root(tmp_path_factory.mktemp("reregistered"))
    for csv_path in sorted((root / "raw" / "register").glob(f"*/{REGISTER_FILENAME}")):
        _reregister(csv_path, REREGISTERED)
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


def test_baseline_available_starts_at_the_first_sentinel2_year(reregistered: Paths) -> None:
    con = duckdb.connect(str(reregistered.duckdb), read_only=True)
    try:
        rows = con.sql(
            "select distinct t.project_id, d.registration_year, t.baseline_available "
            "from marts.fct_vegetation_trend t "
            "join marts.dim_project d on d.project_id = t.project_id and d.is_current "
            "order by 1"
        ).fetchall()
    finally:
        con.close()
    assert rows == [
        ("EOP100754", 2014, False),
        ("ERF101309", 2016, False),
        ("ERF101339", 2017, True),
        ("ERF101365", 2015, False),
        ("ERF101373", 2019, True),
    ]
    assert all(available == (year >= YEARS[0]) for _, year, available in rows)


CEA_PROJECT = "EOP100754"
OTHER_PROJECTS = ["ERF101309", "ERF101339", "ERF101365", "ERF101373"]
LOAD_PAD_M = 1000.0


def _fake_search(collections, bbox, datetime, **kwargs):  # type: ignore[no-untyped-def]
    """Four items on distinct days, whatever the box."""
    return pystac.ItemCollection(
        [
            pystac.Item(
                id=f"item-{day}",
                geometry=None,
                bbox=None,
                datetime=datetime_module.datetime(2021, 8, day, 2, 0, tzinfo=datetime_module.UTC),
                properties={},
            )
            for day in range(1, 5)
        ]
    )


def _fake_load(items, bands, *, crs, resolution, bbox):  # type: ignore[no-untyped-def]
    """A constant-NDVI scaled dataset on the 10 m grid of ``bbox`` plus a 1 km margin."""
    west, south, east, north = gpd.GeoSeries([box(*bbox)], crs=4326).to_crs(epsg=3577).total_bounds
    grid = GeoBox.from_bbox(
        (west - LOAD_PAD_M, south - LOAD_PAD_M, east + LOAD_PAD_M, north + LOAD_PAD_M),
        crs="EPSG:3577",
        resolution=resolution,
    )
    times = pd.to_datetime([f"2021-08-{day:02d}" for day in range(1, 5)])
    template = xr_zeros(grid, dtype="float32").expand_dims(time=times)
    ds = xr.Dataset(
        {
            "nbart_red": template.copy(data=np.full(template.shape, 0.1, dtype="float32")),
            "nbart_nir_1": template.copy(data=np.full(template.shape, 0.4, dtype="float32")),
        }
    )
    ds.attrs.update(
        {
            "geoframe:scaled": "true",
            "geoframe:item_ids": ",".join(item.id for item in items),
            "geoframe:crs": "EPSG:3577",
        }
    )
    return ds


@pytest.fixture(scope="module")
def extent_warehouse(cea_paths: Paths, tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """A warehouse whose trend table was produced by ``s2_trend.run`` on fakes.

    EOP100754 has curated CEA polygons, so its rows are at extent ``cea``; the other four
    fixture projects stay at ``project_area``. The committed vegetation_trend fixture is
    replaced, so both extents reach ``marts.fct_vegetation_trend``.
    """
    root = tmp_path_factory.mktemp("extent-warehouse") / "root"
    shutil.copytree(cea_paths.root, root)
    paths = Paths(root=root)
    paths.vegetation_trend.unlink()
    projects = s2_trend.load_subset(paths)
    s2_trend.run(paths, projects, range(2017, 2027), search=_fake_search, load=_fake_load)
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


def _extent_rows(paths: Paths, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.sql(sql).fetchall()
    finally:
        con.close()


def test_the_trend_mart_holds_both_extents(extent_warehouse: Paths) -> None:
    rows = _extent_rows(extent_warehouse, "select distinct extent from marts.fct_vegetation_trend")
    assert {extent for (extent,) in rows} == {"cea", "project_area"}


def test_extent_follows_the_projects_cea_and_rows_are_valid(extent_warehouse: Paths) -> None:
    rows = _extent_rows(
        extent_warehouse,
        "select project_id, list_sort(list(distinct extent)), count(*), "
        "count(*) filter (where ndvi_median is not null and valid_pixels > 0) "
        "from marts.fct_vegetation_trend group by 1 order by 1",
    )
    assert [(r[0], r[1]) for r in rows] == [
        (CEA_PROJECT, ["cea"]),
        *((project_id, ["project_area"]) for project_id in OTHER_PROJECTS),
    ]
    assert all(count == 10 == valid for _, _, count, valid in rows)


def test_extent_accepted_values_test_passes_with_both_extents(
    extent_warehouse: Paths, tmp_path: Path
) -> None:
    copy = Paths(root=tmp_path, duckdb_override=tmp_path / "accu.duckdb")
    shutil.copyfile(extent_warehouse.duckdb, copy.duckdb)
    run_dbt(["test", "--select", "fct_vegetation_trend"], paths=copy)


def test_cea_project_load_units_match_its_cea_units(extent_warehouse: Paths) -> None:
    rows = _extent_rows(
        extent_warehouse,
        f"select distinct load_units from marts.fct_vegetation_trend "
        f"where project_id = '{CEA_PROJECT}'",
    )
    project = next(p for p in s2_trend.load_subset(extent_warehouse) if p.project_id == CEA_PROJECT)
    assert project.extent == "cea"
    assert rows == [(2,)] == [(len(s2_trend.project_load_units(project)),)]
