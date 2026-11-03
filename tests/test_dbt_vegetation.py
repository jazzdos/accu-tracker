import csv
import shutil
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from scipy.stats import theilslopes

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
