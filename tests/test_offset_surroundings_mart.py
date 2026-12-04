"""Marts fct_offset_ring_trend and fct_offset_surroundings (V4) on the offsets fixture."""

import duckdb
import pandas as pd
import yaml
from scipy.stats import kendalltau, theilslopes

from accu_tracker import s2_trend
from accu_tracker.snapshots import PROJECT_DIR
from tests.fixture_root import OFFSET_RING_VEGETATION_CSV, OFFSET_VEGETATION_CSV

SURROUNDINGS = "fct_offset_surroundings"
RING_TREND = "fct_offset_ring_trend"
DBT_PROJECT = PROJECT_DIR / "dbt_project.yml"
SURROUNDINGS_COLUMNS = [
    "offset_id",
    "comparison_class",
    "not_compared_reason",
    "gap_slope_per_year",
    "gap_mk_p_value",
    "compared_years",
    "ring_land_fraction",
]
RING_COLUMNS = ["offset_id", "year", "ndvi_median", "observation_count"]

GREENER = "900001"
BROWNER = "900005"
NO_CLEAR_DIFFERENCE = "900006"
WATER_BY_LAND_FRACTION = "900002"
WATER_BY_NDVI = "900004"
TOO_FEW_YEARS = "900011"
NO_RING = "900010"
EXPECTED = {
    GREENER: ("greener", None),
    BROWNER: ("browner", None),
    NO_CLEAR_DIFFERENCE: ("no_clear_difference", None),
    WATER_BY_LAND_FRACTION: ("not_compared", "ring_mostly_water"),
    WATER_BY_NDVI: ("not_compared", "ring_mostly_water"),
    TOO_FEW_YEARS: ("not_compared", "too_few_years"),
    NO_RING: ("not_compared", "no_ring"),
}
GREENER_DECISION_YEAR = 2019
EPSILON = 1e-9


def _rows(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, object]]:
    cursor = con.execute(f"select * from marts.{SURROUNDINGS}")
    names = [column[0] for column in cursor.description]
    return {str(row[0]): dict(zip(names, row, strict=True)) for row in cursor.fetchall()}


def _hand_gap(offset_id: str, from_year: int) -> tuple[list[int], list[float]]:
    site = pd.read_csv(OFFSET_VEGETATION_CSV, dtype={"project_id": str})
    ring = pd.read_csv(OFFSET_RING_VEGETATION_CSV, dtype={"project_id": str})
    merged = site[site.project_id == offset_id].merge(
        ring[ring.project_id == offset_id], on="year", suffixes=("_site", "_ring")
    )
    merged = merged[merged.year >= from_year].sort_values("year")
    return list(merged.year), list(merged.ndvi_median_site - merged.ndvi_median_ring)


def test_surroundings_columns_and_one_row_per_current_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    cursor = offsets_query.execute(f"select * from marts.{SURROUNDINGS}")
    assert [column[0] for column in cursor.description] == SURROUNDINGS_COLUMNS
    ids = sorted(str(row[0]) for row in cursor.fetchall())
    current = offsets_query.execute(
        "select offset_id from marts.dim_offset where is_current order by offset_id"
    ).fetchall()
    assert ids == [str(row[0]) for row in current]


def test_each_case_has_its_class_and_reason(offsets_query: duckdb.DuckDBPyConnection) -> None:
    rows = _rows(offsets_query)
    for offset_id, row in rows.items():
        expected = EXPECTED.get(offset_id, ("not_compared", "no_ring"))
        assert (row["comparison_class"], row["not_compared_reason"]) == expected, offset_id
    assert set(EXPECTED) <= set(rows)


def test_greener_gap_slope_and_p_match_scipy(offsets_query: duckdb.DuckDBPyConnection) -> None:
    row = _rows(offsets_query)[GREENER]
    years, gap = _hand_gap(GREENER, GREENER_DECISION_YEAR)
    assert row["compared_years"] == len(years)
    assert abs(float(str(row["gap_slope_per_year"])) - theilslopes(gap, years)[0]) < EPSILON
    assert abs(float(str(row["gap_mk_p_value"])) - kendalltau(years, gap).pvalue) < EPSILON
    assert row["ring_land_fraction"] == 1.0


def test_not_compared_rows_have_no_slope_or_p(offsets_query: duckdb.DuckDBPyConnection) -> None:
    for offset_id, row in _rows(offsets_query).items():
        if row["comparison_class"] == "not_compared":
            assert row["gap_slope_per_year"] is None, offset_id
            assert row["gap_mk_p_value"] is None, offset_id


def test_ring_trend_columns_and_ok_rows_only(offsets_query: duckdb.DuckDBPyConnection) -> None:
    cursor = offsets_query.execute(f"select * from marts.{RING_TREND}")
    assert [column[0] for column in cursor.description] == RING_COLUMNS
    ring = pd.read_csv(OFFSET_RING_VEGETATION_CSV)
    assert len(cursor.fetchall()) == int((ring.status == "ok").sum())


def test_ring_thresholds_match_python() -> None:
    variables = yaml.safe_load(DBT_PROJECT.read_text())["vars"]
    assert variables["offset_ring_land_fraction_min"] == s2_trend.LAND_FRACTION_THRESHOLD
    assert variables["offset_ring_water_ndvi_cutoff"] == s2_trend.WATER_NDVI_CUTOFF
    assert variables["offset_ring_water_year_share"] == s2_trend.WATER_YEAR_SHARE
