"""Marts fct_offset_ring_trend and fct_offset_surroundings (V4, st-5a0c) on the offsets fixture."""

import json

import duckdb
import pandas as pd
import yaml
from scipy.stats import kendalltau, theilslopes

from accu_tracker import s2_trend
from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, run_dbt
from tests.fixture_root import OFFSET_RING_VEGETATION_CSV, OFFSET_VEGETATION_CSV

SURROUNDINGS = "fct_offset_surroundings"
RING_TREND = "fct_offset_ring_trend"
DBT_PROJECT = PROJECT_DIR / "dbt_project.yml"
SCHEMA = PROJECT_DIR / "models" / "marts" / "schema.yml"
RING_SINGULAR_TEST = "assert_offset_ring_trend_only_when_compared"
SURROUNDINGS_COLUMNS = [
    "offset_id",
    "comparison_class",
    "not_compared_reason",
    "gap_slope_per_year",
    "gap_mk_p_value",
    "compared_years",
    "ring_land_fraction",
    "ring_trend_class",
    "ring_slope_per_year",
    "ring_mk_p_value",
]
RING_COLUMNS = ["offset_id", "year", "ndvi_median", "observation_count"]

# Fixture cases. Site series: tests/fixtures/offsets/offset_vegetation_trend.csv. Ring series:
# tests/fixtures/offset_ring_vegetation_trend.csv. Land fractions:
# tests/fixtures/offset_ring_land_fraction.csv.
GREENER = "900001"  # site rising; ring has ties, p 0.1266: no clear trend
GREENER_RING_FALLING = "900011"  # site rising; ring -0.002 a year over 2022-2025, p 1/12
BROWNER = "900005"  # site rising; ring +0.03 a year, p 1/60
NO_CLEAR_DIFFERENCE = "900006"  # ring has ties, p 0.2963: no clear trend
WATER_BY_LAND_FRACTION = "900002"
WATER_BY_NDVI = "900004"
TOO_FEW_YEARS = "900010"  # 1 paired year: the site's 2023 has 2 observations, its 2024 failed
NO_RING = "900008"
EXPECTED = {
    GREENER: ("greener", None),
    GREENER_RING_FALLING: ("greener", None),
    BROWNER: ("browner", None),
    NO_CLEAR_DIFFERENCE: ("no_clear_difference", None),
    WATER_BY_LAND_FRACTION: ("not_compared", "ring_mostly_water"),
    WATER_BY_NDVI: ("not_compared", "ring_mostly_water"),
    TOO_FEW_YEARS: ("not_compared", "too_few_years"),
    NO_RING: ("not_compared", "no_ring"),
}
RING_EXPECTED = {
    GREENER: "no_clear_trend",
    GREENER_RING_FALLING: "falling",
    BROWNER: "rising",
    NO_CLEAR_DIFFERENCE: "no_clear_trend",
}
GREENER_DECISION_YEAR = 2019
EPSILON = 1e-9
# The macro's tie-corrected normal p uses an erfc approximation with absolute error below 1.5e-7.
TIED_P_TOLERANCE = 1e-6
MIN_OBSERVATIONS = 3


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


def _decision_years(con: duckdb.DuckDBPyConnection) -> dict[str, int | None]:
    rows = con.execute(
        "select offset_id, year(decision_date) from marts.dim_offset where is_current"
    ).fetchall()
    return {str(offset_id): year for offset_id, year in rows}


def _hand_ring(offset_id: str, from_year: int | None) -> tuple[list[int], list[float]]:
    """The ring's NDVI over the compared years: site and ring ok with enough observations."""
    sides = []
    for path in (OFFSET_VEGETATION_CSV, OFFSET_RING_VEGETATION_CSV):
        table = pd.read_csv(path, dtype={"project_id": str})
        kept = table[
            (table.project_id == offset_id)
            & (table.status == "ok")
            & (table.observation_count >= MIN_OBSERVATIONS)
            & table.ndvi_median.notna()
        ]
        sides.append(kept[["year", "ndvi_median"]])
    merged = sides[0].merge(sides[1], on="year", suffixes=("_site", "_ring")).sort_values("year")
    if from_year is not None:
        merged = merged[merged.year >= from_year]
    return [int(year) for year in merged.year], [float(v) for v in merged.ndvi_median_ring]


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


def test_ring_trend_class_for_each_compared_case(offsets_query: duckdb.DuckDBPyConnection) -> None:
    rows = _rows(offsets_query)
    compared = {o for o, row in rows.items() if row["comparison_class"] != "not_compared"}
    assert compared == set(RING_EXPECTED)
    for offset_id, ring_class in RING_EXPECTED.items():
        assert rows[offset_id]["ring_trend_class"] == ring_class, offset_id
    under_a_difference = {
        rows[o]["ring_trend_class"]
        for o in compared
        if rows[o]["comparison_class"] in {"greener", "browner"}
    }
    assert under_a_difference == {"rising", "falling", "no_clear_trend"}


def test_ring_slope_and_p_match_scipy_for_every_compared_offset(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    decision_years = _decision_years(offsets_query)
    rows = _rows(offsets_query)
    tied = 0
    for offset_id in RING_EXPECTED:
        row = rows[offset_id]
        years, ring = _hand_ring(offset_id, decision_years[offset_id])
        assert row["compared_years"] == len(years), offset_id
        assert len(years) >= 4, offset_id
        has_ties = len(set(ring)) < len(ring)
        tolerance = TIED_P_TOLERANCE if has_ties else EPSILON
        slope = float(str(row["ring_slope_per_year"]))
        p_value = float(str(row["ring_mk_p_value"]))
        assert abs(slope - theilslopes(ring, years)[0]) < EPSILON, offset_id
        assert abs(p_value - kendalltau(years, ring).pvalue) < tolerance, offset_id
        tied += has_ties
    assert tied == 2


def test_greener_offset_with_a_falling_ring_has_the_hand_values(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    row = _rows(offsets_query)[GREENER_RING_FALLING]
    assert (row["comparison_class"], row["compared_years"]) == ("greener", 4)
    assert abs(float(str(row["gap_slope_per_year"])) - 0.004) < EPSILON
    assert abs(float(str(row["gap_mk_p_value"])) - 1 / 12) < EPSILON
    assert row["ring_trend_class"] == "falling"
    assert abs(float(str(row["ring_slope_per_year"])) + 0.002) < EPSILON
    assert abs(float(str(row["ring_mk_p_value"])) - 1 / 12) < EPSILON


def test_ring_trend_class_follows_the_site_rule(offsets_query: duckdb.DuckDBPyConnection) -> None:
    alpha = yaml.safe_load(DBT_PROJECT.read_text())["vars"]["offset_trend_alpha"]
    for offset_id, row in _rows(offsets_query).items():
        if row["comparison_class"] == "not_compared":
            continue
        p_value = float(str(row["ring_mk_p_value"]))
        slope = float(str(row["ring_slope_per_year"]))
        if p_value < alpha and slope > 0:
            expected = "rising"
        elif p_value < alpha and slope < 0:
            expected = "falling"
        else:
            expected = "no_clear_trend"
        assert row["ring_trend_class"] == expected, offset_id


def test_not_compared_rows_have_no_ring_trend(offsets_query: duckdb.DuckDBPyConnection) -> None:
    checked = set()
    for offset_id, row in _rows(offsets_query).items():
        if row["comparison_class"] != "not_compared":
            continue
        assert row["ring_trend_class"] is None, offset_id
        assert row["ring_slope_per_year"] is None, offset_id
        assert row["ring_mk_p_value"] is None, offset_id
        checked.add(offset_id)
    # 900002 has 5 paired years, so the model computes a ring p and slope before nulling them.
    assert {WATER_BY_LAND_FRACTION, WATER_BY_NDVI, TOO_FEW_YEARS, NO_RING} <= checked


def test_schema_documents_and_tests_the_ring_trend_columns() -> None:
    schema = yaml.safe_load(SCHEMA.read_text())
    model = next(m for m in schema["models"] if m["name"] == SURROUNDINGS)
    columns = {c["name"]: c for c in model["columns"]}
    for name in SURROUNDINGS_COLUMNS:
        assert str(columns.get(name, {}).get("description", "")).strip(), name
    accepted = [
        test["accepted_values"]["arguments"]["values"]
        for test in columns["ring_trend_class"].get("tests", [])
        if isinstance(test, dict) and "accepted_values" in test
    ]
    assert accepted == [["rising", "falling", "no_clear_trend"]]


def test_ring_trend_singular_test_is_selected_by_the_offsets_tag(
    offsets_warehouse: Paths,
) -> None:
    assert (PROJECT_DIR / "tests" / f"{RING_SINGULAR_TEST}.sql").is_file()
    result = run_dbt(
        ["ls", "--select", "tag:offsets", "--output", "json", "--output-keys", "name"],
        paths=offsets_warehouse,
    )
    names = {
        json.loads(line)["name"] for line in result.stdout.splitlines() if line.startswith("{")
    }
    assert RING_SINGULAR_TEST in names
