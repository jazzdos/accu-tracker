import duckdb
import pandas as pd
import pytest
from scipy.stats import theilslopes

from tests.fixture_root import VEGETATION_CSV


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
